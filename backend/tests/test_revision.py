import json
from collections.abc import Sequence
from datetime import timedelta
from time import monotonic
from typing import Any

import pytest
import pytest_asyncio
from mcp.types import CallToolResult
from openai.types.chat import ChatCompletionMessageParam
from test_planning import TODAY, MapFixture, ModelFixture

from app.agent.planning import plan_trip
from app.agent.revision import revise_trip
from app.domain.planning import (
    ConstraintExtraction,
    EffectiveConstraints,
    Itinerary,
    TravelRequirements,
)
from app.llm.client import ModelClient, ModelLimits, ModelReply, ModelTask
from app.tool_resources import CumulativeLimits, ErrorCode, UsageLedger
from app.tools.executor import ToolExecutor, ToolLimits


class RevisionModel:
    def __init__(self, replies: Sequence[dict[str, Any] | str]) -> None:
        self.replies = iter(replies)
        self.inputs: list[dict[str, Any]] = []

    async def complete(
        self,
        model: str,
        messages: Sequence[ChatCompletionMessageParam],
        schema: dict[str, Any] | None,
        output_tokens: int,
    ) -> ModelReply:
        payload = messages[1]["content"]
        assert isinstance(payload, str)
        self.inputs.append(json.loads(payload))
        reply = next(self.replies)
        return ModelReply(reply if isinstance(reply, str) else json.dumps(reply))


def adapters(
    transport: ModelFixture | RevisionModel, maps: MapFixture, calls: int = 20
) -> tuple[ModelClient, ModelTask, ToolExecutor]:
    limits = CumulativeLimits(200, 200, 200)
    return (
        ModelClient(
            "mock",
            transport,
            UsageLedger(limits, ErrorCode.MODEL_BUDGET_EXCEEDED),
            native_schema=True,
        ),
        ModelTask(
            "user",
            monotonic() + 80,
            ModelLimits(12, 500000, 2000, 100, 10, retries=0, format_repairs=0),
        ),
        ToolExecutor(
            maps.open,
            ToolLimits(revision_calls=calls, qps=10000, retries=0),
            UsageLedger(limits, ErrorCode.TOOL_BUDGET_EXCEEDED),
        ),
    )


@pytest_asyncio.fixture
async def current() -> tuple[Itinerary, EffectiveConstraints]:
    requirements = TravelRequirements(city="大连", departure=TODAY, days=2)
    model, task, tools = adapters(ModelFixture(), MapFixture())
    planned = await plan_trip(
        requirements,
        task_id="initial",
        model=model,
        model_task=task,
        tools=tools,
        today=TODAY,
    )
    assert planned.itinerary
    constraints = EffectiveConstraints(
        request=requirements,
        dates=(TODAY, TODAY + timedelta(days=1)),
        extracted=ConstraintExtraction(
            required_places=(),
            avoided_places=(),
            hard_needs=(),
            extra_interests=(),
            keywords=(),
            hard_budget_cny=None,
            conflict=False,
        ),
    )
    return planned.itinerary, constraints


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("kind", "expected", "tool_permission"),
    [
        ("QUERY", "QUERY", "none"),
        ("CLARIFY", "CLARIFY", "none"),
        ("UNSUPPORTED", "UNSUPPORTED", "none"),
        ("ADJUST_DURATION", "MODIFY", "none"),
        ("REMOVE_POI", "MODIFY", "route"),
        ("REORDER_POI", "MODIFY", "route"),
        ("REPLACE_POI", "MODIFY", "search"),
        ("ADD_POI", "MODIFY", "search"),
    ],
)
async def test_operation_routes(
    current: tuple[Itinerary, EffectiveConstraints],
    kind: str,
    expected: str,
    tool_permission: str,
) -> None:
    itinerary, constraints = current
    first, second = itinerary.days
    ids = [item.poi.id for item in first.items if item.poi]
    new_id = next(
        str(i)
        for i in range(40)
        if all(
            not item.poi or item.poi.id != str(i)
            for d in itinerary.days
            for item in d.items
        )
    )
    operation_fields: dict[str, dict[str, Any]] = {
        "QUERY": {"topic": "visits", "date": str(first.date)},
        "CLARIFY": {"question": "您想修改哪一个景点？"},
        "UNSUPPORTED": {"reason": "out_of_scope"},
        "ADJUST_DURATION": {
            "date": str(first.date),
            "poi_id": ids[0],
            "delta_minutes": 15,
        },
        "REMOVE_POI": {"date": str(first.date), "poi_id": ids[-1]},
        "REORDER_POI": {"date": str(first.date), "poi_ids": ids[::-1]},
        "REPLACE_POI": {
            "date": str(first.date),
            "poi_id": ids[-1],
            "target_name": f"合成景点{new_id}",
        },
        "ADD_POI": {
            "date": str(first.date),
            "target_name": f"合成景点{new_id}",
            "minutes": 45,
        },
    }
    payload = {"kind": kind} | operation_fields[kind]
    maps = MapFixture()
    transport = RevisionModel([payload])
    model, task, tools = adapters(transport, maps)
    result = await revise_trip(
        itinerary,
        constraints,
        "处理这一项",
        task_id="revision",
        model=model,
        model_task=task,
        tools=tools,
    )
    assert result.kind == expected, result.failure_code
    assert result.model_calls == 1
    called = [name for name, _ in maps.calls]
    if tool_permission == "none":
        assert called == [] and maps.opened == 0
    elif tool_permission == "route":
        assert all(name.startswith("maps_direction") for name in called)
    else:
        assert (
            called.count("maps_text_search") == called.count("maps_search_detail") == 1
        )
    assert maps.opened == maps.closed
    if expected == "MODIFY":
        assert result.itinerary and result.scope
        assert result.scope.dates == (first.date,)
        assert result.itinerary.days[1] == second
        updated = result.itinerary.days[0]
        actual = [x.poi.id for x in updated.items if x.poi]
        if kind == "ADJUST_DURATION":
            assert actual == ids and result.routes_reused == len(first.transport)
            assert [leg.route for leg in updated.transport] == [
                leg.route for leg in first.transport
            ]
        elif kind == "REORDER_POI":
            assert actual == ids[::-1]
        elif kind == "REPLACE_POI":
            assert actual == [*ids[:-1], new_id]
        elif kind == "ADD_POI":
            assert actual == [*ids, new_id]
        else:
            assert actual == ids[:-1]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("message", "changes", "expected", "code"),
    [
        ("把目的地改成北京", {}, "UNSUPPORTED", None),
        ("延长15分钟，同时加上景点", {}, "UNSUPPORTED", None),
        ("预算改为500元", {}, "UNSUPPORTED", None),
        ("延长15分钟", {"delta_minutes": 30}, "CLARIFY", None),
        ("改一点", {"date": "2999-01-01"}, "CLARIFY", None),
        ("改一点", {"poi_id": "missing"}, "CLARIFY", None),
        ("改一点", {"delta_minutes": 120}, "FAILED", "TIME_CONFLICT"),
        ("改一点", {"keywords": ["绕过"]}, "FAILED", "MODEL_FORMAT_ERROR"),
    ],
)
async def test_protected_operations(
    current: tuple[Itinerary, EffectiveConstraints],
    message: str,
    changes: dict[str, object],
    expected: str,
    code: str | None,
) -> None:
    itinerary, constraints = current
    poi = next(item.poi for item in itinerary.days[0].items if item.poi)
    maps = MapFixture()
    model, task, tools = adapters(
        RevisionModel(
            [
                {
                    "kind": "ADJUST_DURATION",
                    "date": str(itinerary.days[0].date),
                    "poi_id": poi.id,
                    "delta_minutes": 15,
                }
                | changes
            ]
        ),
        maps,
    )
    result = await revise_trip(
        itinerary,
        constraints,
        message,
        task_id="guard",
        model=model,
        model_task=task,
        tools=tools,
    )
    assert result.kind == expected and result.failure_code == code
    assert result.itinerary is None and result.model_calls == 1 and not maps.calls


def test_duration_executor_preserves_prefix_and_route(
    current: tuple[Itinerary, EffectiveConstraints],
) -> None:
    from app.domain.revision_execution import TimelineConflict, adjust_duration

    day = current[0].days[0]
    visits = [item for item in day.items if item.poi]
    target = visits[-1]
    assert target.poi
    changed = adjust_duration(day, target.poi.id, -15)
    assert changed.transport == day.transport
    assert [item for item in changed.items if item.start < target.start] == [
        item for item in day.items if item.start < target.start
    ]
    last = next(item for item in changed.items if item.poi == target.poi)
    assert last.start == target.start
    assert last.end == target.end - timedelta(minutes=15)
    with pytest.raises(TimelineConflict):
        adjust_duration(day, target.poi.id, -360)


@pytest.mark.asyncio
@pytest.mark.parametrize("code", ["OPENING_CONFLICT", "BUDGET_EXCEEDED"])
async def test_duration_executor_rejects_hard_conflicts(
    current: tuple[Itinerary, EffectiveConstraints], code: str
) -> None:
    from decimal import Decimal

    itinerary, constraints = current
    day = itinerary.days[0]
    target = next(item for item in day.items if item.poi)
    assert target.poi
    if code == "OPENING_CONFLICT":
        hours = f"每天:{target.start:%H:%M}-{target.end:%H:%M}"
        poi = target.poi.model_copy(
            update={
                "opening_hours": hours,
                "opening_hours_source": "amap_opentime_week",
            }
        )
        updated = target.model_copy(update={"poi": poi})
        day = day.model_copy(
            update={"items": tuple(updated if i == target else i for i in day.items)}
        )
        itinerary = itinerary.model_copy(update={"days": (day, itinerary.days[1])})
    else:
        extracted = constraints.extracted.model_copy(
            update={"hard_budget_cny": Decimal("1")}
        )
        constraints = constraints.model_copy(update={"extracted": extracted})
    maps = MapFixture()
    model, task, tools = adapters(
        RevisionModel(
            [
                {
                    "kind": "ADJUST_DURATION",
                    "date": day.date.isoformat(),
                    "poi_id": target.poi.id,
                    "delta_minutes": 15,
                }
            ]
        ),
        maps,
    )
    result = await revise_trip(
        itinerary,
        constraints,
        "延长15分钟",
        task_id="hard-conflict",
        model=model,
        model_task=task,
        tools=tools,
    )
    assert result.kind == "FAILED" and result.failure_code == code
    assert result.itinerary is None and result.model_calls == 1 and not maps.calls


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("request_text", "minutes", "expected"),
    [
        ("少留半小时", -30, "MODIFY"),
        ("多留半小时", 30, "MODIFY"),
        ("增加停留一小时", 60, "MODIFY"),
        ("减少停留半小时", -30, "MODIFY"),
        ("延长一小时", -60, "CLARIFY"),
        ("少留半小时", 30, "CLARIFY"),
        ("少留一会儿", -15, "CLARIFY"),
        ("多留还是少留半小时", -30, "CLARIFY"),
        ("缩短到30分钟", -30, "CLARIFY"),
    ],
)
async def test_duration_direction_through_openai_transport(
    current: tuple[Itinerary, EffectiveConstraints],
    request_text: str,
    minutes: int,
    expected: str,
) -> None:
    import httpx
    import openai

    from app.llm.client import OpenAITransport

    itinerary, constraints = current
    day = itinerary.days[0]
    # The last visit has enough slack for both signs without shifting meal slots.
    target = [item for item in day.items if item.poi][-1]
    assert target.poi
    poi = target.poi
    requests = []

    def respond(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        assert request.url.host == "mock.invalid"
        assert (
            payload["response_format"]["json_schema"]["schema"]["title"]
            == "RevisionOperation"
        )
        requests.append(request)
        return httpx.Response(
            200,
            json={
                "id": "mock",
                "model": "synthetic",
                "created": 0,
                "object": "chat.completion",
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": "stop",
                        "message": {
                            "role": "assistant",
                            "content": json.dumps(
                                {
                                    "kind": "ADJUST_DURATION",
                                    "date": day.date.isoformat(),
                                    "poi_id": poi.id,
                                    "delta_minutes": minutes,
                                }
                            ),
                        },
                    }
                ],
            },
        )

    sdk = openai.AsyncOpenAI(
        api_key="synthetic-only",
        base_url="https://mock.invalid/v1",
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(respond)),
    )
    transport = OpenAITransport(sdk)
    maps = MapFixture()
    model, task, tools = adapters(RevisionModel([]), maps)
    model.transport = transport
    try:
        result = await revise_trip(
            itinerary,
            constraints,
            f"{poi.name}{request_text}",
            task_id="duration-semantic",
            model=model,
            model_task=task,
            tools=tools,
        )
    finally:
        await transport.aclose()
    assert result.kind == expected
    assert len(requests) == result.model_calls == 1 and not maps.calls
    if expected == "MODIFY":
        assert result.itinerary and result.itinerary.days[1] == itinerary.days[1]
        updated = next(
            item for item in result.itinerary.days[0].items if item.poi == poi
        )
        assert updated.end - updated.start == target.end - target.start + timedelta(
            minutes=minutes
        )
    else:
        assert result.itinerary is None


class AdcodeMapFixture(MapFixture):
    """Detail responses carry structured adcodes and district-free addresses."""

    def __init__(
        self,
        anchor_adcode: str,
        candidate_adcode: str | None,
        candidate_count: int = 1,
    ) -> None:
        super().__init__(count=0)
        self.anchor_adcode = anchor_adcode
        self.candidate_adcode = candidate_adcode
        self.candidate_count = candidate_count

    async def call_tool(
        self, name: str, arguments: dict[str, object]
    ) -> CallToolResult:
        self.calls.append((name, arguments))
        payload: dict[str, object]
        if name == "maps_text_search":
            # Fresh ids beyond the 40 fixture POIs never collide with
            # already-planned visits.
            payload = {
                "pois": [
                    {
                        "id": str(100 + i),
                        "name": f"合成景点{100 + i}",
                        "typecode": "110101",
                    }
                    for i in range(self.candidate_count)
                ]
            }
        elif name == "maps_search_detail":
            i = int(str(arguments["id"]))
            # Anchor requests (already-present ids) replay stored adcodes;
            # fresh candidates use the configured candidate adcode.
            adcode = (
                self.anchor_adcode
                if self._anchor_ids and str(i) in self._anchor_ids
                else self.candidate_adcode
            )
            row: dict[str, object] = {
                "id": str(i),
                "name": f"合成景点{i}",
                # No district prefix in the address at all.
                "address": f"测试路{i}号",
                "location": f"{120 + 0.02 * i},30",
                "city": "大连市",
                "type": "景点;公园",
            }
            if adcode is not None:
                row["adcode"] = adcode
            payload = row
        elif name == "maps_weather":
            payload = {
                "city": "大连市",
                "forecasts": [{"date": TODAY.isoformat(), "daytemp": "16"}],
            }
        else:
            ends = {
                "origin": arguments["origin"],
                "destination": arguments["destination"],
            }
            path = [{"duration": "601", "distance": "1300"}]
            payload = {"route": ends | {"paths": path}}
        return CallToolResult(content=[], structuredContent=payload)

    _anchor_ids: set[str] = set()


def _with_anchor_adcodes(itinerary: Itinerary, adcode: str) -> Itinerary:
    days = []
    for day in itinerary.days:
        items = []
        for item in day.items:
            if item.poi:
                poi = item.poi.model_copy(update={"adcode": adcode})
                item = item.model_copy(update={"poi": poi})
            items.append(item)
        days.append(day.model_copy(update={"items": tuple(items)}))
    return itinerary.model_copy(update={"days": tuple(days)})


def _district_free(itinerary: Itinerary, adcode: str | None) -> Itinerary:
    """Strip district prefixes everywhere, keeping the given adcode (or none)."""
    return itinerary.model_copy(
        update={
            "days": tuple(
                day.model_copy(
                    update={
                        "items": tuple(
                            item.model_copy(
                                update={
                                    "poi": (
                                        item.poi.model_copy(
                                            update={
                                                "address": "测试路572号",
                                                "adcode": adcode,
                                            }
                                        )
                                        if item.poi
                                        else None
                                    )
                                }
                            )
                            for item in day.items
                        )
                    }
                )
                for day in itinerary.days
            )
        }
    )


async def _replace_last(
    itinerary: Itinerary,
    constraints: EffectiveConstraints,
    maps: MapFixture,
    message: str,
) -> Any:
    first = itinerary.days[0]
    target = [item for item in first.items if item.poi][-1]
    assert target.poi
    transport = RevisionModel(
        [
            {
                "kind": "REPLACE_POI",
                "date": str(first.date),
                "poi_id": target.poi.id,
                "category": "景点",
            }
        ]
    )
    model, task, tools = adapters(transport, maps)
    return await revise_trip(
        itinerary,
        constraints,
        message,
        task_id="same-area",
        model=model,
        model_task=task,
        tools=tools,
    )


@pytest.mark.asyncio
async def test_same_area_admits_via_adcode_without_district_address(
    current: tuple[Itinerary, EffectiveConstraints],
) -> None:
    """District-free address plus reliable adcodes admits the same-city swap."""
    itinerary, constraints = current
    itinerary = _with_anchor_adcodes(itinerary, "210202")  # 大连 中山区
    maps = AdcodeMapFixture(anchor_adcode="210202", candidate_adcode="210202")
    result = await _replace_last(itinerary, constraints, maps, "换成同区的景点")
    assert result.kind == "MODIFY", result.failure_code
    assert result.itinerary and result.scope
    assert [name for name, _ in maps.calls].count("maps_text_search") == 1
    assert [name for name, _ in maps.calls].count("maps_search_detail") == 1


@pytest.mark.asyncio
async def test_same_area_rejects_cross_district_adcode(
    current: tuple[Itinerary, EffectiveConstraints],
) -> None:
    """A definitive cross-district adcode contradiction refuses the candidate."""
    itinerary, constraints = current
    itinerary = _with_anchor_adcodes(itinerary, "210202")  # 中山区
    maps = AdcodeMapFixture(anchor_adcode="210202", candidate_adcode="210204")  # 西岗区
    result = await _replace_last(itinerary, constraints, maps, "换成同区的景点")
    assert result.kind == "CLARIFY", result.failure_code
    assert result.itinerary is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("candidate_adcode", "label"),
    [(None, "candidate adcode missing"), ("210200", "aggregate city code")],
)
async def test_same_area_missing_or_aggregate_adcode_stays_conservative(
    current: tuple[Itinerary, EffectiveConstraints],
    candidate_adcode: str | None,
    label: str,
) -> None:
    """Missing or aggregate (x00) candidate adcodes never prove same district."""
    itinerary, constraints = current
    itinerary = _with_anchor_adcodes(itinerary, "210202")
    maps = AdcodeMapFixture(anchor_adcode="210202", candidate_adcode=candidate_adcode)
    result = await _replace_last(itinerary, constraints, maps, "换成同区的景点")
    assert result.kind == "CLARIFY", (label, result.failure_code)
    assert result.itinerary is None


@pytest.mark.asyncio
async def test_same_area_without_any_adcode_evidence_clarifies(
    current: tuple[Itinerary, EffectiveConstraints],
) -> None:
    """No adcodes anywhere keeps the historical clarify-before-search behavior."""
    itinerary, constraints = current
    # Strip district prefixes and leave every POI without an adcode: neither
    # the address rule nor structured evidence can support the same-area
    # request, so it must clarify before any search.
    maps = AdcodeMapFixture(anchor_adcode="210202", candidate_adcode="210202")
    result = await _replace_last(
        _district_free(itinerary, None), constraints, maps, "换成同区的景点"
    )
    assert result.kind == "CLARIFY"
    assert result.itinerary is None and not maps.calls


@pytest.mark.asyncio
async def test_same_area_aggregate_anchor_adcode_never_proves_district(
    current: tuple[Itinerary, EffectiveConstraints],
) -> None:
    """An aggregate city-level anchor code (x00) cannot found a same-district
    swap, even matched by an identical aggregate candidate code."""
    itinerary, constraints = current
    maps = AdcodeMapFixture(anchor_adcode="210200", candidate_adcode="210200")
    result = await _replace_last(
        _district_free(itinerary, "210200"), constraints, maps, "换成同区的景点"
    )
    assert result.kind == "CLARIFY", result.failure_code
    assert result.itinerary is None and not maps.calls
