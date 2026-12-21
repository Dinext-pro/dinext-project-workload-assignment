import { openTeamReportForParticipants, openTeamReportForUser } from "./workload-reports/common/table/navigation";

const { register, el, button, avatar } = window.dinext_common.dashboard.insights;

function renderWeek(parent, period, cell, free, date, number) {
	const { hours, capacity, overload } = cell;
	const week = el(parent, "div", "", "pwa-forecast-week");
	const range = date.formatRange(
		new Date(period.start_date + "T12:00:00"),
		new Date(period.end_date + "T12:00:00")
	);
	el(week, "div", range, "dx-meta");
	if (overload) week.classList.add("pwa-overload");
	else if (!free && hours > 0) {
		week.classList.add(
			hours === capacity ? "pwa-full" : hours * 2 >= capacity ? "pwa-busy" : "pwa-light"
		);
	}
	const value = free
		? __("{0} h", [number.format(capacity - hours)])
		: __("{0} / {1} h", [number.format(hours), number.format(capacity)]);
	el(week, "strong", value);
	if (overload) el(week, "div", __("Overload"), "dx-negative");
	else if (!capacity) el(week, "div", __("No capacity"), "dx-meta");
	if ("utilization" in cell) {
		const value =
			cell.utilization == null
				? __("No utilization data")
				: __("Forecast utilization {0} h", [number.format(cell.utilization)]);
		el(week, "div", value, "dx-meta");
	}
}

function renderPerson(parent, row) {
	const person = el(parent, "div", "", "dx-entry pwa-forecast-person");
	avatar(person, row.label, row.photo);
	if (!row.user) {
		el(person, "strong", row.label);
		return;
	}
	const name = button(
		person,
		row.label,
		() => openTeamReportForUser(row.user),
		"btn btn-link btn-xs"
	);
	name.title = __("Open workload report for {0}", [row.label]);
	name.setAttribute("aria-label", name.title);
}

register("team_workload", (parent, data, change) => {
	const container = el(parent, "div", "", "pwa-forecast");
	if (data.report_participants?.length) {
		button(container, __("Team workload report"), () => {
			openTeamReportForParticipants(data.report_participants);
		});
	}
	if (!data.rows.length) {
		el(
			container,
			"p",
			data.only_overloaded
				? __("No overload in visible assignments")
				: __("No visible assignments in this period"),
			"dx-meta"
		);
		return;
	}
	const locale = (frappe.boot.lang || "en").replaceAll("_", "-");
	const date = new Intl.DateTimeFormat(locale, { month: "2-digit", day: "2-digit" });
	const number = new Intl.NumberFormat(locale, { maximumFractionDigits: 2 });
	const free = data.view === "available";
	const header = el(container, "div", "", "dx-line flex-wrap");
	el(header, "span", free ? __("Free hours") : __("Assigned hours / capacity"), "dx-meta");
	button(header, free ? __("Workload heatmap") : __("Free hours"), () => {
		change({ view: free ? "heatmap" : "available" });
	});
	for (const row of data.rows) {
		const group = el(container, "section", "", "pwa-forecast-row");
		group.setAttribute("aria-label", row.label);
		renderPerson(group, row);
		const weeks = el(group, "div", "", "pwa-forecast-weeks");
		row.weeks.forEach((cell, i) =>
			renderWeek(weeks, data.periods[i], cell, free, date, number)
		);
	}
	if (data.total > data.limit) {
		const pages = el(container, "div", "", "dx-line flex-wrap");
		const count = Math.ceil(data.total / data.limit);
		button(pages, __("Previous page"), () => change({ page: data.page - 1 })).disabled =
			!data.page;
		el(pages, "span", __("Page {0} of {1}", [data.page + 1, count]), "dx-meta");
		button(pages, __("Next page"), () => change({ page: data.page + 1 })).disabled =
			data.page + 1 >= count;
	}
});
