import { defineConfig } from "@playwright/test"

const baseURL = "https://localhost:8100"
export default defineConfig({
  testDir: "e2e",
  workers: 1,
  timeout: 20000,
  use: { baseURL, ignoreHTTPSErrors: true },
  webServer: {
    command: "cd .. && exec authentication/.venv/bin/python -m application.browser_test",
    url: baseURL + "/app",
    ignoreHTTPSErrors: true,
    gracefulShutdown: { signal: "SIGINT", timeout: 5000 },
  },
})
