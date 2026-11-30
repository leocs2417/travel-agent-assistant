import { afterEach, describe, expect, it, vi } from "vitest";
import { NextRequest } from "next/server";
import { GET } from "@/app/api/v1/%5FAMapService/[...path]/route";

const request = (path: string, query = "") =>
  new NextRequest("http://localhost:3000/api/v1/_AMapService/" + path + query, {
    headers: { cookie: "travel_session=synthetic" },
  });
const params = (path: string) => ({
  params: Promise.resolve({ path: path.split("/") }),
});

afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

function enable() {
  vi.stubEnv("AMAP_MAP_ENABLED", "1");
  vi.stubEnv("AMAP_JS_SECURITY_CODE", "test-only-code");
  vi.stubEnv("NEXT_PUBLIC_AMAP_JS_API_KEY", "test-only-key");
}

describe("AMap server proxy", () => {
  it("rejects disabled and non-allowlisted requests before fetching", async () => {
    const fetch = vi.fn();
    vi.stubGlobal("fetch", fetch);
    vi.stubEnv("AMAP_MAP_ENABLED", "0");
    expect(
      (await GET(request("v3/log/init"), params("v3/log/init"))).status,
    ).toBe(404);
    enable();
    expect(
      (await GET(request("v5/place/text"), params("v5/place/text"))).status,
    ).toBe(404);
    expect(fetch).not.toHaveBeenCalled();
  });
  it("requires a session, fixes the target and keeps the code server-side", async () => {
    enable();
    const fetch = vi
      .fn()
      .mockResolvedValueOnce(new Response(null, { status: 401 }));
    vi.stubGlobal("fetch", fetch);
    expect(
      (await GET(request("v3/log/init"), params("v3/log/init"))).status,
    ).toBe(401);
    expect(fetch).toHaveBeenCalledTimes(1);
    fetch
      .mockResolvedValueOnce(new Response("{}"))
      .mockResolvedValueOnce(new Response('{"echo":"test-only-code"}'));
    const path = "v4/map/styles";
    const response = await GET(
      request(path, "?jscode=caller&key=caller"),
      params(path),
    );
    expect(await response.text()).toBe('{"echo":"[REDACTED]"}');
    const [target, init] = fetch.mock.calls[2];
    expect(String(target)).toBe(
      "https://webapi.amap.com/v4/map/styles?jscode=test-only-code&key=test-only-key",
    );
    expect(init.redirect).toBe("error");
    expect(init.headers).toBeUndefined();
  });
});

it("keeps the map upstream closed for an authenticated pilot session", async () => {
  enable();
  const fetch = vi
    .fn()
    .mockResolvedValue(
      new Response("{}", { headers: { "X-Travel-Map-Disabled": "pilot" } }),
    );
  vi.stubGlobal("fetch", fetch);
  const path = "v4/map/styles";
  expect((await GET(request(path), params(path))).status).toBe(404);
  expect(fetch).toHaveBeenCalledTimes(1);
});
