"""T01: initialize the session and enumerate live tool schemas."""
import asyncio
import json
import time

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from client import ROOT, endpoint


def safe_errors(error):
    if isinstance(error, BaseExceptionGroup):
        return [item for child in error.exceptions for item in safe_errors(child)]
    if isinstance(error, httpx.HTTPStatusError):
        return [f"HTTP {error.response.status_code}"]
    return [type(error).__name__]


async def discover():
    async with asyncio.timeout(30):
        async with streamable_http_client(endpoint()) as (reader, writer, _):
            async with ClientSession(reader, writer) as session:
                initialized = await session.initialize()
                tools = []
                cursor = None
                for _ in range(10):
                    page = await session.list_tools(cursor=cursor)
                    tools.extend(tool.model_dump(mode="json") for tool in page.tools)
                    cursor = page.nextCursor
                    if not cursor:
                        return {
                            "protocol": initialized.protocolVersion,
                            "tools": tools,
                        }
                raise RuntimeError("Tool list exceeded pagination limit")


if __name__ == "__main__":
    started = time.monotonic()
    try:
        inventory = asyncio.run(discover())
    except Exception as exc:
        print("T01:", ", ".join(safe_errors(exc)))
        raise SystemExit(1) from None
    inventory["latency_ms"] = round((time.monotonic() - started) * 1000)
    path = ROOT / "poc/results/raw/t01-tools.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    # Redact any credential values echoed in server-supplied metadata.
    import os
    payload = json.dumps(inventory, ensure_ascii=False, indent=2)
    for name in ("AMAP_WEB_SERVICE_KEY", "AMAP_JS_API_KEY", "AMAP_JS_SECURITY_CODE"):
        value = os.getenv(name)
        if value:
            payload = payload.replace(value, "[REDACTED]")
    path.write_text(payload + "\n")
    print("T01 tool count:", len(inventory["tools"]))
