# Copyright (c) 2026, Dinext
"""Local CLI fixtures for the My Team workload card. No runtime HTTP endpoints."""

import json
import re
from datetime import timedelta

import frappe
from dinext_common.tests import portal_cabinet_ui
from dinext_common.dinext_dashboard import layouts
from frappe.utils import getdate

from project_workload_assignment.dashboard import ASSIGNMENT, REPORT
from project_workload_assignment.project_workload_assignment.project_workload.core.types import (
	WORKLOAD_FIXED_HOURS,
)

SOURCES = ("Worker", "Project", "Task", ASSIGNMENT)


def seed():
	fixture = portal_cabinet_ui.seed()
	try:
		_add_workload(fixture)
		frappe.db.commit()
		return fixture
	except Exception:
		frappe.db.rollback()
		cleanup(fixture["key"])
		raise


def _add_workload(fixture):
	key = fixture["key"]
	prefix = f"Forecast {key} "
	lead = fixture["lead"]
	company = frappe.db.get_value("Employee", {"user_id": lead}, "company")
	member = frappe.db.get_value("Employee", {"user_id": fixture["employee"]}, "name")
	peer = f"cabinet-{key}-peer@example.invalid"
	frappe.db.set_value("Employee", {"user_id": peer}, "reports_to", member)
	fixture["participants"] = sorted([fixture["employee"], peer])
	layouts.write("My Team", lead, {"team-workload": {"options": json.dumps({"items": 1})}})

	def add(doctype, suffix, **fields):
		# Keep the dashboard test independent of project creation, scheduling and notification hooks.
		name = prefix + suffix
		frappe.get_doc({"doctype": doctype, "name": name, **fields}).db_insert()
		if doctype in SOURCES:
			add("DocShare", f"Share {suffix}", user=lead, share_doctype=doctype, share_name=name, read=1)
		return name

	# Limit the test role to owned or explicitly shared documents on the synthetic site.
	for doctype in (*SOURCES, REPORT):
		layer = "Custom DocPerm" if frappe.db.exists("Custom DocPerm", {"parent": doctype}) else "DocPerm"
		add(
			layer,
			f"Permission {doctype}",
			parent=doctype,
			parenttype="DocType",
			parentfield="permissions",
			role=f"Cabinet access {key}",
			permlevel=0,
			read=1,
			if_owner=int(doctype != REPORT),
		)
		frappe.clear_cache(doctype=doctype)

	today = getdate()
	monday = today - timedelta(days=today.weekday())
	project = add("Project", "Project", project_name=prefix + "Project", company=company, status="Open")
	add(
		"Project Utilization Table",
		"Included",
		parent=project,
		parenttype="Project",
		parentfield="custom_project_utilization",
		pu_valid_from=monday,
		pu_included="Да",
		idx=1,
	)
	task = add("Task", "Task", subject=prefix + "Task", project=project, status="Open")
	role = add("Project Role", "Role", role_name=prefix + "Role")
	template = add("Timesheet Template", "Template", ttsubject=prefix + "Template", hours_on_date=6)
	for suffix, user, allocation in (("member", fixture["employee"], 48), ("peer", peer, 6), ("lead", lead, 9)):
		worker = add(
			"Worker",
			f"Worker {suffix}",
			wuser=user,
			wfullname=prefix + suffix,
			wtimesheet_template=template,
			wvalid_from=monday,
			wtype="Employee",
		)
		add(
			"Worker Utilization Table",
			f"Plan {suffix}",
			parent=worker,
			parenttype="Worker",
			parentfield="utilization",
			util_valid_from=monday,
			utilization=75,
			idx=1,
		)
		add(
			ASSIGNMENT,
			f"Assignment {suffix}",
			user=user,
			role=role,
			task=task,
			date_from=monday,
			date_to=monday + timedelta(days=6),
			workload=WORKLOAD_FIXED_HOURS,
			wl_value=allocation,
		)
	frappe.clear_cache(user=lead)


def cleanup(key):
	portal_cabinet_ui.guard()
	if not isinstance(key, str) or not re.fullmatch(r"[a-z0-9]{9}", key):
		raise ValueError("Invalid workload fixture key")
	for doctype in (
		"DocShare",
		ASSIGNMENT,
		"Task",
		"Project Role",
		"Project Utilization Table",
		"Project",
		"Worker Utilization Table",
		"Worker",
		"Timesheet Template",
	):
		frappe.db.delete(doctype, {"name": ["like", f"Forecast {key} %"]})
	portal_cabinet_ui.cleanup(key)
	for doctype in (*SOURCES, REPORT):
		frappe.clear_cache(doctype=doctype)
	return True
