import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  // Browser scenarios share the offline FastAPI process and its peer rate limiter.
  workers: 1,
  use: {
    baseURL: "http://localhost:3000",
    channel: process.env.PLAYWRIGHT_CHANNEL || undefined,
  },
  webServer: [
    {
      command:
        "uv run --directory ../backend --locked python -m uvicorn --app-dir tests browser_app:app --host 127.0.0.1 --port 8000 --workers 1 --no-proxy-headers",
      url: "http://127.0.0.1:8000/health",
    },
    {
      command: "pnpm dev",
      url: "http://localhost:3000/",
      env: {
        BACKEND_ORIGIN: "http://127.0.0.1:8000",
        TRAVEL_UI_PREVIEW: "1",
        AMAP_MAP_ENABLED: "1",
        NEXT_PUBLIC_AMAP_JS_API_KEY: "synthetic-browser-key",
        AMAP_JS_SECURITY_CODE: "synthetic-browser-code",
      },
    },
  ],
});
