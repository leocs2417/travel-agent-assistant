"""One MCP search and, on platform mismatch, one REST comparison."""
import asyncio
from datetime import datetime
import json
import os
import time
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

import httpx
from dotenv import dotenv_values
from jsonschema import validate
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from client import ROOT, endpoint
from run_tests import safe_errors
from sample import redact, unpack

KEY = "AMAP_WEB_SERVICE_KEY"
RAW = ROOT / "poc/results/raw"
QUERY = "大连星海广场"


async def check(record):
    env = dotenv_values(ROOT / ".env")
    key = (env.get(KEY) or "").strip()
    override = KEY in os.environ and os.environ[KEY].strip() != key
    record["env_check"] = {
        "dotenv_key_present": bool(key),
        "conflicting_process_value": override,
        "web_key_differs_from_js_key": key != (env.get("AMAP_JS_API_KEY") or "").strip(),
    }
    if not key or override:
        return
    url = endpoint()
    parts = urlsplit(url)
    if (parts.scheme, parts.netloc, parts.path, parse_qs(parts.query)) != (
        "https", "mcp.amap.com", "/mcp", {"key": [key]}
    ):
        raise ValueError("Unexpected MCP endpoint or key")
    record["env_check"]["endpoint_matches_dotenv"] = True
    args = {"keywords": QUERY, "city": "大连", "citylimit": True}
    async with asyncio.timeout(30):
        async with streamable_http_client(url) as (reader, writer, _):
            async with ClientSession(reader, writer) as session:
                init = await session.initialize()
                record["mcp_protocol"] = init.protocolVersion
                schema = next(t["inputSchema"] for t in json.loads(
                    (RAW / "t01-tools.json").read_text())["tools"]
                    if t["name"] == "maps_text_search")
                validate(args, schema)
                row = {"service": "MCP", "args": args}
                record["calls"].append(row)
                start = time.monotonic()
                response = await session.call_tool("maps_text_search", args)
                row.update(elapsed_ms=round((time.monotonic() - start) * 1000),
                           tool_error=bool(response.isError))
                if not response.isError:
                    row["data"] = unpack(response)
                    return
                mismatch = any(block.type == "text" and "USERKEY_PLAT_NOMATCH" in block.text
                               for block in response.content)
                row["error"] = "USERKEY_PLAT_NOMATCH" if mismatch else "other_tool_error"
    if not mismatch:
        return
    params = {"keywords": QUERY, "region": "大连市", "city_limit": "true"}
    row = {"service": "REST POI 2.0", "args": params}
    record["calls"].append(row)
    start = time.monotonic()
    async with httpx.AsyncClient(timeout=15, follow_redirects=False) as client:
        result = await client.get("https://restapi.amap.com/v5/place/text",
                                  params={**params, "key": key})
    row.update(http_status=result.status_code, elapsed_ms=round((time.monotonic() - start) * 1000))
    data = result.json()
    row.update({field: data.get(field) for field in ("status", "info", "infocode", "count")})
    if data.get("status") == "1":
        row["data"] = data.get("pois")


if __name__ == "__main__":
    now = datetime.now(ZoneInfo("Asia/Shanghai"))
    record = {"started_at": now.isoformat(), "calls": []}
    try:
        asyncio.run(check(record))
    except Exception as exc:
        record["failure"] = safe_errors(exc)
    with (RAW / f"auth-{now:%Y%m%d-%H%M%S-%f}.json").open("x") as stream:
        stream.write(redact(record) + "\n")
    print("Auth probe evidence saved. Business calls:", len(record["calls"]))
