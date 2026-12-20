import { defineConfig } from "@playwright/test";
import { resolve } from "node:path";
import { tmpdir } from "node:os";
import { mkdtempSync } from "node:fs";
const win = process.platform === "win32";
const python = win ? "..\\.venv\\Scripts\\python.exe" : "../.venv/bin/python";
export default defineConfig({
  testDir: "e2e",
  workers: 1,
  timeout: 120000,
  use: {
    baseURL: "http://127.0.0.1:5173",
    viewport: { width: 1440, height: 900 },
    launchOptions: process.env.RIGOR_TEST_BROWSER
      ? {
          executablePath: process.env.RIGOR_TEST_BROWSER,
          args: ["--no-sandbox", "--disable-dev-shm-usage"],
        }
      : win
        ? { channel: "msedge" }
        : {},
  },
  webServer: [
    {
      command:
        python +
        " -m uvicorn backend.main:app --app-dir .. --host 127.0.0.1 --port 8000",
      url: "http://127.0.0.1:8000/api/health",
      env: { RIGOR_DATA: mkdtempSync(resolve(tmpdir(), "rigor-ui-")) },
      timeout: 90000,
    },
    { command: "npm run dev", url: "http://127.0.0.1:5173", timeout: 90000 },
  ],
});
