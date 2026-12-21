# Copyright (c) 2026, Dinext
"""Read-only team forecast for Dinext Dashboard, built from Projects Workload Report."""

from collections import defaultdict

import frappe
from frappe import _
from frappe.utils import cint

from project_workload_assignment.project_workload_assignment.project_workload.core import (
	context_loaders,
	periods,
	windows,
)
from project_workload_assignment.project_workload_assignment.project_workload.team_report import (
	chart_aggregates,
)
from project_workload_assignment.project_workload_assignment.project_workload.utilization.utilization_forecast import (
	compute_team_utilization_forecast_series,
)
from project_workload_assignment.project_workload_assignment.project_workload.utilization.utilization_helpers import (
	is_utilization_eligible_worker,
)

REPORT = "Projects Workload Report"
ASSIGNMENT = "Project Workload Assignment"
KIND = "team_workload"


def provide():
	try:
		from dinext_common.portal.cabinets import registry
	except ModuleNotFoundError as error:
		if error.name not in {"dinext_common.portal", "dinext_common.portal.cabinets"}:
			raise
		return {}
	if getattr(registry, "INSIGHTS_VERSION", 0) < 1:
		return {}
	title = _("Team workload forecast")
	field = registry.field
	return {
		"types": {
			KIND: {
				"app": "project_workload_assignment",
				"category": _("Corporate Portal"),
				"label": title,
				"load": "project_workload_assignment.dashboard.load",
				"asset": [
					"dinext-team-workload.bundle.js",
					"/assets/project_workload_assignment/css/team-workload.css",
				],
				"fields": [
					field("weeks", "Forecast weeks (1-13)", "Int", default=4),
					field("items", "Employees per page", "Int", default=5),
					registry.select(
						"view",
						"Workload view",
						(("heatmap", "Workload heatmap"), ("available", "Free hours")),
					),
					field("only_overloaded", "Only show overloaded employees", "Check", default=0),
					field("show_utilization", "Show forecast utilization", "Check", default=1),
					field("open_report", "Link to the workload report", "Check", default=1),
				],
			},
		},
		"patches": [
			{
				"page": registry.TEAM,
				"action": "add",
				"id": "team-workload",
				"values": {"kind": KIND, "title": title, "x": 0, "y": 40, "w": 8, "h": 11},
			}
		],
	}


def _card_route(doctype, target):
	from dinext_common.dinext_dashboard.providers.access import HubAccess

	return HubAccess().card_route(doctype, target)


def _services():
	from dinext_common.portal.cabinets import data, widgets

	return data, widgets


def _can_read():
	# This report is a Single DocType with a Desk form.
	return _card_route("DocType", REPORT) and all(
		frappe.db.exists("DocType", doctype) and frappe.has_permission(doctype, "read")
		for doctype in ("Employee", "Worker", ASSIGNMENT, "Task", "Project")
	)


def _readable_names(doctype, names):
	"""Apply document checks to the already list-filtered candidates."""
	if not names:
		return set()
	if "doctype_permission" in frappe.get_installed_apps():
		try:
			from doctype_permission.doctype_permission.batch_read import readable_document_names
		except ModuleNotFoundError as error:
			if error.name != "doctype_permission.doctype_permission.batch_read":
				raise
		else:
			return readable_document_names(doctype, names)
	return {name for name in names if frappe.has_permission(doctype, "read", doc=name)}


def _rows(doctype, fields, filters):
	data, _widgets = _services()
	rows = data.read(doctype, ["name", *fields], filters)
	allowed = _readable_names(doctype, [row.name for row in rows])
	return [row for row in rows if row.name in allowed]


def _assignments(users, first, last):
	"""Restrict each input before the report loads calendars, effort or utilization rows."""
	workers = _rows("Worker", ["wuser"], {"wuser": ["in", users]})
	allowed_users = set(users).intersection(worker.wuser for worker in workers)
	if not allowed_users:
		return []
	assignments = _rows(
		ASSIGNMENT,
		["user", "task", "role", "date_from", "date_to", "workload", "wl_value"],
		{
			"user": ["in", sorted(allowed_users)],
			"date_from": ["<=", last],
			"date_to": [">=", first],
		},
	)
	assignments = [
		row for row in assignments if row.user in allowed_users and row.task and row.date_from and row.date_to
	]
	task_names = sorted({a.task for a in assignments})
	if not task_names:
		return []
	tasks = _rows("Task", ["project"], {"name": ["in", task_names]})
	by_task = {task.name: task.project for task in tasks if task.project}
	if not by_task:
		return []
	projects = _rows("Project", [], {"name": ["in", sorted(set(by_task.values()))]})
	allowed = {project.name for project in projects}
	return [
		{**row, "project_name": by_task[row.task]} for row in assignments if by_task.get(row.task) in allowed
	]


def _forecasts(assignments, weeks, show_utilization):
	"""Group the report's unrounded series per worker, sharing one batch of source records."""
	by_user = defaultdict(list)
	for row in assignments:
		by_user[row["user"]].append(row)
	users = sorted(by_user)
	context, workers = chart_aggregates._build_workload_context(assignments, users)
	date_keys = periods.build_date_to_period_key(weeks, "weekly")
	indices = {week["key"]: index for index, week in enumerate(weeks)}
	if show_utilization:
		plans = context_loaders.load_worker_utilization_tables(users)
		included = context_loaders.load_project_utilization_tables(
			sorted({a["project_name"] for a in assignments})
		)

	for user, rows in by_user.items():
		if user not in workers:
			continue
		capacity = chart_aggregates._compute_capacity_series(
			context, [user], weeks, "weekly", date_keys, indices
		)
		roles = chart_aggregates._compute_workload_by_role(rows, context, weeks, date_keys, indices)
		if show_utilization:
			# The shared worker context already contains wtype. Missing plans differ from zero plans.
			eligible = {
				key
				for day, key in date_keys.items()
				if is_utilization_eligible_worker(user, day, workers, plans, {})
			}
			utilization = compute_team_utilization_forecast_series(
				context, rows, workers, {}, plans, included, weeks, "weekly", date_keys, indices
			)
		cells = []
		for index, week in enumerate(weeks):
			hours = round(sum(series[index] for series in roles.values()), 2)
			available = round(capacity[index], 2)
			cell = {"hours": hours, "capacity": available, "overload": hours > available}
			if show_utilization:
				cell["utilization"] = round(utilization[index], 2) if week["key"] in eligible else None
			cells.append(cell)
		yield user, cells


def load(workspace, options):
	if not _can_read():
		return None
	data, widgets = _services()
	members = widgets.team(widgets.actor())
	visible = _readable_names("Employee", list(members))
	people = {row.user_id: row for name, row in members.items() if name in visible and row.user_id}
	if not people:
		return None
	count = min(13, max(1, cint(options.get("weeks")) or 4))
	weeks = periods.generate_periods_for_pwr_report("weekly", "quarter")[:count]
	first, last = windows.get_visible_window(weeks, "weekly")
	assignments = _assignments(sorted(people), windows.compute_assignment_sql_lower_bound(first), last)
	only_overloaded = bool(cint(options.get("only_overloaded")))
	show_utilization = bool(cint(options.get("show_utilization", 1)))
	open_report = bool(cint(options.get("open_report", 1)))
	ranked = []
	if assignments:
		for user, cells in _forecasts(assignments, weeks, show_utilization):
			overload = max(cell["hours"] - cell["capacity"] for cell in cells)
			if not only_overloaded or overload > 0:
				ranked.append((max(0, overload), people[user], cells))
	ranked.sort(key=lambda row: (-row[0], row[1].employee_name or "", row[1].name))
	limit = data.item_limit(options, 5)
	page = min(max(0, cint(options.get("page"))), max(0, len(ranked) - 1) // limit)
	selection = ranked[page * limit : (page + 1) * limit]
	photos = data.employee_photos(tuple(sorted(person.name for _, person, _ in selection)))
	return {
		"workspace": workspace,
		"view": "available" if options.get("view") == "available" else "heatmap",
		"periods": [{"start_date": week["start_date"], "end_date": week["end_date"]} for week in weeks],
		"only_overloaded": only_overloaded,
		"total": len(ranked),
		"limit": limit,
		"page": page,
		"report_participants": sorted(people) if open_report else [],
		"rows": [
			{
				"label": person.employee_name or person.name,
				"photo": photos.get(person.name),
				"weeks": cells,
				**({"user": person.user_id} if open_report else {}),
			}
			for _, person, cells in selection
		],
	}
