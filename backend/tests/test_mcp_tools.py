import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from time import monotonic

import httpx
import pytest
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.types import CallToolResult, ListToolsResult, TextContent, Tool

from app.tool_resources import AdapterError, CumulativeLimits, ErrorCode, UsageLedger
from app.tools.executor import ToolExecutor, ToolLimits
from app.tools.mcp_client import SCHEMAS, SEARCH, Session, TaskMcpClient
from app.tools.models import POI, Coordinate

SEARCH_RESULT: dict[str, object] = {
    "pois": [{"id": "test-poi", "name": "Synthetic place", "typecode": "test"}]
}
ORIGIN = POI(
    id="a",
    name="Origin",
    address="Test A",
    city="测试市",
    coordinate=Coordinate(longitude=100, latitude=30),
)
DESTINATION = POI(
    id="b",
    name="Destination",
    address="Test B",
    city="测试市",
    coordinate=Coordinate(longitude=101, latitude=31),
)


def schema_tools() -> list[Tool]:
    return [
        Tool(
            name=name,
            inputSchema={
                "type": "object",
                "properties": {k: {"type": v} for k, v in props.items()},
                "required": sorted(required),
            },
        )
        for name, (props, required) in SCHEMAS.items()
    ]


def result(data: dict[str, object], *, text: bool = False) -> CallToolResult:
    if text:
        return CallToolResult(content=[TextContent(type="text", text=json.dumps(data))])
    return CallToolResult(content=[], structuredContent=data)


class MockMcp:
    def __init__(self, *outcomes: CallToolResult | Exception) -> None:
        self.outcomes = list(outcomes)
        self.opens = 0
        self.closes = 0
        self.sent: list[tuple[str, dict[str, object]]] = []
        self.tools = schema_tools()

    @asynccontextmanager
    async def open(self) -> AsyncIterator[Session]:
        self.opens += 1
        try:
            yield self
        finally:
            self.closes += 1

    async def initialize(self) -> object:
        return object()

    async def list_tools(self, cursor: str | None) -> ListToolsResult:
        if cursor is None:
            return ListToolsResult(tools=self.tools[:3], nextCursor="second")
        assert cursor == "second"
        return ListToolsResult(tools=self.tools[3:])

    async def call_tool(
        self, name: str, arguments: dict[str, object]
    ) -> CallToolResult:
        self.sent.append((name, arguments))
        item = self.outcomes.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def executor(
    mock: MockMcp,
    limits: ToolLimits | None = None,
    cumulative: CumulativeLimits | None = None,
) -> ToolExecutor:
    return ToolExecutor(
        mock.open,
        limits or ToolLimits(qps=10000),
        UsageLedger(
            cumulative or CumulativeLimits(30, 50, 100), ErrorCode.TOOL_BUDGET_EXCEEDED
        ),
    )


@pytest.mark.asyncio
async def test_lazy_session_pagination_cache_and_isolation() -> None:
    mock = MockMcp(
        result(SEARCH_RESULT), result(SEARCH_RESULT, text=True), result(SEARCH_RESULT)
    )
    gateway = executor(mock)
    async with gateway.task("user-a", "plan", monotonic() + 2) as tools:
        assert mock.opens == 0
        first = await tools.search_pois(" place ", "测试市")
        assert first[0].city is None and first[0].coordinate is None
        first[0].name = "mutated"
        cached = await tools.search_pois("place", "测试")
        assert cached[0].name == "Synthetic place"
        assert tools.stats.cache_hits == 1
        await tools.search_pois("other", "测试")
        assert tools.stats.business_calls == 2
        assert tools.protocol_stats.initializations == 1
        assert tools.protocol_stats.tool_list_requests == 2
    assert mock.closes == 1
    async with gateway.task("user-b", "plan", monotonic() + 2) as other:
        await other.search_pois("place", "测试")
        assert other.stats.business_calls == 1
        assert other.stats.cache_hits == 0
    assert mock.opens == mock.closes == 2


@pytest.mark.asyncio
async def test_allowlist_and_invalid_schema_never_dispatch() -> None:
    mock = MockMcp()
    client = TaskMcpClient(mock.open)

    async def reserve() -> None:
        raise AssertionError("Must not reserve")

    with pytest.raises(AdapterError, match="INVALID_PARAMS"):
        await client.call("maps_geo", {}, lambda: 1, reserve)
    with pytest.raises(AdapterError, match="INVALID_PARAMS"):
        await client.call(SEARCH, {"keywords": "poi", "page": 1}, lambda: 1, reserve)
    assert mock.opens == 0
    mock.tools[0].inputSchema["required"] = ["page"]
    async with executor(mock).task("a", "plan", monotonic() + 2) as tools:
        with pytest.raises(AdapterError, match="MCP_PROTOCOL_ERROR"):
            await tools.search_pois("test", "测试")
        assert tools.stats.business_calls == 0
        assert tools.protocol_stats.initializations == 1
    assert mock.closes == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("envelope", "expected", "calls"),
    [
        (result({"status": "0", "infocode": "10009"}), "AUTH_ERROR", 1),
        (
            CallToolResult(
                isError=True,
                content=[
                    TextContent(type="text", text="API error: DAILY_QUERY_OVER_LIMIT"),
                ],
            ),
            "QUOTA_EXCEEDED",
            1,
        ),
        (
            result({"status": "0", "info": "CQPS_HAS_EXCEEDED_THE_LIMIT"}),
            "RATE_LIMITED",
            2,
        ),
        (result({"pois": []}), "EMPTY_RESULT", 1),
        (result({"pois": "broken"}), "INVALID_RESPONSE", 1),
        (
            CallToolResult(content=[TextContent(type="text", text="{oops")]),
            "INVALID_RESPONSE",
            1,
        ),
    ],
)
async def test_business_failure_and_retry_policy(
    envelope: CallToolResult,
    expected: str,
    calls: int,
) -> None:
    mock = MockMcp(envelope, envelope)
    async with executor(mock).task("a", "plan", monotonic() + 1) as tools:
        with pytest.raises(AdapterError, match=expected):
            await tools.search_pois("test", "测试")
        assert tools.stats.business_calls == calls
        assert tools.protocol_stats.initializations == 1


@pytest.mark.asyncio
async def test_timeout_reconnects_and_charges_retries() -> None:
    mock = MockMcp(httpx.ReadTimeout("hidden details"), result(SEARCH_RESULT))
    async with executor(mock).task("a", "plan", monotonic() + 1) as tools:
        await tools.search_pois("test", "测试")
        assert tools.stats.business_calls == 2
        assert tools.protocol_stats.initializations == 2
    assert mock.opens == mock.closes == 2


@pytest.mark.asyncio
async def test_concurrent_subbudget_and_cumulative_competition() -> None:
    mock = MockMcp(result(SEARCH_RESULT), result(SEARCH_RESULT))
    gateway = executor(
        mock,
        ToolLimits(plan_calls=4, revision_calls=1, search_calls=1, qps=10000),
        CumulativeLimits(1, 2, 3),
    )
    async with gateway.task("a", "plan", monotonic() + 1) as tools:
        results = await asyncio.gather(
            tools.search_pois("first", "测试"),
            tools.search_pois("second", "测试"),
            return_exceptions=True,
        )
        assert sum(isinstance(item, AdapterError) for item in results) == 1
        assert tools.stats.business_calls == 1
    async with gateway.task("a", "revision", monotonic() + 1) as again:
        with pytest.raises(AdapterError, match="TOOL_BUDGET_EXCEEDED"):
            await again.search_pois("first", "测试")
        assert again.stats.business_calls == 0
    async with gateway.task("b", "revision", monotonic() + 1) as revision:
        await revision.search_pois("first", "测试")
        with pytest.raises(AdapterError, match="TOOL_BUDGET_EXCEEDED"):
            await revision.get_poi_detail("id", "测试")
        assert revision.stats.business_calls == 1


@pytest.mark.asyncio
async def test_detail_validates_city_identity_and_coordinates() -> None:
    detail: dict[str, object] = {
        "id": "x",
        "name": "Site",
        "address": "Test Address",
        "city": "测试市",
        "location": "120,35",
    }
    mock = MockMcp(
        result(detail, text=True),
        result(detail | {"city": "另一市"}),
        result(detail | {"id": "y", "location": "181,2"}),
        result(detail | {"id": "other"}),
    )
    async with executor(mock).task("a", "plan", monotonic() + 1) as tools:
        valid = await tools.get_poi_detail("x", "测试")
        assert valid.coordinate.longitude == 120
        assert valid.ticket_price is None and valid.opening_hours is None
        for identity, city in [("x", "测试二"), ("y", "测试"), ("z", "测试")]:
            with pytest.raises(AdapterError, match="INVALID_RESPONSE"):
                await tools.get_poi_detail(identity, city)


@pytest.mark.asyncio
async def test_detail_keeps_structured_adcode_evidence() -> None:
    """A well-formed adcode is preserved; missing or malformed stays unknown."""
    detail: dict[str, object] = {
        "id": "x",
        "name": "Site",
        "address": "Test Address",
        "city": "大连市",
        "location": "120,35",
        "adcode": "210202",
    }
    mock = MockMcp(
        result(detail, text=True),
        # Missing adcode stays unknown rather than guessed.
        result(detail | {"id": "y", "adcode": None}, text=True),
        # Malformed values are never stored.
        result(detail | {"id": "z", "adcode": "12ab"}, text=True),
        result(detail | {"id": "w", "adcode": "2102"}, text=True),
    )
    async with executor(mock).task("a", "plan", monotonic() + 1) as tools:
        first = await tools.get_poi_detail("x", "大连")
        assert first.adcode == "210202"
        for identity in ("y", "z", "w"):
            poi = await tools.get_poi_detail(identity, "大连")
            assert poi.adcode is None


@pytest.mark.asyncio
async def test_county_city_adcode_overrides_prefecture_city_text() -> None:
    """County-level targets trust a matching adcode over the textual city."""
    detail: dict[str, object] = {
        "id": "c",
        "name": "Dunhuang Site",
        "address": "Test Address",
        # County POIs often report their prefecture in city.
        "city": "酒泉市",
        "location": "94,40",
        "adcode": "620982",
    }
    mock = MockMcp(
        result(detail, text=True),
        # A contradictory adcode rejects even a matching city text. A fresh
        # id avoids the task cache replaying the first normalized result.
        result(detail | {"id": "d", "adcode": "620900"}, text=True),
    )
    async with executor(mock).task("a", "plan", monotonic() + 1) as tools:
        valid = await tools.get_poi_detail("c", "敦煌")
        assert valid.city == "敦煌市" and valid.adcode == "620982"
        with pytest.raises(AdapterError, match="INVALID_RESPONSE"):
            await tools.get_poi_detail("d", "敦煌")


@pytest.mark.asyncio
async def test_prefecture_target_rejects_contradictory_adcode() -> None:
    """A matching city name never admits an adcode from another city."""
    dalian: dict[str, object] = {
        "id": "e",
        "name": "Dalian Site",
        "address": "Test Address",
        "city": "大连市",
        "location": "121,39",
        "adcode": "210202",
    }
    mock = MockMcp(
        result(dalian, text=True),
        # Matching city text but a Haikou adcode: contradiction must reject.
        result(dalian | {"id": "f", "adcode": "460100"}, text=True),
    )
    async with executor(mock).task("a", "plan", monotonic() + 1) as tools:
        valid = await tools.get_poi_detail("e", "大连")
        assert valid.city == "大连市" and valid.adcode == "210202"
        with pytest.raises(AdapterError, match="INVALID_RESPONSE"):
            await tools.get_poi_detail("f", "大连")


@pytest.mark.asyncio
async def test_routes_and_weather_normalize_observed_envelopes() -> None:
    points: dict[str, object] = {"origin": "100,30", "destination": "101,31"}
    mock = MockMcp(
        result({"route": points | {"paths": [{"duration": 42, "distance": "25"}]}}),
        result(points | {"paths": [{"duration": "300"}]}),
        result(points | {"distance": "700", "transits": [{"duration": "100"}]}),
        result(
            {
                "city": "测试市",
                "forecasts": [
                    {"date": "2026-11-30", "nighttemp": "-2", "dayweather": "晴"},
                    {"date": "2026-12-02", "daytemp": "11"},
                ],
            }
        ),
        result({"route": points | {"paths": [{"duration": "5 minutes"}]}}),
    )
    async with executor(mock).task("a", "plan", monotonic() + 1) as tools:
        walk = await tools.get_route(ORIGIN, DESTINATION, "walking")
        drive = await tools.get_route(ORIGIN, DESTINATION, "driving")
        transit = await tools.get_route(ORIGIN, DESTINATION, "transit")
        assert (walk.duration_seconds, walk.distance_meters) == (42, 25)
        assert (drive.duration_seconds, drive.distance_meters) == (300, None)
        assert (transit.duration_seconds, transit.distance_meters) == (100, 700)
        assert mock.sent[2][1]["city"] == mock.sent[2][1]["cityd"]
        forecast = await tools.get_weather("测试")
        assert [day.date.isoformat() for day in forecast.forecast] == [
            "2026-11-30",
            "2026-12-02",
        ]
        assert forecast.forecast[0].night_temperature_c == -2
        assert forecast.forecast[1].night_temperature_c is None
        alternative_id = ORIGIN.model_copy(update={"id": "other"})
        with pytest.raises(AdapterError, match="INVALID_RESPONSE"):
            await tools.get_route(alternative_id, DESTINATION, "walking")


@pytest.mark.asyncio
async def test_global_concurrency_and_cancellation_release_capacity() -> None:
    started = asyncio.Event()
    stop = asyncio.Event()
    reached = 0
    maximum = 0

    class Delayed(MockMcp):
        async def call_tool(
            self, name: str, arguments: dict[str, object]
        ) -> CallToolResult:
            nonlocal reached, maximum
            reached += 1
            maximum = max(maximum, reached)
            if reached == 2:
                started.set()
            try:
                await stop.wait()
                return result(SEARCH_RESULT)
            finally:
                reached -= 1

    mock = Delayed()
    gateway = executor(mock, ToolLimits(concurrency=2, timeout=1, qps=10000))

    async def call(user: str) -> None:
        async with gateway.task(user, "plan", monotonic() + 2) as tools:
            await tools.search_pois("test", "测试")

    tasks = [asyncio.create_task(call(user)) for user in ("a", "b", "c")]
    async with asyncio.timeout(2):
        await started.wait()
    tasks[0].cancel()
    with pytest.raises(asyncio.CancelledError):
        await tasks[0]
    stop.set()
    await asyncio.gather(*tasks[1:])
    assert maximum == 2
    assert mock.opens == mock.closes == 3


@pytest.mark.asyncio
async def test_rate_limit_and_deadline_before_dispatch() -> None:
    mock = MockMcp(result(SEARCH_RESULT), result(SEARCH_RESULT))
    gateway = executor(mock, ToolLimits(qps=20, concurrency=2))
    async with gateway.task("a", "plan", monotonic() + 1) as tools:
        await tools.search_pois("first", "测试")
        started = monotonic()
        async with gateway.task("b", "plan", started + 0.01) as other:
            with pytest.raises(AdapterError, match="TIMEOUT"):
                await other.search_pois("second", "测试")
            assert other.stats.business_calls == 0
        await tools.search_pois("third", "测试")
        assert monotonic() - started >= 0.03


@pytest.mark.asyncio
async def test_real_sdk_protocol_against_in_memory_http_transport() -> None:
    operations = []

    async def respond(request: httpx.Request) -> httpx.Response:
        message = json.loads(request.content)
        method = message["method"]
        operations.append(method)
        if method == "notifications/initialized":
            return httpx.Response(202)
        value: dict[str, object]
        if method == "initialize":
            value = {
                "protocolVersion": message["params"]["protocolVersion"],
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "mock", "version": "1"},
            }
        elif method == "tools/list":
            value = {"tools": [t.model_dump(exclude_none=True) for t in schema_tools()]}
        else:
            value = result(SEARCH_RESULT, text=True).model_dump(exclude_none=True)
        return httpx.Response(
            200, json={"id": message["id"], "jsonrpc": "2.0", "result": value}
        )

    http = httpx.AsyncClient(transport=httpx.MockTransport(respond))

    @asynccontextmanager
    async def session() -> AsyncIterator[Session]:
        async with (
            http,
            streamable_http_client(
                "https://mock.invalid/mcp", http_client=http
            ) as streams,
        ):
            async with ClientSession(streams[0], streams[1]) as connection:
                yield connection

    gateway = ToolExecutor(
        session,
        ToolLimits(qps=10000),
        UsageLedger(CumulativeLimits(3, 3, 3), ErrorCode.TOOL_BUDGET_EXCEEDED),
    )
    async with gateway.task("a", "plan", monotonic() + 2) as tools:
        assert (await tools.search_pois("first", "测试"))[0].id == "test-poi"
        await tools.search_pois("second", "测试")
    assert http.is_closed
    assert operations == [
        "initialize",
        "notifications/initialized",
        "tools/list",
        "tools/call",
        "tools/call",
    ]


@pytest.mark.asyncio
async def test_quota_failure_blocks_affected_tools_for_task() -> None:
    mock = MockMcp(
        result({"status": "0", "info": "DAILY_QUERY_OVER_LIMIT"}),
        result({"city": "测试市", "forecasts": [{"date": "2026-11-30"}]}),
    )
    async with executor(mock).task("a", "plan", monotonic() + 1) as tools:
        with pytest.raises(AdapterError, match="QUOTA_EXCEEDED"):
            await tools.search_pois("test", "测试")
        with pytest.raises(AdapterError, match="QUOTA_EXCEEDED"):
            await tools.get_poi_detail("id", "测试")
        await tools.get_weather("测试")
        assert tools.stats.business_calls == 2


@pytest.mark.asyncio
async def test_sdk_authenticated_http_error_redacts_url_and_does_not_retry(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    from typing import Any

    from pydantic import SecretStr

    from app.tool_settings import ToolSettings

    secret = "wire-test-key+/="
    original_client = httpx.AsyncClient
    operations: list[str] = []

    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url.params["key"] == secret
        assert request.url.host == "mcp.amap.com"
        if request.method == "GET":
            return httpx.Response(405)
        if request.method == "DELETE":
            operations.append("delete")
            return httpx.Response(204)
        message = json.loads(request.content)
        method = message["method"]
        operations.append(method)
        if method == "initialize":
            value = {
                "protocolVersion": message["params"]["protocolVersion"],
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "mock", "version": "1"},
            }
            return httpx.Response(
                200,
                headers={"Mcp-Session-Id": "synthetic-session"},
                json={"id": message["id"], "jsonrpc": "2.0", "result": value},
            )
        if method == "notifications/initialized":
            return httpx.Response(202)
        if method == "tools/list":
            return httpx.Response(
                200,
                json={
                    "id": message["id"],
                    "jsonrpc": "2.0",
                    "result": {
                        "tools": [
                            tool.model_dump(exclude_none=True)
                            for tool in schema_tools()
                        ]
                    },
                },
            )
        return httpx.Response(401, json={"message": secret})

    def client(**kwargs: Any) -> httpx.AsyncClient:
        return original_client(transport=httpx.MockTransport(respond), **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", client)
    gateway = ToolExecutor.real(
        ToolSettings(
            real_mcp_enabled=True,
            amap_web_service_key=SecretStr(secret),
            mcp_qps=10,
            mcp_user_daily_calls=2,
            mcp_system_daily_calls=2,
            mcp_system_monthly_calls=2,
        )
    )
    with caplog.at_level("DEBUG"):
        async with gateway.task("a", "plan", monotonic() + 2) as tools:
            with pytest.raises(AdapterError, match="^AUTH_ERROR$"):
                await tools.search_pois("test", "测试")
            assert tools.stats.business_calls == 1
    assert operations.count("tools/call") == 1
    assert "delete" in operations
    assert secret not in caplog.text
