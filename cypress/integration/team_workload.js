// The native Desk form can finish its resize on the next frame after a viewport change.
Cypress.on("uncaught:exception", (error) => {
	if (error.message.includes("ResizeObserver loop completed with undelivered notifications.")) return false;
});

const api = "dinext_common.dinext_dashboard.api.";
const card = '[data-portal-widget="team-workload"]';

describe("My Team workload forecast", () => {
	let fixture;

	before(() => {
		cy.task("teamForecastSeed", null, { log: false }).then((result) => {
			fixture = result;
		});
	});
	after(() => {
		if (fixture) cy.task("teamForecastCleanup", fixture.key);
	});

	it("opens the full team from a paged forecast and supports selecting one participant", () => {
		cy.login(fixture.lead, fixture.password);
		cy.openDesk("/app/my-team");
		cy.call(api + "get_dashboard", { workspace: "My Team" }).then(({ body }) => {
			const widget = body.message.widgets.find((row) => row.id === "team-workload");
			expect(widget.data.rows.map((row) => row.user)).to.deep.equal([fixture.employee]);
			expect(widget.data.report_participants).to.deep.equal(fixture.participants);
			expect(widget.data.total).to.equal(2);
			expect(widget.data.rows[0].weeks[0]).to.deep.equal({
				hours: 48,
				capacity: 42,
				utilization: 48,
				overload: true,
			});
		});
		cy.get(card).should("contain.text", "Прогноз загрузки команды");
		cy.get(card).find(".pwa-forecast-person .avatar").should(($avatar) => {
			$avatar[0].scrollIntoView({ block: "center", behavior: "instant" });
			expect($avatar).to.be.visible;
		});
		cy.get(card)
			.find(".pwa-forecast-week")
			.should("have.length", 4)
			.first()
			.should("contain.text", "48 / 42 ч")
			.and("contain.text", "Перегрузка")
			.and("contain.text", "Прогноз утилизации 48 ч");
		cy.get(card).contains("button", "Свободные часы").click();
		cy.get(card).find(".pwa-forecast-week").first().should("contain.text", "-6 ч");
		cy.viewport(390, 844);
		cy.get(card)
			.find(".pwa-forecast")
			.should(($view) => {
				expect($view[0].scrollWidth).to.be.at.most($view[0].clientWidth);
			});
		cy.viewport(Cypress.config("viewportWidth"), Cypress.config("viewportHeight"));
		cy.intercept("**/api/method/project_workload_assignment.api.pwr_run_team_workload_grid_canonical").as("workload");
		cy.get(card).contains("button", "Отчёт по загрузке команды").click();
		cy.window().its("cur_frm.doctype").should("eq", "Projects Workload Report");
		cy.wait("@workload").then(({ request, response }) => {
			const sent = typeof request.body === "string"
				? new URLSearchParams(request.body).get("participants")
				: request.body.participants;
			expect(typeof sent === "string" ? JSON.parse(sent) : sent).to.deep.equal(fixture.participants);
			expect(response.body.message.meta.total_users).to.equal(2);
		});
		cy.window().should((win) => {
			expect(win.cur_frm._wrForm.getArgs().participants).to.deep.equal(fixture.participants);
		});
		cy.openDesk("/app/my-team");
		cy.get(card).contains("button", "Елена Морозова").click();
		cy.window().its("cur_frm.doc.user").should("eq", fixture.employee);
		cy.window().should((win) => {
			expect(win.cur_frm._wrForm.getArgs().participants).to.deep.equal([fixture.employee]);
		});
	});
});
