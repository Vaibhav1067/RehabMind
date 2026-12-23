import { defineConfig, devices } from "@playwright/test";

// E2E runs against local dev infrastructure (docker compose) with seeded dev accounts.
export default defineConfig({
  testDir: "./e2e",
  testIgnore: "demo.spec.ts", // needs the open demo: playwright.demo.config.ts
  globalSetup: "./e2e/global-setup.ts",
  timeout: 60_000,
  expect: { timeout: 15_000 },
  fullyParallel: false,
  workers: 1,
  reporter: [["list"]],
  use: {
    baseURL: "http://localhost:3000",
    trace: "retain-on-failure",
    permissions: ["microphone"],
    launchOptions: {
      // Fake microphone: a test tone by default, or synthetic speech from E2E_FAKE_AUDIO (wav).
      // Never real patient recordings.
      args: [
        "--use-fake-ui-for-media-stream",
        "--use-fake-device-for-media-stream",
        ...(process.env.E2E_FAKE_AUDIO
          ? [`--use-file-for-fake-audio-capture=${process.env.E2E_FAKE_AUDIO}`]
          : []),
      ],
    },
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: [
    {
      command: "uv run uvicorn app.main:app --port 8000",
      cwd: "../backend",
      url: "http://localhost:8000/api/health/live",
      reuseExistingServer: true,
      timeout: 120_000,
      // The suite signs in more than the production per-IP limit (30 per 15 minutes)
      // allows from one machine; lockout itself is covered by backend tests.
      env: {
        ...process.env,
        LOGIN_MAX_ATTEMPTS_PER_IP: "1000",
        OPEN_DEMO: "false",
      } as Record<string, string>,
    },
    {
      command: "uv run python -m app.workers.main",
      cwd: "../backend",
      wait: { stdout: /worker ready/ },
      reuseExistingServer: false,
      timeout: 180_000,
    },
    {
      command: "npm run dev",
      url: "http://localhost:3000/login",
      reuseExistingServer: true,
      timeout: 180_000,
    },
  ],
});
