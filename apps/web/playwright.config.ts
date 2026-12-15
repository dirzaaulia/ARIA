import { defineConfig } from "@playwright/test";

const API_URL = "http://127.0.0.1:8798";
const WEB_URL = "http://127.0.0.1:3099";

export default defineConfig({
  testDir: "./e2e",
  timeout: 60_000,
  retries: process.env.CI ? 1 : 0,
  use: {
    baseURL: WEB_URL,
    // Locally reuse the installed Edge; CI installs Playwright's Chromium.
    channel: process.env.CI ? undefined : "msedge",
    trace: "retain-on-failure",
  },
  webServer: [
    { command: "node e2e/mock-llm.mjs", url: "http://127.0.0.1:8799", reuseExistingServer: false },
    {
      command: "uv run --project ../api python e2e/serve_api.py 8798",
      url: `${API_URL}/health`,
      timeout: 120_000,
      reuseExistingServer: false,
    },
    {
      command: "npx next build && npx next start -H 127.0.0.1 -p 3099",
      url: WEB_URL,
      env: { NEXT_PUBLIC_API_URL: API_URL },
      timeout: 300_000,
      reuseExistingServer: false,
    },
  ],
});
