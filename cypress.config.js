const { defineConfig } = require("cypress");
const { execFileSync } = require("node:child_process");

module.exports = defineConfig({
	video: true,
	videosFolder: "cypress/videos",
	screenshotsFolder: "cypress/screenshots",
	screenshotOnRunFailure: true,
	e2e: {
		supportFile: false,
		specPattern: "cypress/e2e/**/*.cy.js",
		baseUrl: "http://127.0.0.1:4173",
		setupNodeEvents(on, config) {
			if (!config.env.teamForecast) return config;
			const benchPath = process.env.DINEXT_BENCH_PATH;
			const site = config.env.site || "localhost";
			const fixture = (method, args = []) => {
				const output = execFileSync("bench", [
					"--site", site, "execute",
					`project_workload_assignment.project_workload_assignment.tests.ui_test_helpers.${method}`,
					"--args", JSON.stringify(args),
				], { cwd: benchPath, env: { ...process.env, DEV_SERVER: "1" }, encoding: "utf8" });
				return JSON.parse(output.trim().split("\n").at(-1));
			};
			on("task", {
				teamForecastSeed: () => fixture("seed"),
				teamForecastCleanup: (key) => fixture("cleanup", [key]),
			});
			config.baseUrl = "http://localhost:8000";
			config.supportFile = "cypress/support/e2e.js";
			config.specPattern = "cypress/integration/team_workload.js";
			return config;
		},
	},
});
