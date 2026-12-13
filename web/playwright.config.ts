import { fileURLToPath } from "node:url";
import { defineConfig } from "@playwright/test";

// Everything is launched from the repository root. Base e2e runs against the real
// Python server (conformance/stub backend) serving web/dist and the v1 API, so the
// UI is exercised against production responses. Resolve the root from this config's
// location so the command works no matter which directory Playwright is invoked from.
const repoRoot = fileURLToPath(new URL("..", import.meta.url));

const PORT = Number(process.env.AODEV_E2E_PORT ?? 18766);
const BASE_URL = `http://127.0.0.1:${PORT}`;

export default defineConfig({
  testDir: "./e2e",
  timeout: 90_000,
  // A single real server instance with a disposable SQLite store backs every spec, so
  // tests run serially and reset their own state through the API before each run.
  fullyParallel: false,
  workers: 1,
  use: {
    baseURL: BASE_URL,
    browserName: "chromium",
    ...(process.env.AODEV_E2E_BROWSER
      ? { launchOptions: { executablePath: process.env.AODEV_E2E_BROWSER } }
      : {}),
  },
  webServer: {
    command: `uv run python scripts/conformance_py.py --serve-authenticated ${PORT}`,
    cwd: repoRoot,
    url: `${BASE_URL}/v1/info`,
    reuseExistingServer: false,
    timeout: 60_000,
    env: {
      CONFORMANCE_TOKEN: "e2e-secret",
      AODEV_SERVER_WEB_DIR: "web/dist",
      AODEV_LOG_LEVEL: "WARNING",
      // The authorized deterministic proposer the change-plan review spec needs.
      AODEV_E2E_CHANGE_PLANS: "1",
      AODEV_E2E_COMMANDS: "1",
      AODEV_E2E_PROJECTS: "1",
      AODEV_CONFORMANCE_OPENSPEC: "1",
      AODEV_CONFORMANCE_DELEGATION:
        process.env.AODEV_CONFORMANCE_DELEGATION ?? "0",
    },
  },
});
