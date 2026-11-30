import asyncio
import json
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from datetime import UTC, date, timedelta
from decimal import Decimal
from time import monotonic
from typing import Any

import pytest
from mcp.types import CallToolResult, ListToolsResult, Tool
from openai.types.chat import ChatCompletionMessageParam
from pydantic import ValidationError

from app.agent.planning import NodeEvent, plan_trip
from app.domain.planning import (
    BEIJING,
    PlanningResult,
    SemanticReview,
    TravelRequirements,
    issue,
)
from app.llm.client import ModelClient, ModelLimits, ModelReply, ModelTask
from app.tool_resources import CumulativeLimits, ErrorCode, UsageLedger
from app.tools.executor import ToolExecutor, ToolLimits
from app.tools.mcp_client import SCHEMAS, Session

TODAY = date(2026, 11, 29)


class MapFixture:
    def __init__(
        self,
        *,
        count: int = 40,
        weather: bool = True,
        route: bool = True,
        wrong_city: bool = False,
    ) -> None:
        self.count = count
        self.weather = weather
        self.route = route
        self.wrong_city = wrong_city
        self.opened = self.closed = 0
        self.calls: list[tuple[str, dict[str, object]]] = []

    @asynccontextmanager
    async def open(self) -> AsyncIterator[Session]:
        self.opened += 1
        try:
            yield self
        finally:
            self.closed += 1

    async def initialize(self) -> object:
        return object()

    async def list_tools(self, cursor: str | None) -> ListToolsResult:
        assert cursor is None
        return ListToolsResult(
            tools=[
                Tool(
                    name=name,
                    inputSchema={
                        "type": "object",
                        "properties": {k: {"type": t} for k, t in fields.items()},
                        "required": sorted(required),
                    },
                )
                for name, (fields, required) in SCHEMAS.items()
            ]
        )

    async def call_tool(
        self, name: str, arguments: dict[str, object]
    ) -> CallToolResult:
        self.calls.append((name, arguments))
        payload: dict[str, object]
        if name == "maps_text_search":
            payload = {
                "pois": [
                    {"id": str(i), "name": f"合成景点{i}", "address": "未补齐地址"}
                    for i in range(self.count)
                ]
            }
        elif name == "maps_search_detail":
            i = int(str(arguments["id"]))
            payload = {
                "id": str(i),
                "name": f"合成景点{i}",
                "address": f"示例区测试路{i}号",
                "location": f"{120 + 0.02 * i},30",
                "city": "其他市" if self.wrong_city else "大连市",
            }
        elif name == "maps_weather":
            payload = {
                "city": "大连市",
                "forecasts": [
                    {"date": TODAY.isoformat(), "daytemp": "16"},
                ]
                if self.weather
                else [],
            }
        else:
            ends = {
                "origin": arguments["origin"],
                "destination": arguments["destination"],
            }
            path = [{"duration": "601", "distance": "1300"}] if self.route else []
            if name == "maps_direction_walking":
                payload = {"route": ends | {"paths": path}}
            elif name == "maps_direction_transit_integrated":
                payload = ends | {"transits": path, "distance": "1300"}
            else:
                payload = ends | {"paths": path}
        return CallToolResult(content=[], structuredContent=payload)


class ModelFixture:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.bad_drafts = 0
        self.long_drafts = 0
        self.bad_format = False
        self.need = False
        self.semantic_hard_fail = False
        self.semantic_explanation = "合成评估"
        self.semantic_preferences_matched = True
        self.delayed = False
        self.entered = asyncio.Event()
        self.conflict = False
        self.hard_budget = False

    async def complete(
        self,
        model: str,
        messages: Sequence[ChatCompletionMessageParam],
        schema: dict[str, Any] | None,
        output_tokens: int,
    ) -> ModelReply:
        assert schema is not None
        title = schema["title"]
        text = messages[1]["content"]
        assert isinstance(text, str)
        data = json.loads(text)
        self.calls.append((title, data))
        if self.delayed:
            self.entered.set()
            await asyncio.Future[None]()
        response: dict[str, object]
        if title == "ConstraintExtraction":
            response = {
                "required_places": ["合成景点3"] if self.need else [],
                "avoided_places": (["合成景点3"] if self.conflict else ["合成景点0"])
                if self.need
                else [],
                "hard_needs": ["步行友好"] if self.semantic_hard_fail else [],
                "extra_interests": [],
                "keywords": [],
                "conflict": False,
                "hard_budget_cny": "200" if self.hard_budget else None,
            }
        elif title == "ItineraryDraft":
            if self.bad_format:
                return ModelReply("invalid result")
            ids = [
                point["id"]
                for point in data["verified_pois"]
                if point["id"] not in data["excluded_ids"]
            ]
            days = []
            for index, day in enumerate(data["dates"]):
                selected = ids[index * 2 : index * 2 + 2]
                if self.bad_drafts and index == 0:
                    selected[0] = "fabricated"
                    self.bad_drafts -= 1
                long_day = self.long_drafts and index == 0
                if long_day:
                    self.long_drafts -= 1
                days.append(
                    {
                        "date": day,
                        "theme": "样本游览",
                        "start_hour": 10,
                        "meal_after": 1,
                        "visits": [
                            {"poi_id": i, "minutes": 360 if long_day else 60}
                            for i in selected
                        ],
                    }
                )
            response = {"days": days}
        elif title == "Suggestions":
            response = {
                "accommodation": {
                    "area": "示例区",
                    "reason": "靠近测试景点",
                    "nearby_poi_id": data["verified_sites"][0]["id"],
                },
                "food": [{"dish": "合成菜品", "reason": "测试类别"}],
                "notices": [],
                "daily_meals_per_person_cny": "50",
                "nightly_room_cny": "200",
                "daily_local_transport_per_person_cny": "20",
            }
        else:
            assert title == "SemanticReview"
            response = {
                "hard_needs_satisfied": not self.semantic_hard_fail,
                "preferences_matched": self.semantic_preferences_matched,
                "pace_matched": True,
                "accommodation_reasonable": True,
                "arrangement_reasonable": True,
                "advice_in_scope": True,
                "affected_dates": [],
                "explanation": self.semantic_explanation,
            }
        return ModelReply(json.dumps(response))


def request(days: int = 3, **values: Any) -> TravelRequirements:
    return TravelRequirements(city="大连", departure=TODAY, days=days, **values)


async def run(
    req: TravelRequirements,
    model: ModelFixture,
    amap: MapFixture,
    *,
    max_model: int = 16,
    max_tools: int = 80,
    lifespan: float = 10,
    events: list[NodeEvent] | None = None,
) -> PlanningResult:
    limits = CumulativeLimits(100, 100, 100)
    llm = ModelClient(
        "mock",
        model,
        UsageLedger(limits, ErrorCode.MODEL_BUDGET_EXCEEDED),
        native_schema=True,
    )
    executor = ToolExecutor(
        amap.open,
        ToolLimits(plan_calls=max_tools, qps=10000, retries=0),
        UsageLedger(limits, ErrorCode.TOOL_BUDGET_EXCEEDED),
    )
    task = ModelTask(
        "fixture-user",
        monotonic() + lifespan,
        ModelLimits(max_model, 2_000_000, 1024, 100, 1, retries=0, format_repairs=0),
    )
    return await plan_trip(
        req,
        task_id="offline",
        model=llm,
        model_task=task,
        tools=executor,
        today=TODAY,
        progress=events.append if events is not None else None,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("days", "pace", "transport", "tool_count"),
    [
        (1, "relaxed", "transit", 6),
        (3, "moderate", "driving", 17),
        (7, "packed", "any", 40),
    ],
)
async def test_complete_graph(
    days: int, pace: str, transport: str, tool_count: int
) -> None:
    model, amap = ModelFixture(), MapFixture()
    events: list[NodeEvent] = []
    trip = await run(
        request(days, pace=pace, transport=transport, travelers=3),
        model,
        amap,
        events=events,
    )
    assert trip.status == "success" and trip.itinerary is not None
    assert trip.itinerary.requirements.travelers == 3
    assert tuple(day.date for day in trip.itinerary.days) == tuple(
        TODAY + timedelta(days=i) for i in range(days)
    )
    for day in trip.itinerary.days:
        assert [item.kind for item in day.items] == ["visit", "meal", "visit"]
        assert day.items[0].start.tzinfo == BEIJING
        assert day.items[0].poi is not None and "测试路" in day.items[0].poi.address
        leg = day.transport[0]
        assert leg.route.mode == ("driving" if transport == "driving" else "transit")
        assert (leg.end - leg.start).total_seconds() == 601
        assert day.items[-1].start == leg.end
    budget = trip.itinerary.budget
    assert budget.rooms == (2 if days > 1 else 0)
    assert budget.lodging_total_cny == Decimal((days - 1) * 400)
    assert budget.known_subtotal_cny == Decimal((days - 1) * 400 + 210 * days)
    assert budget.total_cny is None and budget.unknown_categories == ("tickets",)
    assert [e.node for e in events if e.status == "started"] == [
        "normalize_requirements",
        "retrieve_pois",
        "draft_itinerary",
        "enrich_itinerary",
        "finalize_itinerary",
        "validate_itinerary",
    ]
    assert all(e.timestamp.tzinfo == UTC for e in events)
    assert trip.model_calls == len(model.calls) == 3
    assert trip.tool_calls == len(amap.calls) == tool_count
    assert amap.opened == amap.closed == 1


@pytest.mark.asyncio
async def test_required_avoid_and_fixed_conditions() -> None:
    model = ModelFixture()
    model.need = True
    trip = await run(
        request(1, notes="必去合成景点3，避开合成景点0"), model, MapFixture()
    )
    assert trip.itinerary is not None
    assert trip.itinerary.requirements == request(
        1, notes="必去合成景点3，避开合成景点0"
    )
    selected = {item.poi.id for item in trip.itinerary.days[0].items if item.poi}
    assert "3" in selected and "0" not in selected
    model.conflict = True
    failed = await run(request(1, notes="同一景点必去且禁止"), model, MapFixture())
    assert failed.failure_code == "HARD_CONSTRAINT_CONFLICT" and failed.tool_calls == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("wrong_city", [True, False])
async def test_insufficient_or_wrong_city(wrong_city: bool) -> None:
    amap = MapFixture(count=8 if wrong_city else 2, wrong_city=wrong_city)
    trip = await run(request(), ModelFixture(), amap)
    assert trip.failure_code == "INSUFFICIENT_VERIFIED_POIS"
    assert trip.itinerary is None and trip.model_calls == 0
    assert amap.closed == 1


@pytest.mark.asyncio
async def test_route_failure_and_optional_weather() -> None:
    unavailable = MapFixture(route=False)
    failed = await run(request(1), ModelFixture(), unavailable)
    assert failed.failure_code == "ROUTE_UNAVAILABLE" and failed.repairs == 2
    assert unavailable.opened == unavailable.closed == 1
    trip = await run(request(1), ModelFixture(), MapFixture(weather=False))
    assert trip.itinerary is not None and trip.itinerary.days[0].weather is None
    assert any(issue.code == "WEATHER_UNKNOWN" for issue in trip.issues)


@pytest.mark.asyncio
async def test_invalid_ids_cannot_reach_routes_and_are_repaired() -> None:
    model = ModelFixture()
    model.bad_drafts = 1
    amap = MapFixture()
    trip = await run(request(), model, amap)
    assert trip.status == "success" and trip.repairs == 1
    drafts = [data for kind, data in model.calls if kind == "ItineraryDraft"]
    assert drafts[1]["dates"] == [TODAY.isoformat()]
    assert drafts[1]["excluded_ids"]
    assert not any("fabricated" in str(args) for _, args in amap.calls)
    model.bad_drafts = 3
    failed = await run(request(1), model, MapFixture())
    assert failed.failure_code == "UNKNOWN_POI" and failed.repairs == 2


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("shape", "accepted"),
    [
        ("echo", True),
        ("changed", False),
        ("duplicate", False),
        ("missing", False),
        ("foreign", False),
    ],
)
async def test_repair_date_scope_is_verified_before_merge(
    shape: str, accepted: bool
) -> None:
    class RepairModel(ModelFixture):
        original: list[dict[str, Any]]

        async def complete(
            self,
            model: str,
            messages: Sequence[ChatCompletionMessageParam],
            schema: dict[str, Any] | None,
            output_tokens: int,
        ) -> ModelReply:
            reply = await super().complete(model, messages, schema, output_tokens)
            if not schema or schema["title"] != "ItineraryDraft":
                return reply
            days = json.loads(reply.text or "{}")["days"]
            data = self.calls[-1][1]
            if data["previous_draft"] is None:
                self.original = days
                return reply
            assert [day["date"] for day in data["previous_draft"]["days"]] == data[
                "dates"
            ]
            preserved = self.original[1]
            replacement = days[0]
            submitted = {
                "echo": [preserved, replacement],
                "changed": [preserved | {"theme": "越界修改"}, replacement],
                "duplicate": [replacement, replacement],
                "missing": [preserved],
                "foreign": [replacement | {"date": "2099-01-01"}],
            }[shape]
            return ModelReply(json.dumps({"days": submitted}))

    model = RepairModel()
    model.bad_drafts = 1
    result = await run(request(2), model, MapFixture())
    if accepted:
        assert result.status == "success" and result.itinerary
        assert [day.date for day in result.itinerary.days] == [
            TODAY,
            TODAY + timedelta(days=1),
        ]
        second = result.itinerary.days[1]
        assert [item.poi.id for item in second.items if item.poi] == [
            visit["poi_id"] for visit in model.original[1]["visits"]
        ]
    else:
        assert result.failure_code == "INVALID_REPAIR_DATES"
        assert result.itinerary is None
    assert result.repairs == 1
    assert sum(kind == "ItineraryDraft" for kind, _ in model.calls) == 2


@pytest.mark.asyncio
async def test_time_conflict_repair_reuses_routes() -> None:
    model = ModelFixture()
    model.long_drafts = 1
    amap = MapFixture()
    trip = await run(request(), model, amap)
    assert trip.status == "success" and trip.repairs == 1
    assert sum(name.startswith("maps_direction_") for name, _ in amap.calls) == 3
    assert sum(name == "maps_weather" for name, _ in amap.calls) == 1


@pytest.mark.asyncio
async def test_unsupported_hard_budget_and_semantic_constraint_block_delivery() -> None:
    model = ModelFixture()
    model.hard_budget = True
    failed = await run(request(1, notes="费用绝不能超过200元"), model, MapFixture())
    assert failed.failure_code == "BUDGET_UNVERIFIABLE"
    assert not any(kind == "SemanticReview" for kind, _ in model.calls)
    model.hard_budget = False
    model.semantic_hard_fail = True
    failed = await run(
        request(1, notes="只可安排符合无障碍要求的路线"), model, MapFixture()
    )
    assert failed.failure_code == "SEMANTIC" and failed.repairs == 2


@pytest.mark.asyncio
async def test_format_and_budget_failures() -> None:
    model = ModelFixture()
    model.bad_format = True
    invalid = await run(request(1), model, MapFixture())
    assert invalid.failure_code == "MODEL_FORMAT_ERROR"
    budget = await run(request(1), ModelFixture(), MapFixture(), max_model=1)
    assert budget.failure_code == "MODEL_BUDGET_EXCEEDED"
    tools = await run(request(2), ModelFixture(), MapFixture(), max_tools=2)
    assert tools.failure_code == "TOOL_BUDGET_EXCEEDED"


@pytest.mark.asyncio
async def test_deadline_cancellation_close_mcp_session() -> None:
    model, amap = ModelFixture(), MapFixture()
    model.delayed = True
    trip = await run(request(1), model, amap, lifespan=0.15)
    assert trip.failure_code in {"TIMEOUT", "MODEL_TIMEOUT"}
    assert amap.opened == amap.closed == 1
    model.entered.clear()
    pending = asyncio.create_task(run(request(1), model, amap))
    await asyncio.wait_for(model.entered.wait(), 2)
    pending.cancel()
    with pytest.raises(asyncio.CancelledError):
        await pending
    assert amap.opened == amap.closed == 2


@pytest.mark.asyncio
async def test_date_and_input_validation_precedes_tools() -> None:
    for days in (0, 8):
        with pytest.raises(ValidationError):
            request(days)
    with pytest.raises(ValidationError):
        TravelRequirements(city="大连,北京", departure=TODAY, days=1)
    trip = await run(
        TravelRequirements(city="大连", departure=TODAY - timedelta(days=1), days=1),
        ModelFixture(),
        MapFixture(),
    )
    assert trip.failure_code == "DEPARTURE_IN_PAST" and trip.tool_calls == 0


@pytest.mark.asyncio
async def test_scarce_pool_repair_reenters_retrieval_within_budget() -> None:
    class ReplenishingMap(MapFixture):
        async def call_tool(
            self, name: str, arguments: dict[str, object]
        ) -> CallToolResult:
            if name == "maps_text_search" and arguments["keywords"] == "公园":
                self.count = 4
            self.route = not (
                arguments.get("origin") == "120.0,30.0"
                and arguments.get("destination") == "120.02,30.0"
            )
            return await super().call_tool(name, arguments)

    class AlternateDraft(ModelFixture):
        async def complete(
            self,
            model: str,
            messages: Sequence[ChatCompletionMessageParam],
            schema: dict[str, Any] | None,
            output_tokens: int,
        ) -> ModelReply:
            result = await super().complete(model, messages, schema, output_tokens)
            title, data = self.calls[-1]
            if title != "ItineraryDraft" or not data["issues"]:
                return result
            draft = json.loads(result.text or "")
            for visit, point in zip(
                draft["days"][0]["visits"], data["verified_pois"][-2:]
            ):
                visit["poi_id"] = point["id"]
            return ModelReply(json.dumps(draft))

    events: list[NodeEvent] = []
    amap = ReplenishingMap(count=2)
    trip = await run(request(1), AlternateDraft(), amap, events=events)
    assert trip.status == "success" and trip.repairs == 1
    assert trip.itinerary is not None
    assert [item.poi.id for item in trip.itinerary.days[0].items if item.poi] == [
        "2",
        "3",
    ]
    assert sum(e.node == "retrieve_pois" and e.status == "started" for e in events) == 2
    keywords = [
        args["keywords"] for name, args in amap.calls if name == "maps_text_search"
    ]
    assert keywords == ["景点", "公园"]
    assert amap.opened == amap.closed == 1


@pytest.mark.asyncio
async def test_transport_fallback_uses_queried_duration() -> None:
    class TransitUnavailable(MapFixture):
        async def call_tool(
            self, name: str, arguments: dict[str, object]
        ) -> CallToolResult:
            self.route = name != "maps_direction_transit_integrated"
            return await super().call_tool(name, arguments)

    amap = TransitUnavailable()
    trip = await run(request(1, transport="transit"), ModelFixture(), amap)
    assert trip.itinerary is not None
    assert trip.itinerary.requirements.transport == "transit"
    route = trip.itinerary.days[0].transport[0].route
    assert route.mode == "walking" and route.duration_seconds == 601
    assert [name for name, _ in amap.calls if name.startswith("maps_direction_")] == [
        "maps_direction_transit_integrated",
        "maps_direction_walking",
    ]


@pytest.mark.asyncio
async def test_initial_empty_search_uses_bounded_supplement() -> None:
    class SupplementalMap(MapFixture):
        async def call_tool(
            self, name: str, arguments: dict[str, object]
        ) -> CallToolResult:
            if name == "maps_text_search" and arguments["keywords"] == "公园":
                self.count = 3
            return await super().call_tool(name, arguments)

    amap = SupplementalMap(count=0)
    trip = await run(request(1), ModelFixture(), amap)
    assert trip.status == "success"
    assert [
        args["keywords"] for name, args in amap.calls if name == "maps_text_search"
    ] == [
        "景点",
        "公园",
    ]


class OpeningMap(MapFixture):
    async def call_tool(
        self, name: str, arguments: dict[str, object]
    ) -> CallToolResult:
        response = await super().call_tool(name, arguments)
        if name == "maps_search_detail" and arguments["id"] == "0":
            assert response.structuredContent is not None
            response.structuredContent["opentime_week"] = "每天:08:00-09:00"
        return response


class OpeningRepairModel(ModelFixture):
    async def complete(
        self,
        model: str,
        messages: Sequence[ChatCompletionMessageParam],
        schema: dict[str, Any] | None,
        output_tokens: int,
    ) -> ModelReply:
        reply = await super().complete(model, messages, schema, output_tokens)
        if (
            schema
            and schema["title"] == "ItineraryDraft"
            and (sum(title == "ItineraryDraft" for title, _ in self.calls) > 1)
        ):
            assert reply.text is not None
            draft = json.loads(reply.text)
            draft["days"][0]["start_hour"] = 8
            return ModelReply(json.dumps(draft))
        return reply


@pytest.mark.asyncio
@pytest.mark.parametrize("fix", [True, False])
async def test_planning_opening_conflict_goes_through_bounded_repair(fix: bool) -> None:
    result = await run(
        request(days=1), OpeningRepairModel() if fix else ModelFixture(), OpeningMap()
    )
    if fix:
        assert result.itinerary is not None
        assert result.repairs == 1
        first = next(item for item in result.itinerary.days[0].items if item.poi)
        assert first.start.hour == 8 and first.end.hour == 9
        assert any(issue.code == "OPENING_UNVERIFIED" for issue in result.issues)
    else:
        assert result.itinerary is None
        assert result.repairs == 2
        assert result.failure_code == "OPENING_CONFLICT"


def test_semantic_review_native_schema_retains_core_constraints() -> None:
    fields = SemanticReview.model_json_schema()["properties"]
    assert fields["explanation"]["minLength"] == 1
    assert fields["explanation"]["maxLength"] == 512
    assert fields["affected_dates"]["maxItems"] == 7
    verdict = {name: True for name, spec in fields.items() if spec["type"] == "boolean"}
    assert len(verdict) == 6
    valid = {**verdict, "explanation": "合" * 512, "affected_dates": []}
    assert (
        SemanticReview.model_validate_json(json.dumps(valid), strict=True).explanation
        == "合" * 512
    )
    for invalid in (
        {"hard_needs_satisfied": "true"},
        {"affected_dates": ["2026-11-30"] * 8},
        {"affected_dates": ["invalid"]},
        {"explanation": "  "},
    ):
        with pytest.raises(ValidationError):
            SemanticReview.model_validate_json(json.dumps(valid | invalid), strict=True)
    with pytest.raises(ValidationError):
        issue("TIME_CONFLICT", "合" * 161)


@pytest.mark.asyncio
@pytest.mark.parametrize("size", [120, 160, 161, 512, 513])
async def test_planning_semantic_explanation_length(size: int) -> None:
    model = ModelFixture()
    model.semantic_preferences_matched = False
    model.semantic_explanation = "合" * size
    result = await run(request(days=2), model, MapFixture())
    if size > 512:
        assert result.failure_code == "MODEL_FORMAT_ERROR"
        assert result.itinerary is None
    else:
        assert result.status == "success"
        assert [i.suggestion for i in result.issues if i.code == "SEMANTIC"] == [
            "合" * size
        ]
    assert result.format_repairs == 0


@pytest.mark.asyncio
async def test_planning_omits_english_only_optional_advice() -> None:
    class MixedLanguageModel(ModelFixture):
        async def complete(
            self,
            model: str,
            messages: Sequence[ChatCompletionMessageParam],
            schema: dict[str, Any] | None,
            output_tokens: int,
        ) -> ModelReply:
            reply = await super().complete(model, messages, schema, output_tokens)
            if not schema or schema["title"] != "Suggestions":
                return reply
            data = json.loads(reply.text or "{}")
            data["food"] = [
                {"dish": "合成小吃", "reason": "适合作为午餐（Lunch）"},
                {"dish": "Sample dumplings", "reason": "当地小吃"},
                {"dish": "另一道菜", "reason": "A local specialty"},
            ]
            data["notices"] = ["出发前核对营业时间。", "Check opening hours."]
            return ModelReply(json.dumps(data))

    model = MixedLanguageModel()
    result = await run(request(1), model, MapFixture(), max_model=3)
    assert result.status == "success" and result.itinerary
    assert [(item.dish, item.reason) for item in result.itinerary.food] == [
        ("合成小吃", "适合作为午餐（Lunch）")
    ]
    assert result.itinerary.notices == ("出发前核对营业时间。",)
    assert result.itinerary.budget.meals_total_cny == Decimal("50")
    assert len(model.calls) == 3


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("failure", "suggestion_calls"),
    [("arrangement_reasonable", 1), ("advice_in_scope", 2)],
)
async def test_planning_reuses_advice_for_schedule_only_repairs(
    failure: str, suggestion_calls: int
) -> None:
    class RepairReview(ModelFixture):
        async def complete(
            self,
            model: str,
            messages: Sequence[ChatCompletionMessageParam],
            schema: dict[str, Any] | None,
            output_tokens: int,
        ) -> ModelReply:
            response = await super().complete(model, messages, schema, output_tokens)
            if schema and schema["title"] == "ItineraryDraft":
                args = self.calls[-1][1]
                draft = json.loads(response.text or "{}")
                ids = [
                    poi["id"]
                    for poi in args["verified_pois"]
                    if poi["id"] not in args["excluded_ids"]
                ]
                for index, day in enumerate(draft["days"]):
                    day["visits"] = [
                        {"poi_id": identity, "minutes": 45}
                        for identity in ids[index * 4 : index * 4 + 4]
                    ]
                return ModelReply(json.dumps(draft))
            if schema and schema["title"] == "SemanticReview":
                count = sum(kind == "SemanticReview" for kind, _ in self.calls)
                if count <= (2 if failure == "arrangement_reasonable" else 1):
                    return ModelReply(
                        json.dumps(json.loads(response.text or "{}") | {failure: False})
                    )
            return response

    model = RepairReview()
    result = await run(
        request(days=3, interests=("购物",), pace="packed"),
        model,
        MapFixture(),
        max_model=8,
    )
    assert result.status == "success" and result.itinerary is not None, (
        result.failure_code
    )
    assert sum(kind == "Suggestions" for kind, _ in model.calls) == suggestion_calls
    assert len(model.calls) == (7 if failure == "arrangement_reasonable" else 6)
