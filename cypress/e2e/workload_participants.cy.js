describe("Workload report participant navigation", () => {
	it("passes the whole selection once and replaces it on individual navigation", () => {
		cy.visit("/cypress/fixtures/workload_base_selector.html");
		cy.window().then(async (win) => {
			const route = cy.stub();
			win.frappe = { ...win.frappe, set_route: route };
			const navigation = await win.eval(
				"import('/project_workload_assignment/public/js/workload-reports/common/table/navigation.js')"
			);
			const team = ["first@example.invalid", "second@example.invalid"];
			navigation.openTeamReportForParticipants([...team, team[0]]);
			expect(route).to.have.been.calledWith("Form", "Projects Workload Report", "Projects Workload Report");
			expect(navigation.consumeWorkloadReportParticipants()).to.deep.equal(team);
			expect(navigation.consumeWorkloadReportParticipants()).to.equal(null);
			navigation.openTeamReportForUser(team[1]);
			expect(navigation.consumeWorkloadReportParticipants()).to.deep.equal([team[1]]);
		});
	});
});
