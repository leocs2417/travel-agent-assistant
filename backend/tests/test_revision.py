import asyncio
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


def intent(kind: str = "MODIFY", **updates: Any) -> dict[str, Any]:
    return {
        "kind": kind,
        "dates": [str(TODAY)] if kind == "MODIFY" else [],
        "fixed_fields": [],
        "keywords": [],
        "query_topics": ["budget"],
        "question": "想调整哪一天？",
        "reason": "仅调整指定日期",
        "requirements": {},
        "required_places": [],
        "avoided_places": [],
        "hard_needs": [],
        "hard_budget_cny": None,
        **updates,
    }


PASS = {"satisfied": True, "explanation": "与本次请求一致"}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("classification", "expected", "reply"),
    [
        (intent("QUERY"), "QUERY", "餐饮"),
        (intent("CLARIFY"), "CLARIFY", "想调整哪一天"),
        (intent("UNSUPPORTED"), "UNSUPPORTED", "新建行程"),
        (intent(fixed_fields=["travelers"]), "UNSUPPORTED", "新建行程"),
    ],
)
async def test_read_only_branches(
    current: tuple[Itinerary, EffectiveConstraints],
    classification: dict[str, Any],
    expected: str,
    reply: str,
) -> None:
    itinerary, constraints = current
    maps = MapFixture()
    model, task, tools = adapters(RevisionModel([classification]), maps)
    result = await revise_trip(
        itinerary,
        constraints,
        "用户请求",
        task_id="revision",
        model=model,
        model_task=task,
        tools=tools,
    )
    assert result.kind == expected and reply in result.reply
    assert result.itinerary is None and result.constraints is None
    assert result.model_calls == 1 and result.tool_calls == maps.opened == 0


def patch(ids: list[str], *, minutes: int = 60, **updates: Any) -> dict[str, Any]:
    return {
        "days": [
            {
                "date": str(TODAY),
                "theme": "样本游览",
                "start_hour": 10,
                "meal_after": 1,
                "visits": [{"poi_id": id, "minutes": minutes} for id in ids],
                **updates,
            }
        ]
    }


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("selector", "minutes", "expected_calls"),
    [("same", 90, 0), ("reversed", 60, 1), ("removed", 60, 0)],
)
async def test_local_changes(
    current: tuple[Itinerary, EffectiveConstraints],
    selector: str,
    minutes: int,
    expected_calls: int,
) -> None:
    itinerary, constraints = current
    ids = [item.poi.id for item in itinerary.days[0].items if item.poi]
    proposed = {"same": ids, "reversed": ids[::-1], "removed": ids[:1]}[selector]
    before = itinerary.model_dump_json(), constraints.model_dump_json()
    maps = MapFixture()
    model, task, tools = adapters(
        RevisionModel([intent(), patch(proposed, minutes=minutes), PASS]), maps
    )
    result = await revise_trip(
        itinerary,
        constraints,
        "修改第一天",
        task_id="revision",
        model=model,
        model_task=task,
        tools=tools,
    )
    assert result.kind == "MODIFY" and result.itinerary and result.constraints
    assert result.itinerary.days[1] == itinerary.days[1]
    visits = [item for item in result.itinerary.days[0].items if item.poi]
    assert [item.poi.id for item in visits if item.poi] == proposed
    assert all(item.end - item.start == timedelta(minutes=minutes) for item in visits)
    assert result.itinerary.budget == itinerary.budget and result.model_calls == 3
    assert result.tool_calls == expected_calls and maps.closed == maps.opened
    assert before == (itinerary.model_dump_json(), constraints.model_dump_json())


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "mode", ["add", "replace", "budget", "hard", "pace", "arrival"]
)
async def test_revision_data_and_constraints(
    current: tuple[Itinerary, EffectiveConstraints],
    mode: str,
) -> None:
    itinerary, constraints = current
    existing = [item.poi.id for item in itinerary.days[0].items if item.poi]
    all_ids = {item.poi.id for day in itinerary.days for item in day.items if item.poi}
    new = next(str(index) for index in range(40) if str(index) not in all_ids)
    expected = existing
    classification = intent()
    proposed = patch(existing)
    if mode in {"add", "replace"}:
        expected = existing + [new] if mode == "add" else [existing[0], new]
        classification = intent(keywords=[f"合成景点{new}"])
        proposed = patch(expected)
    elif mode in {"budget", "hard"}:
        classification = intent(dates=[], requirements={"budget_cny": "999"})
        if mode == "hard":
            classification["hard_budget_cny"] = "999"
        proposed = {"days": []}
    elif mode == "pace":
        proposed = patch(existing, pace="relaxed")
    elif mode == "arrival":
        proposed = patch(existing, arrivals=[{"poi_id": existing[0], "at": "10:15"}])
    maps = MapFixture()
    transport = RevisionModel(
        [classification, proposed] + ([] if mode == "hard" else [PASS])
    )
    model, task, tools = adapters(transport, maps)
    result = await revise_trip(
        itinerary,
        constraints,
        "修改当前行程",
        task_id="revision",
        model=model,
        model_task=task,
        tools=tools,
    )
    if mode == "hard":
        assert result.failure_code == "BUDGET_UNVERIFIABLE" and result.itinerary is None
        assert result.model_calls == 2 and result.tool_calls == 0
        return
    assert result.kind == "MODIFY" and result.itinerary and result.constraints
    assert result.itinerary.days[1] == itinerary.days[1]
    day = result.itinerary.days[0]
    visits = [item for item in day.items if item.poi]
    assert [item.poi.id for item in visits if item.poi] == expected
    assert day.weather == itinerary.days[0].weather
    assert not any(name == "maps_weather" for name, _ in maps.calls)
    assert maps.opened == maps.closed
    if mode in {"add", "replace"}:
        assert result.tool_calls == 5 and result.model_calls == 3
        assert result.routes_reused == int(mode == "add")
        assert visits[-1].poi and visits[-1].poi.address == f"示例区测试路{new}号"
    elif mode == "budget":
        assert result.itinerary.days == itinerary.days
        assert result.itinerary.requirements.budget_cny == 999
        assert result.itinerary.budget == itinerary.budget and result.tool_calls == 0
    elif mode == "pace":
        assert dict(result.constraints.day_paces)[TODAY] == "relaxed"
    elif mode == "arrival":
        assert visits[0].start.strftime("%H:%M") == "10:15"


class MissingDetailMap(MapFixture):
    async def call_tool(
        self, name: str, arguments: dict[str, object]
    ) -> CallToolResult:
        result = await super().call_tool(name, arguments)
        if name == "maps_search_detail" and result.structuredContent is not None:
            result.structuredContent.pop("address", None)
        return result


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("case", "failure", "repairs"),
    [
        ("unknown", "UNKNOWN_POI", 2),
        ("repair", None, 1),
        ("route", "ROUTE_UNAVAILABLE", 2),
        ("tool_limit", "TOOL_BUDGET_EXCEEDED", 0),
        ("missing_detail", "UNKNOWN_POI", 2),
        ("bad_format", "MODEL_FORMAT_ERROR", 0),
        ("illegal_fixed", "MODEL_FORMAT_ERROR", 0),
        ("out_of_scope", "DATES", 2),
    ],
)
async def test_revision_failure_and_repair(
    current: tuple[Itinerary, EffectiveConstraints],
    case: str,
    failure: str | None,
    repairs: int,
) -> None:
    itinerary, constraints = current
    existing = [item.poi.id for item in itinerary.days[0].items if item.poi]
    maps = (
        MissingDetailMap()
        if case == "missing_detail"
        else MapFixture(route=case != "route")
    )
    first = intent()
    if case in {"unknown", "repair", "missing_detail"}:
        proposed = patch(
            [existing[0], "4"] if case == "missing_detail" else ["does-not-exist"]
        )
    elif case == "out_of_scope":
        proposed = patch(list(reversed(existing)), date=str(TODAY + timedelta(days=1)))
    else:
        proposed = patch(list(reversed(existing)))
    if case in {"tool_limit", "missing_detail"}:
        first["keywords"] = ["合成景点4"]
    script: list[dict[str, Any] | str] = [first, proposed, proposed, proposed]
    if case == "repair":
        script = [first, proposed, patch(existing, minutes=90), PASS]
    elif case == "bad_format":
        script = ["invalid JSON"]
    elif case == "illegal_fixed":
        script = [intent(requirements={"city": "北京"})]
    transport = RevisionModel(script)
    model, task, tools = adapters(
        transport, maps, calls=1 if case == "tool_limit" else 20
    )
    before = itinerary.model_dump_json(), constraints.model_dump_json()
    result = await revise_trip(
        itinerary,
        constraints,
        "修改第一天",
        task_id="revision",
        model=model,
        model_task=task,
        tools=tools,
    )
    assert result.failure_code == failure
    assert result.repairs == repairs
    assert (result.itinerary is not None) is (failure is None)
    assert before == (itinerary.model_dump_json(), constraints.model_dump_json())
    assert maps.opened == maps.closed
    if case == "tool_limit":
        assert result.tool_calls == 1
    if case == "missing_detail":
        assert not any(name.startswith("maps_direction") for name, _ in maps.calls)


@pytest.mark.asyncio
@pytest.mark.parametrize("cancel", [True, False])
async def test_revision_resource_cleanup(
    current: tuple[Itinerary, EffectiveConstraints],
    cancel: bool,
) -> None:
    entered = asyncio.Event()

    class SlowMap(MapFixture):
        async def call_tool(
            self, name: str, arguments: dict[str, object]
        ) -> CallToolResult:
            entered.set()
            await asyncio.Future[None]()
            raise AssertionError("Unreachable")

    itinerary, constraints = current
    maps = SlowMap()
    model, task, tools = adapters(RevisionModel([intent(keywords=["测试"])]), maps)
    if not cancel:
        task.deadline = monotonic() + 0.2
    run = asyncio.create_task(
        revise_trip(
            itinerary,
            constraints,
            "增加景点",
            task_id="revision",
            model=model,
            model_task=task,
            tools=tools,
        )
    )
    await asyncio.wait_for(entered.wait(), timeout=2)
    if cancel:
        run.cancel()
        with pytest.raises(asyncio.CancelledError):
            await run
    else:
        result = await run
        assert result.failure_code == "TIMEOUT" and result.itinerary is None
    assert maps.opened == maps.closed == 1


@pytest.mark.asyncio
async def test_query_bounds_context_and_reads_only_current_facts(
    current: tuple[Itinerary, EffectiveConstraints],
) -> None:
    from app.domain.revision import ConversationTurn

    itinerary, constraints = current
    history = tuple(
        ConversationTurn(user=f"旧请求 {i}", assistant="旧答案") for i in range(10)
    )
    transport = RevisionModel(
        [
            intent(
                "QUERY",
                dates=[str(TODAY)],
                query_topics=["visits", "opening", "transport"],
            )
        ]
    )
    maps = MapFixture()
    model, task, tools = adapters(transport, maps)
    result = await revise_trip(
        itinerary,
        constraints,
        "第一天景点和交通？",
        task_id="revision",
        model=model,
        model_task=task,
        tools=tools,
        context=history,
    )
    assert result.kind == "QUERY" and result.model_calls == 1 and maps.opened == 0
    assert len(transport.inputs[0]["history"]) == 6
    assert transport.inputs[0]["history"][0]["user"] == "旧请求 4"
    day1, day2 = itinerary.days
    first = next(item.poi.name for item in day1.items if item.poi)
    second = next(item.poi.name for item in day2.items if item.poi)
    assert first in result.reply and second not in result.reply
    assert "开放时间未知" in result.reply and "预计" in result.reply
