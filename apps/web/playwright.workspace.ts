import { defineConfig } from "@playwright/test"
const baseURL = "http://127.0.0.1:18791"
export default defineConfig({
  testDir: "tests",
  testMatch: ["workspace.spec.ts", "interaction.spec.ts", "history.spec.ts", "admission.spec.ts"],
  workers: 1,
  webServer: { command: "npm run start -- --port 18791", url: baseURL, reuseExistingServer: false },
  use: { baseURL, channel: "chrome", serviceWorkers: "block", trace: "off" },
})
