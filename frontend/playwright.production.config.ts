import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e-production",
  use: {
    baseURL: "http://localhost:3100",
    channel: process.env.PLAYWRIGHT_CHANNEL || undefined,
  },
  webServer: [
    {
      command:
        "uv run --directory ../backend --locked python -m uvicorn --app-dir tests browser_app:app --host 127.0.0.1 --port 8000 --workers 1 --no-proxy-headers",
      url: "http://127.0.0.1:8000/health",
    },
    {
      command: "pnpm start --port 3100",
      url: "http://localhost:3100/",
      env: { TRAVEL_UI_PREVIEW: "1", AMAP_MAP_ENABLED: "0" },
    },
  ],
});
