import type { NextRequest } from "next/server";

const allowed = new Map([
  ["v3/log/init", "https://restapi.amap.com"],
  ["v4/map/styles", "https://webapi.amap.com"],
]);

export async function GET(
  request: NextRequest,
  { params }: { params: Promise<{ path: string[] }> },
) {
  const code = process.env.AMAP_JS_SECURITY_CODE;
  const key = process.env.NEXT_PUBLIC_AMAP_JS_API_KEY;
  const path = (await params).path.join("/");
  const upstream = allowed.get(path);
  if (process.env.AMAP_MAP_ENABLED !== "1" || !code || !key || !upstream) {
    return new Response(null, { status: 404 });
  }
  try {
    const backend = process.env.BACKEND_ORIGIN || "http://127.0.0.1:8000";
    const session = await fetch(backend + "/api/v1/auth/me", {
      headers: { cookie: request.headers.get("cookie") ?? "" },
      cache: "no-store",
      redirect: "error",
      signal: AbortSignal.timeout(3000),
    });
    if (!session.ok)
      return new Response(null, { status: session.status === 401 ? 401 : 502 });
    if (session.headers.has("x-travel-map-disabled"))
      return new Response(null, { status: 404 });
    const target = new URL("/" + path, upstream);
    target.search = request.nextUrl.search;
    target.searchParams.set("key", key);
    target.searchParams.set("jscode", code);
    const response = await fetch(target, {
      cache: "no-store",
      redirect: "error",
      signal: AbortSignal.timeout(8000),
    });
    const contentType =
      response.headers.get("content-type") ?? "application/json";
    if (contentType.toLowerCase().includes("text/html"))
      return new Response(null, { status: 502 });
    return new Response(
      response.status === 204
        ? null
        : (await response.text()).replaceAll(code, "[REDACTED]"),
      {
        status: response.status,
        headers: {
          "Content-Type": contentType,
          "Cache-Control": "no-store",
          "X-Content-Type-Options": "nosniff",
          "Cross-Origin-Resource-Policy": "same-origin",
        },
      },
    );
  } catch {
    return new Response(null, { status: 502 });
  }
}
