import { defineConfig, devices } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  retries: 0,
  use: { baseURL: "http://127.0.0.1:3000", trace: "retain-on-failure" },
  projects: [
    { name: "mobile", use: { ...devices["Desktop Chrome"], viewport: { width: 360, height: 780 } } },
    { name: "tablet", use: { ...devices["Desktop Chrome"], viewport: { width: 768, height: 960 } } },
    { name: "desktop", use: { ...devices["Desktop Chrome"], viewport: { width: 1280, height: 800 } } },
  ],
  webServer: [
    { command: "python tests/m4_web_fixture.py", cwd: "..",
      url: "http://127.0.0.1:8000/openapi.json", reuseExistingServer: !process.env.CI, timeout: 120000 },
    { command: "node node_modules/next/dist/bin/next start -H 127.0.0.1 -p 3000",
      url: "http://127.0.0.1:3000", reuseExistingServer: !process.env.CI, timeout: 120000 },
  ],
});
