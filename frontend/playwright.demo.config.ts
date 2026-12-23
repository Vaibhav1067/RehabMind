import { defineConfig, devices } from "@playwright/test";

// The open demo (OPEN_DEMO=true): no sign-in, so it needs its own API process.
export default defineConfig({
  testDir: "./e2e",
  testMatch: "demo.spec.ts",
  timeout: 60_000,
  expect: { timeout: 15_000 },
  workers: 1,
  reporter: [["list"]],
  use: { baseURL: "http://localhost:3000", trace: "retain-on-failure" },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: [
    {
      command: "uv run uvicorn app.main:app --port 8000",
      cwd: "../backend",
      url: "http://localhost:8000/api/health/live",
      reuseExistingServer: false,
      timeout: 120_000,
      env: { ...process.env, OPEN_DEMO: "true" } as Record<string, string>,
    },
    {
      command: "npm run dev",
      url: "http://localhost:3000/credits",
      reuseExistingServer: false,
      timeout: 180_000,
    },
  ],
});
