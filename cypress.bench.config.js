module.exports = {
	includeShadowDom: true,
	defaultCommandTimeout: 30000,
	pageLoadTimeout: 120000,
	requestTimeout: 180000,
	responseTimeout: 180000,
	viewportWidth: 1440,
	viewportHeight: 900,
	video: false,
	retries: { runMode: 0, openMode: 0 },
	env: { adminPassword: "admin" },
	e2e: {
		setupNodeEvents(on, config) {
			const { execFileSync } = require("node:child_process");
			const path = require("node:path");
			const site = process.env.FRAPPE_SITE || "localhost";
			function execute(method, args) {
				const output = execFileSync(
					"bench",
					["--site", site, "execute", method, "--args", JSON.stringify(args)],
					{
						cwd: process.env.FRAPPE_BENCH_DIR || path.resolve(__dirname, "../.."),
						encoding: "utf8",
						timeout: 120000,
						env: { ...process.env, DEV_SERVER: "1" },
					}
				);
				return JSON.parse(output.trim().split("\n").at(-1));
			}
			function fixture(method, ...args) {
				const url = execute("frappe.utils.get_site_url", [site]);
				if (new URL(url).origin !== new URL(config.baseUrl).origin) {
					throw new Error("The Cypress URL must match the workload fixture site.");
				}
				return execute(
					`project_workload_assignment.project_workload_assignment.tests.ui_test_helpers.${method}`,
					args
				);
			}
			on("task", {
				teamForecastSeed: () => fixture("seed"),
				teamForecastCleanup: (key) => fixture("cleanup", key),
			});
		},
		baseUrl: "http://localhost:8000",
		specPattern: "cypress/integration/**/*.js",
		supportFile: "cypress/support/e2e.js",
		testIsolation: true,
	},
};
