import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  timeout: 90_000,
  use: {
    baseURL: "http://127.0.0.1:18766",
    browserName: "chromium",
    ...(process.env.AODEV_E2E_BROWSER
      ? { launchOptions: { executablePath: process.env.AODEV_E2E_BROWSER } }
      : {}),
  },
  webServer: {
    command: "node scripts/e2e-server.mjs",
    url: "http://127.0.0.1:18766/v1/info",
    reuseExistingServer: false,
    timeout: 30000,
  },
});
