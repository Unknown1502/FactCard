import { defineConfig, devices } from "@playwright/test";
import path from "node:path";

// Browser tests run against the REAL frontend (production build) and the REAL backend application.
// Only the local model and the public web are replaced, by the deterministic harness in services/api/tests/e2e_server.py.
const API_PORT = 8100;
const WEB_PORT = 3100;
const api = path.resolve(__dirname, "../../services/api");
const python = process.env.FACTCARD_PYTHON ?? "python";

export default defineConfig({
  testDir: "./e2e",
  timeout: 90_000,
  expect: { timeout: 15_000 },
  fullyParallel: false,
  workers: 1,           // one browser: kind to a CPU-only machine that may also be running a model
  retries: 0,
  reporter: [["list"], ["html", { open: "never", outputFolder: "playwright-report" }]],
  outputDir: "test-results",
  use: { baseURL: `http://127.0.0.1:${WEB_PORT}`, trace: "retain-on-failure", screenshot: "only-on-failure", acceptDownloads: true },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: [
    {
      // Fresh isolated SQLite file on every start.
      command: `"${python}" -m tests.e2e_server --port ${API_PORT}`,
      cwd: api, url: `http://127.0.0.1:${API_PORT}/api/v1/health`, reuseExistingServer: false, timeout: 120_000,
    },
    {
      // Needs `npm run build` first (see docs/TESTING.md).
      command: `npx next start -p ${WEB_PORT}`,
      env: { BACKEND_URL: `http://127.0.0.1:${API_PORT}` },
      url: `http://127.0.0.1:${WEB_PORT}`, reuseExistingServer: false, timeout: 120_000,
    },
  ],
});
