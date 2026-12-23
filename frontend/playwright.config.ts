import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 60_000,
  expect: {
    timeout: 15_000,
  },
  reporter: [["list"]],
  use: {
    baseURL: "http://127.0.0.1:3002",
    headless: true,
    trace: "off",
  },
  webServer: [
    {
      command: "../.venv/bin/python e2e/e2e_backend.py",
      url: "http://127.0.0.1:8002/health",
      reuseExistingServer: false,
      timeout: 60_000,
    },
    {
      command:
        "NEXT_PUBLIC_API_URL=http://127.0.0.1:8002 NEXT_PUBLIC_DEMO_MODE=false npx next dev -p 3002 -H 127.0.0.1",
      url: "http://127.0.0.1:3002/login",
      reuseExistingServer: false,
      timeout: 90_000,
    },
  ],
});
