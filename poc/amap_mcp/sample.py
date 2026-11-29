"""Collect bounded Phase 0 observations using the discovered tool schemas."""
import asyncio
from datetime import datetime
import json
import os
import sys
import time
import httpx
from zoneinfo import ZoneInfo

from jsonschema import validate
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from client import ROOT, endpoint
from run_tests import safe_errors

RAW = ROOT / "poc/results/raw"
ALIASES = {"武侯祠": "成都武侯祠博物馆", "杜甫草堂": "成都杜甫草堂博物馆",
           "锦里": "锦里古街", "老虎滩海洋公园": "大连老虎滩海洋公园"}
CITIES = {
    "大连": ("星海广场", "大连森林动物园", "老虎滩海洋公园"),
    "北京": ("故宫博物院", "天坛公园", "颐和园", "景山公园"),
    "成都": ("成都大熊猫繁育研究基地", "武侯祠", "杜甫草堂", "锦里"),
}


def redact(payload):
    value = json.dumps(payload, ensure_ascii=False, indent=2)
    for key in ("AMAP_WEB_SERVICE_KEY", "AMAP_JS_API_KEY", "AMAP_JS_SECURITY_CODE"):
        secret = os.getenv(key)
        if secret:
            value = value.replace(secret, "[REDACTED]")
    return value


def unpack(response):
    if response.structuredContent is not None:
        return response.structuredContent
    return [json.loads(block.text) for block in response.content if block.type == "text"]


class PlatformMismatch(Exception):
    """The server rejected the configured Key platform."""


async def run():
    schemas = {t["name"]: t["inputSchema"] for t in json.loads(
        (RAW / "t01-tools.json").read_text())["tools"]}
    summary = json.loads((RAW.parent / "summary.json").read_text())
    known_total = summary.get("external_tool_calls", 0)
    observed_mcp = sum(len(json.loads(file.read_text()))
                       for file in RAW.glob("configured-*/calls.json"))
    observed_probes = sum(len(json.loads(file.read_text())["calls"])
                          for file in RAW.glob("auth-*.json"))
    verified_total = 28 + observed_mcp + observed_probes + sum(
        (RAW / name).exists() for name in (
            "configured-detail-probe.json", "configured-map.json", "configured-map-recheck.json"
        )
    )
    remaining = 100 - max(known_total, verified_total)
    expected_maximum = 5 if "--correct-chengdu" in sys.argv else 58
    if remaining < expected_maximum:
        print("Insufficient recorded budget for this run:", remaining)
        return
    output = RAW / datetime.now(ZoneInfo("Asia/Shanghai")).strftime("configured-%Y%m%d-%H%M%S-%f")
    output.mkdir(exist_ok=False)
    records = []
    http_statuses = []

    async def capture(response):
        if response.request.method == "POST":
            http_statuses.append(response.status_code)
    points = {}

    async with httpx.AsyncClient(event_hooks={"response": [capture]}) as http, \
            streamable_http_client(endpoint(), http_client=http) as (reader, writer, _):
        async with ClientSession(reader, writer) as session:
            await asyncio.wait_for(session.initialize(), 30)

            async def call(test, name, args, *, invalid=False):
                if len(records) >= min(remaining, expected_maximum):
                    raise RuntimeError("Local tool-call cap reached")
                if not invalid:
                    validate(args, schemas[name])
                else:
                    schemas[name]
                index = len(records) + 1
                path = output / f"{index:02d}-{test}.json"
                row = {
                    "test": test, "tool": name, "args": args,
                    "started_at": datetime.now(ZoneInfo("Asia/Shanghai")).isoformat(),
                    "http_status": None, "mcp_status": None, "business_status": None,
                    "valid_count": None, "error": None, "evidence": None,
                }
                records.append(row)
                start = time.monotonic()
                http_statuses.clear()
                try:
                    result = await asyncio.wait_for(session.call_tool(name, args), 20)
                    row["mcp_status"] = "tool_error" if result.isError else "returned"
                    path.write_text(redact(result.model_dump(mode="json")) + "\n")
                    row["evidence"] = str(path.relative_to(ROOT))
                    if result.isError:
                        row["business_status"] = "rejected"
                        messages = [block.text for block in result.content if block.type == "text"]
                        if any("USERKEY_PLAT_NOMATCH" in message for message in messages):
                            row["error"] = ["USERKEY_PLAT_NOMATCH"]
                            raise PlatformMismatch
                        row["error"] = ["MCP tool error; see evidence"]
                        return None
                    payload = unpack(result)
                    row["business_status"] = "parsed"
                    return payload
                except PlatformMismatch:
                    raise
                except Exception as exc:
                    row["error"] = safe_errors(exc)
                    return None
                finally:
                    row["http_status"] = http_statuses[-1] if http_statuses else None
                    row["elapsed_ms"] = round((time.monotonic() - start) * 1000)
                    (output / "calls.json").write_text(redact(records) + "\n")

            async def search(test, city, keyword):
                return await call(test, "maps_text_search", {
                    "city": city, "keywords": keyword, "citylimit": True,
                })

            if "--correct-chengdu" in sys.argv:
                previous = max(RAW.glob("configured-*/points.json"))
                previous_rows = json.loads((previous.parent / "calls.json").read_text())
                corrected = {}
                for name in ("武侯祠", "杜甫草堂"):
                    row = next(row for row in previous_rows if row["test"] == "T03"
                               and row["args"]["keywords"] == name)
                    raw = json.loads((ROOT / row["evidence"]).read_text())
                    pois = json.loads(raw["content"][0]["text"])["pois"]
                    poi = next(item for item in pois if item["name"] == ALIASES[name])
                    response = await call("T04", "maps_search_detail", {"id": poi["id"]})
                    if isinstance(response, list) and response and response[0].get("city") == "成都市":
                        corrected[name] = response[0]
                if "武侯祠" in corrected:
                    saved = {item["name"]: item for item in json.loads(previous.read_text())}
                    for test, mode, destination in (
                        ("T05", "walking", "锦里古街"),
                        ("T06", "transit_integrated", "成都大熊猫繁育研究基地"),
                        ("T07", "driving", "成都大熊猫繁育研究基地"),
                    ):
                        args = {"origin": corrected["武侯祠"]["location"],
                                "destination": saved[destination]["location"]}
                        if test == "T06":
                            args.update(city="成都", cityd="成都")
                        await call(test, "maps_direction_" + mode, args)
                (output / "corrected-points.json").write_text(redact(corrected) + "\n")
                print("Tool calls:", len(records), "evidence:", output.name)
                return

            for city, names in CITIES.items():
                await search("T02", city, "旅游景点")
                for name in names:
                    data = await search("T03", city, name)
                    payload = data[0] if isinstance(data, list) and data else data
                    pois = payload.get("pois", []) if isinstance(payload, dict) else []
                    target = ALIASES.get(name, name)
                    matches = [poi for poi in pois if poi.get("id") and poi.get("name") == target]
                    matches.sort(key=lambda item: not str(item.get("typecode", "")).startswith("11"))
                    for poi in matches[:2]:
                        detail = await call("T04", "maps_search_detail", {"id": poi["id"]})
                        place = detail[0] if isinstance(detail, list) and detail else detail
                        if isinstance(place, dict) and place.get("city") in (city, city + "市") and place.get("location"):
                            points[city, name] = place
                            break
                await call("T08", "maps_weather", {"city": city})
                await call("T09", "maps_geo", {"address": city})
                await search("T09", city, "商圈")
            for test, mode, pairs in [
                ("T05", "walking", [("北京", "故宫博物院", "景山公园"), ("成都", "武侯祠", "锦里")]),
                ("T06", "transit_integrated", [("大连", "星海广场", "老虎滩海洋公园"), ("北京", "故宫博物院", "颐和园"), ("成都", "武侯祠", "成都大熊猫繁育研究基地")]),
                ("T07", "driving", [("大连", "星海广场", "老虎滩海洋公园"), ("北京", "故宫博物院", "颐和园"), ("成都", "武侯祠", "成都大熊猫繁育研究基地")]),
            ]:
                for city, start, end in pairs:
                    origin = points.get((city, start), {}).get("location")
                    destination = points.get((city, end), {}).get("location")
                    if origin and destination:
                        args = {"origin": origin, "destination": destination}
                        if test == "T06":
                            args.update(city=city, cityd=city)
                        await call(test, "maps_direction_" + mode, args)
            await search("T11", "北京", "不存在的验证地点ZZQ48271")
            await search("T11", "错误城市ZZQ48271", "故宫博物院")
            await call("T11", "maps_search_detail", {"id": "INVALID_POI_ZZQ48271"})
            await call("T11", "maps_direction_walking", {"origin": "999,999", "destination": "999,998"})
            await call("T11", "maps_text_search", {}, invalid=True)
    (output / "points.json").write_text(redact(list(points.values())) + "\n")
    print("Tool calls:", len(records), "evidence:", output.name)


if __name__ == "__main__":
    try:
        asyncio.run(run())
    except PlatformMismatch:
        print("Run stopped: USERKEY_PLAT_NOMATCH")
        raise SystemExit(1) from None
    except Exception as exc:
        print("Run stopped:", ", ".join(safe_errors(exc)))
        raise SystemExit(1) from None
