import { afterEach, expect, it, vi } from "vitest";
import { checkHealth } from "../src/lib/health";

afterEach(() => vi.unstubAllGlobals());

it("uses the same-origin endpoint and checks the response body", async () => {
  const fetchMock = vi.fn().mockResolvedValue(Response.json({ status: "ok" }));
  vi.stubGlobal("fetch", fetchMock);
  const { signal } = new AbortController();

  await expect(checkHealth(signal)).resolves.toBe(true);
  expect(fetchMock).toHaveBeenCalledWith("/api/health", {
    cache: "no-store",
    signal,
  });
});

it.each([
  [Response.json({ status: "ok" }, { status: 503 })],
  [Response.json({ status: "unexpected" })],
  [new Response("invalid JSON")],
])("rejects an unhealthy or malformed response", async (response) => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(response));
  await expect(checkHealth(new AbortController().signal)).resolves.toBe(false);
});

it("reports a network failure as unavailable", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockRejectedValue(new TypeError("network failure")),
  );
  await expect(checkHealth(new AbortController().signal)).resolves.toBe(false);
});
