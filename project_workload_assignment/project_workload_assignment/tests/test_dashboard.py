# Copyright (c) 2026, Dinext
"""Forecast widgets use the report's calendar and assignment engine under the viewer's permissions."""

from unittest import TestCase
from unittest.mock import Mock, patch

import frappe

from project_workload_assignment import dashboard
from project_workload_assignment.project_workload_assignment.project_workload.core import context_loaders
from project_workload_assignment.project_workload_assignment.project_workload.core.types import (
	WORKLOAD_FIXED_HOURS,
	WORKLOAD_PERCENT_FUND,
)
from project_workload_assignment.project_workload_assignment.project_workload.core.workload_engine import (
	WorkloadContext,
)
from project_workload_assignment.project_workload_assignment.project_workload.team_report import (
	chart_aggregates,
)


class TestTeamWorkload(TestCase):
	def setUp(self):
		self.data = Mock()
		self.data.item_limit.side_effect = lambda options, default: options.get("items", default)
		self.widgets = Mock()
		self.enterContext(patch.object(dashboard, "_services", return_value=(self.data, self.widgets)))

	def test_provider_preserves_overrides_and_waits_for_the_shared_renderer(self):
		try:
			from dinext_common.portal.cabinets import registry
		except ModuleNotFoundError as error:
			if error.name not in {"dinext_common.portal", "dinext_common.portal.cabinets"}:
				raise
			self.assertEqual(dashboard.provide(), {})
			return
		from dinext_common.dinext_dashboard.registry import Registry

		with patch.object(registry, "INSIGHTS_VERSION", 0, create=True):
			self.assertEqual(dashboard.provide(), {})
		with (
			patch.object(registry, "INSIGHTS_VERSION", 1, create=True),
			patch.object(registry, "_", side_effect=str),
			patch.object(dashboard, "_", side_effect=str),
		):
			provider = dashboard.provide()
		registered = Registry(**provider)
		key = "team-workload"
		default = registered.apply("My Team", [])[key]
		self.assertEqual([default[field] for field in ("x", "y", "w", "h")], [0, 40, 8, 11])
		self.assertEqual(default["kind"], "team_workload")
		existing = {"id": key, "title": "Custom", "y": 30}
		self.assertEqual(registered.apply("My Team", [existing])[key], existing)
		self.assertEqual(registered.apply("My Cabinet", []), {})

	def test_report_denied_or_team_missing_stops_before_loading_assignments(self):
		with (
			patch.object(dashboard, "_card_route", return_value=None) as route,
			patch.object(frappe, "db", Mock()),
			patch.object(
				frappe, "has_permission", side_effect=lambda doctype, _pt: doctype != "Task"
			) as allowed,
			patch.object(self.widgets, "actor", return_value=frappe._dict(name="lead")),
			patch.object(self.widgets, "team", return_value={}) as team,
			patch.object(self.data, "read") as read,
		):
			self.assertIsNone(dashboard.load("My Team", {"user": "outsider"}))
			route.assert_called_once_with("DocType", "Projects Workload Report")
			allowed.assert_not_called()
			route.return_value = "/app/projects-workload-report"
			self.assertIsNone(dashboard.load("My Team", {}))
			team.assert_not_called()
			allowed.side_effect = None
			allowed.return_value = True
			self.assertIsNone(dashboard.load("My Team", {"employee": "outsider"}))
			read.assert_not_called()

	def test_scope_intersects_employee_worker_assignment_task_and_project_access(self):
		window = {"date_from": "2026-12-14", "date_to": "2026-12-20"}
		records = {
			"Worker": [frappe._dict(name=n, wuser=n) for n in ("a", "denied")],
			"Project Workload Assignment": [
				frappe._dict(name=n, user="a", task=n, wl_value=1, **window)
				for n in ("visible", "denied", "hidden-task", "hidden-project")
			]
			+ [
				frappe._dict(name="missing-dates", user="a", task="visible", wl_value=1),
				frappe._dict(name="missing-user", task="visible", wl_value=1, **window),
			],
			"Task": [
				frappe._dict(name="visible", project="open"),
				frappe._dict(name="hidden-project", project="restricted"),
			],
			"Project": [frappe._dict(name="open")],
		}
		with (
			patch.object(self.data, "read", side_effect=lambda doctype, *args: records[doctype]) as read,
			patch.object(frappe, "get_installed_apps", return_value=[]),
			patch.object(frappe, "has_permission", side_effect=lambda _dt, _pt, doc: doc != "denied"),
		):
			rows = dashboard._assignments(["a", "denied"], "2026-12-14", "2026-12-20")
		self.assertEqual([row["name"] for row in rows], ["visible"])
		self.assertEqual(rows[0]["project_name"], "open")
		self.assertEqual(read.call_args_list[1].args[2]["user"], ["in", ["a"]])

	def test_unreadable_employees_never_reach_the_report_or_photos(self):
		members = {"private": frappe._dict(user_id="hidden"), "unlinked": frappe._dict(user_id=None)}
		with (
			patch.object(dashboard, "_can_read", return_value=True),
			patch.object(self.widgets, "actor", return_value=frappe._dict(name="lead")),
			patch.object(self.widgets, "team", return_value=members),
			patch.object(dashboard, "_readable_names", return_value={"unlinked"}),
			patch.object(dashboard, "_assignments") as fetch,
			patch.object(self.data, "employee_photos", create=True) as photos,
		):
			self.assertIsNone(dashboard.load("My Team", {"users": ["hidden"]}))
			fetch.assert_not_called()
			photos.assert_not_called()

	def _forecast(self, **options):
		people = {key: frappe._dict(name=key, employee_name=key, user_id=key) for key in ("Alex", "Bo")}
		context = WorkloadContext(
			users_data={
				name: {
					"wvalid_from": "2026-01-01",
					"wtype": "Employee",
					"hours_on_date": 6,
					"wholiday_list": "holidays",
					"tt_working_hours_on_date": "short",
				}
				for name in people
			},
			projects_data={"open": {}, "internal": {}},
			working_hours_overrides={"short": {"2026-12-15": 4}},
			holiday_date_sets={"holidays": {"2026-12-19": True, "2026-12-20": True}},
			user_absences={"Bo": [{"from_date": "2026-12-16", "to_date": "2026-12-16"}]},
			monthly_plan_cache={},
		)
		week = {"date_from": "2026-12-14", "date_to": "2026-12-20", "project_name": "open"}
		assignments = [
			{**week, "user": "Alex", "workload": WORKLOAD_PERCENT_FUND, "wl_value": 50},
			{**week, "user": "Bo", "workload": WORKLOAD_FIXED_HOURS, "wl_value": 22},
			{
				**week,
				"user": "Bo",
				"project_name": "internal",
				"workload": WORKLOAD_FIXED_HOURS,
				"wl_value": 6,
			},
		]
		with (
			patch.object(dashboard, "_can_read", return_value=True),
			patch.object(self.widgets, "actor", return_value=frappe._dict(name="lead")),
			patch.object(self.widgets, "team", return_value=people),
			patch.object(frappe, "get_installed_apps", return_value=[]),
			patch.object(frappe, "has_permission", return_value=True),
			patch.object(frappe.utils, "nowdate", return_value="2026-12-14"),
			patch.object(dashboard, "_assignments", return_value=assignments) as fetch,
			patch.object(self.data, "employee_photos", return_value={"Bo": "/files/bo.jpg"}, create=True),
			patch.object(
				chart_aggregates, "_build_workload_context", return_value=(context, context.users_data)
			),
			patch.object(
				context_loaders,
				"load_worker_utilization_tables",
				return_value={"Bo": [{"util_valid_from": "2026-12-14", "utilization": 0}]},
			),
			patch.object(
				context_loaders,
				"load_project_utilization_tables",
				return_value={"open": [{"pu_valid_from": "2026-01-01", "pu_included": "Да"}]},
			),
		):
			result = dashboard.load("My Team", {"user": "outsider", **options})
		self.assertEqual(fetch.call_args.args[0], ["Alex", "Bo"])
		return result

	def test_weekly_forecast_uses_report_calendars_and_eligible_utilization_only(self):
		result = self._forecast()
		self.assertEqual(result["workspace"], "My Team")
		self.assertEqual(len(result["periods"]), 4)
		self.assertEqual(result["periods"][-1]["end_date"], "2027-01-10")
		bo, alex = result["rows"]
		self.assertEqual(bo["photo"], "/files/bo.jpg")
		self.assertEqual(bo["user"], "Bo")
		self.assertEqual(bo["weeks"][0], {"hours": 28, "capacity": 22, "utilization": 22, "overload": True})
		self.assertEqual(
			alex["weeks"][0], {"hours": 14, "capacity": 28, "utilization": None, "overload": False}
		)
		self.assertEqual(bo["weeks"][1]["utilization"], 0)
		self.assertNotIn("actual", str(result))

	def test_filters_and_drilldown_are_per_widget_and_do_not_hide_late_overloads(self):
		result = self._forecast(weeks=2, view="available", items=1, open_report=0, show_utilization=0)
		self.assertEqual(len(result["periods"]), 2)
		self.assertEqual(result["view"], "available")
		self.assertEqual([row["label"] for row in result["rows"]], ["Bo"])
		self.assertNotIn("user", result["rows"][0])
		self.assertEqual(result["report_participants"], [])
		self.assertNotIn("utilization", result["rows"][0]["weeks"][0])
		second_page = self._forecast(items=1, page=99)
		self.assertEqual(second_page["rows"][0]["user"], "Alex")
		self.assertEqual(second_page["report_participants"], ["Alex", "Bo"])
		overloaded = self._forecast(only_overloaded=1)
		self.assertEqual(overloaded["total"], 1)
		self.assertEqual(overloaded["report_participants"], ["Alex", "Bo"])
		self.assertEqual(len(self._forecast(weeks=-2)["periods"]), 1)
		self.assertEqual(len(self._forecast(weeks=100000)["periods"]), 13)
