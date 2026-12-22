import { defineConfig, devices } from "@playwright/test";

/**
 * End-to-end tests against a running web app and API (see e2e/README.md).
 * They use the real backend, so they are run by hand, not in CI.
 */
export default defineConfig({
  testDir: "./e2e",
  timeout: 120_000,
  expect: { timeout: 30_000 },
  fullyParallel: false,
  workers: 1,
  reporter: [["list"]],
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://localhost:3000",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [
    {
      name: "chromium",
      // E2E_CHANNEL=chrome uses an installed Google Chrome instead of Playwright's own build.
      use: { ...devices["Desktop Chrome"], channel: process.env.E2E_CHANNEL || undefined },
    },
  ],
});
