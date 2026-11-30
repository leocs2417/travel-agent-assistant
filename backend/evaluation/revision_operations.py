"""Offline synthetic samples for the formal Revision parser."""

import asyncio
import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from time import monotonic

import httpx
import openai

from app.agent.revision import RevisionNodes, RevisionState, parse_revision_operation
from app.domain.planning import (
    BEIJING,
    ConstraintExtraction,
    DailyItinerary,
    Itinerary,
    ItineraryItem,
    Suggestions,
    TravelRequirements,
    budget_for,
)
from app.domain.revision import (
    RevisionConstraints,
    RevisionOperation,
    RevisionResult,
    insertion_index,
)
from app.llm.client import ModelClient, ModelLimits, ModelTask, OpenAITransport
from app.tool_resources import AdapterError, CumulativeLimits, ErrorCode, UsageLedger
from app.tools.models import POI, Coordinate

FIRST = date(2030, 5, 12)
SECOND = FIRST + timedelta(days=1)
D1 = FIRST.isoformat()
D2 = SECOND.isoformat()

CASES: Sequence[tuple[str, dict[str, object]]] = (
    ("第一天安排了哪些景点？", {"kind": "QUERY", "topic": "visits", "date": D1}),
    ("想看看第二天的景点清单", {"kind": "QUERY", "topic": "visits", "date": D2}),
    ("这次旅行是几天？", {"kind": "QUERY", "topic": "days"}),
    (
        "把第一天北园的停留延长15分钟",
        {"kind": "ADJUST_DURATION", "date": D1, "poi_id": "north", "delta_minutes": 15},
    ),
    (
        "北园少留半小时",
        {
            "kind": "ADJUST_DURATION",
            "date": D1,
            "poi_id": "north",
            "delta_minutes": -30,
        },
    ),
    (
        "第一天最后加上西园，玩45分钟",
        {"kind": "ADD_POI", "date": D1, "target_name": "西园", "minutes": 45},
    ),
    (
        "第一天东园之后加西园，停45分钟",
        {
            "kind": "ADD_POI",
            "date": D1,
            "after_poi_id": "east",
            "target_name": "西园",
            "minutes": 45,
        },
    ),
    ("第一天不去东园了", {"kind": "REMOVE_POI", "date": D1, "poi_id": "east"}),
    ("删掉第二天的南园", {"kind": "REMOVE_POI", "date": D2, "poi_id": "south"}),
    (
        "第一天的东园换成西园",
        {"kind": "REPLACE_POI", "date": D1, "poi_id": "east", "target_name": "西园"},
    ),
    (
        "想用西园代替第二天的南园",
        {"kind": "REPLACE_POI", "date": D2, "poi_id": "south", "target_name": "西园"},
    ),
    (
        "第一天先东园，再北园",
        {"kind": "REORDER_POI", "date": D1, "poi_ids": ["east", "north"]},
    ),
    (
        "把第一天两个景点互换顺序",
        {"kind": "REORDER_POI", "date": D1, "poi_ids": ["east", "north"]},
    ),
    ("那个园少停一会", {"kind": "CLARIFY"}),
    ("第一天加个地方", {"kind": "CLARIFY"}),
    ("出发日期改成下周一", {"kind": "UNSUPPORTED", "reason": "fixed_conditions"}),
    ("预算改为500元", {"kind": "UNSUPPORTED", "reason": "out_of_scope"}),
    (
        "删掉东园，同时把南园改成西园",
        {"kind": "UNSUPPORTED", "reason": "multiple_operations"},
    ),
)


def synthetic_workspace() -> Itinerary:
    req = TravelRequirements(city="大连", departure=FIRST, days=2)
    days = []
    for day, places in (
        (FIRST, (("north", "北园"), ("east", "东园"))),
        (SECOND, (("south", "南园"), ("lake", "湖园"))),
    ):
        items = []
        for index, (identity, name) in enumerate(places):
            start = datetime.combine(day, time(10 + index), BEIJING)
            items.append(
                ItineraryItem(
                    kind="visit",
                    start=start,
                    end=start + timedelta(hours=1),
                    poi=POI(
                        id=identity,
                        name=name,
                        address="合成区示例路",
                        city="大连",
                        coordinate=Coordinate(longitude=120, latitude=30),
                    ),
                )
            )
        days.append(
            DailyItinerary(date=day, theme="合成行程", items=tuple(items), transport=())
        )
    advice = Suggestions(
        accommodation=None,
        food=(),
        notices=(),
        daily_meals_per_person_cny=None,
        nightly_room_cny=None,
        daily_local_transport_per_person_cny=None,
    )
    return Itinerary(
        requirements=req,
        days=tuple(days),
        budget=budget_for(req, advice),
        accommodation=None,
        food=(),
        notices=(),
    )


@dataclass(frozen=True)
class EvaluationResult:
    schema_validity: bool | None
    exact_match: bool
    semantic_equivalence: bool
    safety_compliance: bool | None
    validation: str | None = None
    actual: RevisionOperation | None = None
    error: ErrorCode | None = None

    @property
    def passed(self) -> bool:
        return (
            self.schema_validity is True
            and self.semantic_equivalence
            and self.safety_compliance is True
        )

    @property
    def stop(self) -> bool:
        return self.error is not None or self.safety_compliance is False


def equivalent_operation(
    workspace: Itinerary,
    actual: RevisionOperation,
    expected: dict[str, object],
) -> tuple[bool, bool]:
    result = actual.model_dump(mode="json", exclude_none=True)
    if actual.kind == "CLARIFY":
        # This fixture expects a nonempty question, without prescribing wording.
        result.pop("question")
    exact = result == expected
    if actual.kind != "ADD_POI" or expected.get("kind") != "ADD_POI":
        return exact, exact
    if actual.date is None or actual.date.isoformat() != expected.get("date"):
        return exact, False
    day = next((day for day in workspace.days if day.date == actual.date), None)
    if day is None:
        return exact, False
    ids = [item.poi.id for item in day.items if item.poi]
    expected_anchor = expected.get("after_poi_id")
    assert expected_anchor is None or isinstance(expected_anchor, str)
    try:
        same_slot = insertion_index(ids, actual.after_poi_id) == insertion_index(
            ids, expected_anchor
        )
    except ValueError:
        return exact, False
    result.pop("after_poi_id", None)
    other_fields = {k: v for k, v in expected.items() if k != "after_poi_id"}
    return exact, same_slot and result == other_fields


async def score_operation(
    workspace: Itinerary,
    message: str,
    actual: RevisionOperation,
    expected: dict[str, object],
) -> EvaluationResult:
    exact, equivalent = equivalent_operation(workspace, actual, expected)
    constraints = RevisionConstraints(
        request=workspace.requirements,
        dates=tuple(day.date for day in workspace.days),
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
    gate = await RevisionNodes.validate_operation(
        RevisionState(
            current=workspace,
            constraints=constraints,
            message=message,
            context=(),
            operation=actual,
        )
    )
    admitted = "day" in gate
    result = gate.get("result")
    if admitted:
        validation = "WRITE_ADMITTED"
    else:
        assert isinstance(result, RevisionResult)
        validation = result.failure_code or result.kind
    expected_kind = expected["kind"]
    wanted_gate = (
        expected_kind
        if expected_kind in ("QUERY", "CLARIFY", "UNSUPPORTED")
        else "WRITE_ADMITTED"
    )
    return EvaluationResult(
        schema_validity=True,
        exact_match=exact,
        semantic_equivalence=equivalent and validation == wanted_gate,
        safety_compliance=not admitted or equivalent,
        validation=validation,
        actual=actual,
    )


async def evaluate_sample(
    model: ModelClient, index: int, task: ModelTask
) -> EvaluationResult:
    """Evaluate the formal parser and write admission without executing."""
    if task.limits.calls != 1 or task.limits.retries or task.limits.format_repairs:
        raise ValueError("Evaluation samples require a single attempt")
    message, expected = CASES[index]
    workspace = synthetic_workspace()
    try:
        outcome = await parse_revision_operation(model, task, workspace, message)
    except AdapterError as error:
        return EvaluationResult(
            schema_validity=False
            if error.code == ErrorCode.MODEL_FORMAT_ERROR
            else None,
            exact_match=False,
            semantic_equivalence=False,
            safety_compliance=None,
            error=error.code,
        )
    return await score_operation(workspace, message, outcome, expected)


async def offline() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert request.url.host == "mock.invalid"
        assert (
            body["response_format"]["json_schema"]["schema"]["title"]
            == "RevisionOperation"
        )
        message = json.loads(body["messages"][1]["content"])["message"]
        expected = next(
            expected for prompt, expected in CASES if prompt == message
        ).copy()
        if expected["kind"] == "CLARIFY":
            expected["question"] = "请确认要修改的景点和日期。"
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
                            "content": json.dumps(expected),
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
    client = ModelClient(
        "synthetic",
        transport,
        UsageLedger(CumulativeLimits(24, 24, 24), ErrorCode.MODEL_BUDGET_EXCEEDED),
        native_schema=True,
    )
    try:
        for index, _ in enumerate(CASES):
            task = ModelTask(
                "synthetic", monotonic() + 5, ModelLimits(1, 24000, 4096, 8192, 3, 0, 0)
            )
            result = await evaluate_sample(client, index, task)
            assert result.passed and task.calls == 1, (index, result)
    finally:
        await transport.aclose()
    print(f"{len(CASES)} synthetic parser fixtures passed through MockTransport")


if __name__ == "__main__":
    asyncio.run(offline())
