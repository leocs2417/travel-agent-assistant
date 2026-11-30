import asyncio
import json
from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import asynccontextmanager, suppress
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, cast
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import FastAPI
from openai.types.chat import ChatCompletionMessageParam
from starlette.types import Message, Scope
from test_planning import MapFixture, ModelFixture

from app.agent.planning import NodeEvent, plan_trip
from app.config import Settings
from app.domain.planning import (
    ConstraintExtraction,
    DayDraft,
    EffectiveConstraints,
    Itinerary,
    PlanningResult,
    Suggestions,
    TravelRequirements,
    VisitDraft,
    budget_for,
    schedule_day,
)
from app.llm.client import ModelClient, ModelLimits, ModelReply, ModelTask
from app.main import create_app
from app.pilot import PilotBudget
from app.services.task_manager import Planner, RealPlanner, Reviser, TaskManager
from app.state import ApplicationState
from app.tool_resources import CumulativeLimits, ErrorCode, UsageLedger
from app.tools.executor import ToolExecutor, ToolLimits
from app.tools.models import POI, Coordinate
from app.users import UserStore

ORIGIN = {"Origin": "http://localhost:3000"}
PASSWORD = "synthetic-auth-password"
BASE = "/api/v1"
TODAY = date(2026, 11, 29)
PLAN = {"city": "大连", "departure": TODAY.isoformat(), "days": 1}


class FixedClock:
    def __init__(self) -> None:
        self.now = datetime(2026, 11, 29, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


def fake_result(req: TravelRequirements) -> PlanningResult:
    advice = Suggestions(
        accommodation=None,
        food=(),
        notices=(),
        daily_meals_per_person_cny=None,
        nightly_room_cny=None,
        daily_local_transport_per_person_cny=None,
    )
    point = POI(
        id="test",
        name="合成景点",
        address="示例区",
        city=req.city,
        coordinate=Coordinate(longitude=120, latitude=30),
    )
    days = []
    for index in range(req.days):
        draft = DayDraft(
            date=req.departure + timedelta(days=index),
            theme="合成景点",
            start_hour=10,
            meal_after=1,
            visits=(VisitDraft(poi_id="test", minutes=60),),
        )
        days.append(schedule_day(draft, {"test": point}, {}, None))
    return PlanningResult(
        status="success",
        constraints=EffectiveConstraints(
            request=req,
            dates=tuple(day.date for day in days),
            extracted=ConstraintExtraction(
                required_places=(),
                avoided_places=(),
                hard_needs=(),
                extra_interests=(),
                keywords=(),
                hard_budget_cny=None,
                conflict=False,
            ),
        ),
        itinerary=Itinerary(
            requirements=req,
            days=tuple(days),
            budget=budget_for(req, advice),
            accommodation=None,
            food=(),
            notices=(),
        ),
    )


class ControlledPlanner:
    def __init__(self, *, stubborn: bool = False, failure: bool = False) -> None:
        self.started = asyncio.Event()
        self.resume = asyncio.Event()
        self.cleanup = asyncio.Event()
        self.cleaned = asyncio.Event()
        self.stubborn = stubborn
        self.failure = failure

    async def __call__(
        self,
        requirements: TravelRequirements,
        *,
        task_id: str,
        user_id: str,
        deadline: float,
        progress: Callable[[NodeEvent], None],
    ) -> PlanningResult:
        self.started.set()
        try:
            await self.resume.wait()
            if self.failure:
                raise RuntimeError("secret example raw failure")
            return fake_result(requirements)
        except asyncio.CancelledError:
            if not self.stubborn:
                raise
            self.cleanup.set()
            await self.resume.wait()
            return fake_result(requirements)
        finally:
            self.cleaned.set()


def setup(
    tmp: Path,
    planner: Planner,
    *,
    reviser: Reviser | None = None,
    **settings: Any,
) -> tuple[FastAPI, UserStore, FixedClock]:
    users = UserStore(tmp / "users.json")
    for name in ("alice", "bobby", "carol"):
        users.add(name, PASSWORD)
    clock = FixedClock()
    app = create_app(
        Settings(
            users_config_path=users.path,
            environment="development",
            cookie_secure=False,
            allowed_origins=("http://localhost:3000",),
            **settings,
        ),
        clock,
        planner=planner,
        reviser=reviser,
    )
    return app, users, clock


@asynccontextmanager
async def client_for(
    app: FastAPI, name: str | None = None
) -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://localhost:3000",
    ) as client:
        if name:
            response = await client.post(
                BASE + "/auth/login",
                headers=ORIGIN,
                json={"username": name, "password": PASSWORD},
            )
            assert response.status_code == 200
        yield client


def manager_for(app: FastAPI) -> TaskManager:
    return cast(TaskManager, app.state.task_manager)


async def submit(client: httpx.AsyncClient, **options: object) -> str:
    response = await client.post(
        BASE + "/agent/plan", headers=ORIGIN, json=PLAN | options
    )
    assert response.status_code == 202, response.text
    assert response.json()["status"] == "PENDING"
    return str(response.json()["task_id"])


async def finish(app: FastAPI, identity: str) -> None:
    entry = manager_for(app).executions.get(UUID(identity))
    if entry is not None:
        with suppress(asyncio.CancelledError):
            await asyncio.wait_for(asyncio.shield(entry[1]), 2)


class Stream:
    """Drive a real ASGI HTTP response without buffering its streaming body."""

    def __init__(
        self,
        app: FastAPI,
        client: httpx.AsyncClient,
        route: str,
        cursor: int | None = None,
    ) -> None:
        self.messages: asyncio.Queue[Message] = asyncio.Queue(maxsize=1)
        self.disconnect = asyncio.Event()
        self.initial = True
        cookie = client.cookies.get("travel_session")
        assert cookie is not None
        headers = [(b"cookie", f"travel_session={cookie}".encode())]
        if cursor is not None:
            headers.append((b"last-event-id", str(cursor).encode()))
        scope: Scope = {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1",
            "method": "GET",
            "scheme": "http",
            "path": route,
            "raw_path": route.encode(),
            "root_path": "",
            "query_string": b"",
            "headers": headers,
            "client": ("127.0.0.1", 12345),
            "server": ("localhost", 3000),
        }

        async def receive() -> Message:
            if self.initial:
                self.initial = False
                return {"type": "http.request", "body": b"", "more_body": False}
            await self.disconnect.wait()
            return {"type": "http.disconnect"}

        self.worker = asyncio.create_task(app(scope, receive, self.messages.put))

    async def start(self) -> None:
        headers = await asyncio.wait_for(self.messages.get(), 2)
        assert headers["status"] == 200
        assert b"text/event-stream" in dict(headers["headers"])[b"content-type"]

    async def get(self) -> str:
        msg = await asyncio.wait_for(self.messages.get(), 2)
        return cast(bytes, msg.get("body", b"")).decode()

    async def event(self) -> dict[str, Any]:
        wire = await self.get()
        data = next(line[6:] for line in wire.splitlines() if line.startswith("data: "))
        event: dict[str, Any] = json.loads(data)
        assert wire.startswith(f"id: {event['sequence']}\nevent: {event['event']}\n")
        return event

    async def close(self) -> None:
        self.disconnect.set()
        await asyncio.wait_for(self.worker, 2)


@pytest.mark.asyncio
async def test_routed_graph_to_sse_and_atomic_workspace(tmp_path: Path) -> None:
    amap, model_fixture = MapFixture(), ModelFixture()
    ledger = CumulativeLimits(100, 100, 100)
    llm = ModelClient(
        "mock",
        model_fixture,
        UsageLedger(ledger, ErrorCode.MODEL_BUDGET_EXCEEDED),
        native_schema=True,
    )
    executor = ToolExecutor(
        amap.open,
        ToolLimits(qps=10000, retries=0),
        UsageLedger(ledger, ErrorCode.TOOL_BUDGET_EXCEEDED),
    )
    release = asyncio.Event()

    async def runner(
        requirements: TravelRequirements,
        *,
        task_id: str,
        user_id: str,
        deadline: float,
        progress: Callable[[NodeEvent], None],
    ) -> PlanningResult:
        await release.wait()
        return await plan_trip(
            requirements,
            task_id=task_id,
            model=llm,
            tools=executor,
            today=TODAY,
            model_task=ModelTask(
                user_id, deadline, ModelLimits(10, 500000, 1000, 100, 1)
            ),
            progress=progress,
        )

    app, _, _ = setup(tmp_path, runner)
    async with app.router.lifespan_context(app), client_for(app, "alice") as client:
        identity = await submit(client)
        route = BASE + f"/tasks/{identity}"
        refreshed = (await client.get(BASE + "/workspace")).json()
        assert refreshed["workspace"] is None
        assert refreshed["active_task"]["task_id"] == identity
        stream = Stream(app, client, route + "/events")
        await stream.start()
        initial = await stream.event()
        assert initial["event"] == "task_snapshot"
        release.set()
        statuses: list[dict[str, Any]] = []
        while not statuses or statuses[-1]["event"] != "task_succeeded":
            statuses.append(await stream.event())
        assert [
            item["stage"] for item in statuses if item["event"] == "stage_changed"
        ] == [
            "normalize_requirements",
            "retrieve_pois",
            "draft_itinerary",
            "enrich_itinerary",
            "finalize_itinerary",
            "validate_itinerary",
        ]
        assert [item["sequence"] for item in statuses] == list(
            range(initial["sequence"] + 1, statuses[-1]["sequence"] + 1)
        )
        assert any(item["event"] == "task_warning" for item in statuses)
        assert (await client.get(route)).json()["status"] == "SUCCEEDED"
        formal = (await client.get(BASE + "/workspace")).json()
        assert formal["workspace"]["revision"] == 1 and formal["active_task"] is None
        assert formal["workspace"]["itinerary"]["days"][0]["date"] == TODAY.isoformat()
        assert await stream.get() == ""
        await stream.close()
        await finish(app, identity)
        assert amap.closed == amap.opened == 1
        terminal = await client.get(route + "/events")
        assert "event: task_snapshot" in terminal.text and "SUCCEEDED" in terminal.text
        stop = await client.post(route + "/cancel", headers=ORIGIN)
        assert (
            stop.status_code == 409
            and stop.json()["error"]["code"] == "REVISION_CONFLICT"
        )


@pytest.mark.asyncio
async def test_admission_errors_isolation_and_cleanup_capacity(tmp_path: Path) -> None:
    planner = ControlledPlanner(stubborn=True)
    app, _, _ = setup(tmp_path, planner)
    async with (
        app.router.lifespan_context(app),
        client_for(app) as anonymous,
        client_for(app, "alice") as alice,
        client_for(app, "bobby") as bobby,
        client_for(app, "carol") as carol,
    ):
        response = await anonymous.post(BASE + "/agent/plan", headers=ORIGIN, json=PLAN)
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "UNAUTHENTICATED"
        invalid = await alice.post(
            BASE + "/agent/plan", headers=ORIGIN, json=PLAN | {"days": 8}
        )
        assert invalid.status_code == 422
        assert set(invalid.json()["error"]) == {
            "code",
            "message",
            "request_id",
            "retryable",
        }
        first, second = await asyncio.gather(
            *(
                alice.post(BASE + "/agent/plan", headers=ORIGIN, json=PLAN)
                for _ in range(2)
            )
        )
        assert {first.status_code, second.status_code} == {202, 409}
        identity = str(
            next(r for r in (first, second) if r.status_code == 202).json()["task_id"]
        )
        route = BASE + f"/tasks/{identity}"
        await asyncio.wait_for(planner.started.wait(), 2)
        bob = await submit(bobby)
        busy = await carol.post(BASE + "/agent/plan", headers=ORIGIN, json=PLAN)
        assert busy.status_code == 503 and busy.json()["error"]["code"] == "SYSTEM_BUSY"
        for suffix in ("", "/events"):
            other = await bobby.get(route + suffix)
            missing = await bobby.get(BASE + f"/tasks/{uuid4()}" + suffix)
            assert other.status_code == missing.status_code == 404
            assert other.json()["error"]["code"] == "TASK_NOT_FOUND"
        assert (
            await alice.delete(BASE + "/workspace", headers=ORIGIN)
        ).status_code == 409
        assert (await alice.post(route + "/cancel")).status_code == 403
        assert (await alice.post(route + "/cancel", headers=ORIGIN)).json()[
            "status"
        ] == "CANCELLED"
        await asyncio.wait_for(planner.cleanup.wait(), 2)
        assert (await alice.post(route + "/cancel", headers=ORIGIN)).json()[
            "status"
        ] == "CANCELLED"
        assert (
            await carol.post(BASE + "/agent/plan", headers=ORIGIN, json=PLAN)
        ).status_code == 503
        planner.resume.set()
        await finish(app, identity)
        await finish(app, bob)
        assert (await alice.get(BASE + "/workspace")).json()["workspace"] is None
        assert (await alice.get(route)).json()["status"] == "CANCELLED"
        assert not manager_for(app).executions


@pytest.mark.asyncio
async def test_pending_cancel_and_shutdown(tmp_path: Path) -> None:
    planner = ControlledPlanner()
    app, _, _ = setup(tmp_path, planner)
    async with app.router.lifespan_context(app), client_for(app, "alice") as client:
        manager = manager_for(app)
        state = cast(ApplicationState, app.state.application)
        async with state.lock:
            session = next(iter(state.sessions.by_id.values()))
            task = manager.submit(
                session, TravelRequirements.model_validate(PLAN), False, "id"
            )
            assert task.status == "pending"
            manager.cancel(task)
        await finish(app, str(task.id))
        assert str(task.status) == "cancelled" and not planner.started.is_set()
        running = await submit(client)
        await asyncio.wait_for(planner.started.wait(), 2)
    assert not manager.accepting and not manager.executions
    assert planner.cleaned.is_set()
    assert running != str(task.id)


@pytest.mark.asyncio
async def test_overall_timeout_expiry(tmp_path: Path) -> None:
    planner = ControlledPlanner()
    app, _, clock = setup(
        tmp_path, planner, plan_timeout_seconds=0.05, task_retention_seconds=1
    )
    async with app.router.lifespan_context(app), client_for(app, "alice") as client:
        identity = await submit(client)
        await finish(app, identity)
        assert planner.cleaned.is_set()
        route = BASE + f"/tasks/{identity}"
        result = (await client.get(route)).json()
        assert result["status"] == "FAILED" and result["error"]["code"] == "TIMEOUT"
        assert not manager_for(app).executions
        clock.now += timedelta(seconds=2)
        assert (await client.get(route)).status_code == 404


@pytest.mark.asyncio
async def test_replacement_cancel_failure_and_success(tmp_path: Path) -> None:
    planner = ControlledPlanner()
    app, _, _ = setup(tmp_path, planner)
    async with app.router.lifespan_context(app), client_for(app, "alice") as client:
        planner.resume.set()
        identity = await submit(client)
        await finish(app, identity)
        manager = manager_for(app)
        current = next(iter(manager.state.workspaces.by_session.values()))
        conversation = (manager.chat_message("assistant", "old context", "QUERY", 1),)
        current.conversation = conversation
        current.undo_snapshot = current.business
        old = (await client.get(BASE + "/workspace")).json()["workspace"]
        denied = await client.post(
            BASE + "/agent/plan", headers=ORIGIN, json=PLAN | {"days": 2}
        )
        assert denied.status_code == 409
        planner.resume.clear()
        queued = await submit(client, days=2, confirm_replace=True)
        assert (await client.get(BASE + "/workspace")).json()["workspace"] == old | {
            "can_undo": False
        }
        assert (
            await client.post(
                BASE + f"/tasks/{queued}/cancel",
                headers=ORIGIN,
            )
        ).status_code == 200
        await finish(app, queued)
        assert (
            current.conversation == conversation and current.undo_snapshot is not None
        )
        planner.failure = True
        planner.resume.set()
        failed = await submit(client, days=2, confirm_replace=True)
        await finish(app, failed)
        result = (await client.get(BASE + f"/tasks/{failed}")).json()
        assert result["error"]["code"] == "INTERNAL_ERROR"
        assert "secret" not in str(result)
        assert (await client.get(BASE + "/workspace")).json()["workspace"] == old
        assert (
            current.conversation == conversation and current.undo_snapshot is not None
        )
        planner.failure = False
        newer = await submit(client, days=2, confirm_replace=True)
        await finish(app, newer)
        workspace = (await client.get(BASE + "/workspace")).json()["workspace"]
        assert workspace["id"] == old["id"] and workspace["revision"] == 2
        assert workspace["requirements"]["days"] == 2
        assert not current.conversation and current.undo_snapshot is None
        assert (
            await client.delete(BASE + "/workspace", headers=ORIGIN)
        ).status_code == 204
        assert (await client.get(BASE + "/workspace")).json()["workspace"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize("reason", ["logout", "disable", "credentials", "new_login"])
async def test_revocation_blocks_late_result(tmp_path: Path, reason: str) -> None:
    planner = ControlledPlanner(stubborn=True)
    app, users, _ = setup(tmp_path, planner)
    async with app.router.lifespan_context(app), client_for(app, "alice") as client:
        identity = await submit(client)
        await asyncio.wait_for(planner.started.wait(), 2)
        if reason == "logout":
            await client.post(BASE + "/auth/logout", headers=ORIGIN)
        elif reason == "new_login":
            await client.post(
                BASE + "/auth/login",
                headers=ORIGIN,
                json={"username": "alice", "password": PASSWORD},
            )
        elif reason == "disable":
            users.change("alice", enabled=False)
        else:
            users.change("alice", password="another-synthetic-password")
        planner.resume.set()
        await finish(app, identity)
        manager = manager_for(app)
        assert not manager.state.workspaces.by_session
        assert not manager.executions
        response = await client.get(BASE + f"/tasks/{identity}")
        assert response.status_code == (404 if reason == "new_login" else 401)


@pytest.mark.asyncio
async def test_sse_replay_gap_heartbeat_disconnect_and_cancel(tmp_path: Path) -> None:
    planner = ControlledPlanner()
    app, _, _ = setup(
        tmp_path, planner, task_event_capacity=2, sse_heartbeat_seconds=0.03
    )
    async with app.router.lifespan_context(app), client_for(app, "alice") as client:
        identity = await submit(client)
        await asyncio.wait_for(planner.started.wait(), 2)
        manager = manager_for(app)
        task = manager.executions[UUID(identity)][0]
        route = BASE + f"/tasks/{identity}/events"
        start = Stream(app, client, route)
        await start.start()
        assert (await start.event())["sequence"] == 1
        assert await start.get() == ": heartbeat\n\n"
        await start.close()
        assert task.status == "running"
        async with manager.state.lock:
            manager.publish(task, "stage_changed")
            manager.publish(task, "task_warning")
        replay = Stream(app, client, route, cursor=1)
        await replay.start()
        assert [(await replay.event())["sequence"] for _ in range(2)] == [2, 3]
        await replay.close()
        gap = Stream(app, client, route, cursor=0)
        await gap.start()
        current = await gap.event()
        assert current["event"] == "task_snapshot" and current["sequence"] == 3
        await client.post(BASE + f"/tasks/{identity}/cancel", headers=ORIGIN)
        cancelled = await gap.event()
        assert cancelled["event"] == "task_cancelled" and cancelled["sequence"] == 4
        assert await gap.get() == ""
        await gap.close()
        await finish(app, identity)
        assert not manager.executions


@pytest.mark.asyncio
async def test_active_stream_stops_on_session_revocation(tmp_path: Path) -> None:
    planner = ControlledPlanner()
    app, _, _ = setup(tmp_path, planner)
    async with app.router.lifespan_context(app), client_for(app, "alice") as client:
        identity = await submit(client)
        route = BASE + f"/tasks/{identity}/events"
        stream = Stream(app, client, route)
        await stream.start()
        assert (await stream.event())["event"] == "task_snapshot"
        await client.post(BASE + "/auth/logout", headers=ORIGIN)
        assert await stream.get() == ""
        await stream.close()
        await finish(app, identity)


@pytest.mark.asyncio
async def test_sse_failed_event_and_malformed_resume_cursor(tmp_path: Path) -> None:
    planner = ControlledPlanner(failure=True)
    app, _, _ = setup(tmp_path, planner)
    async with app.router.lifespan_context(app), client_for(app, "alice") as client:
        identity = await submit(client)
        await asyncio.wait_for(planner.started.wait(), 2)
        route = BASE + f"/tasks/{identity}/events"
        invalid = await client.get(route, headers={"Last-Event-ID": "-1"})
        assert invalid.status_code == 400
        assert invalid.json()["error"]["code"] == "INVALID_REQUEST"
        stream = Stream(app, client, route)
        await stream.start()
        assert (await stream.event())["event"] == "task_snapshot"
        planner.resume.set()
        failure = await stream.event()
        assert failure["event"] == "task_failed" and failure["status"] == "FAILED"
        assert failure["error"]["code"] == "INTERNAL_ERROR"
        assert "secret" not in str(failure)
        assert await stream.get() == ""
        await stream.close()
        await finish(app, identity)
        assert planner.cleaned.is_set()


@pytest.mark.asyncio
async def test_workspace_revision_conflict_blocks_commit(tmp_path: Path) -> None:
    planner = ControlledPlanner()
    planner.resume.set()
    app, _, _ = setup(tmp_path, planner)
    async with app.router.lifespan_context(app), client_for(app, "alice") as client:
        await finish(app, await submit(client))
        planner.resume.clear()
        identity = await submit(client, days=2, confirm_replace=True)
        manager = manager_for(app)
        async with manager.state.lock:
            workspace = next(iter(manager.state.workspaces.by_session.values()))
            workspace.revision += 1
        planner.resume.set()
        await finish(app, identity)
        result = (await client.get(BASE + f"/tasks/{identity}")).json()
        assert (
            result["status"] == "FAILED"
            and result["error"]["code"] == "REVISION_CONFLICT"
        )
        assert (await client.get(BASE + "/workspace")).json()["workspace"][
            "requirements"
        ]["days"] == 1


@pytest.mark.asyncio
async def test_real_runner_does_not_fallback_with_missing_config(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.services import task_manager
    from app.tool_settings import ToolSettings

    seeded, _, clock = setup(tmp_path, ControlledPlanner())
    del seeded
    monkeypatch.setattr(
        task_manager,
        "ToolSettings",
        lambda: ToolSettings.model_validate(
            {
                "real_llm_enabled": False,
                "real_mcp_enabled": False,
            }
        ),
    )
    app = create_app(
        Settings(
            users_config_path=tmp_path / "users.json",
            environment="development",
            cookie_secure=False,
        ),
        clock,
    )
    async with app.router.lifespan_context(app), client_for(app, "alice") as client:
        identity = await submit(client)
        await finish(app, identity)
        result = (await client.get(BASE + f"/tasks/{identity}")).json()
        assert result["status"] == "FAILED"
        assert result["error"]["code"] == "SERVICE_NOT_CONFIGURED"
        assert (await client.get(BASE + "/workspace")).json()["workspace"] is None


@pytest.mark.asyncio
async def test_city_errors_reach_api_without_starting_a_task(tmp_path: Path) -> None:
    planner = ControlledPlanner()
    app, _, _ = setup(tmp_path, planner)
    async with app.router.lifespan_context(app), client_for(app, "alice") as client:
        response = await client.post(
            BASE + "/agent/plan", headers=ORIGIN, json=PLAN | {"city": "大理"}
        )
        assert response.status_code == 422
        assert "歧义" in response.json()["error"]["message"]
        response = await client.post(
            BASE + "/agent/plan", headers=ORIGIN, json=PLAN | {"city": "北京上海"}
        )
        assert response.status_code == 422
        assert not planner.started.is_set()


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome", ["failed", "cancelled", "timeout"])
async def test_pilot_terminal_summary_and_no_workspace(
    tmp_path: Path, outcome: str
) -> None:
    pilot = PilotBudget(uuid4(), datetime.now(UTC) + timedelta(hours=1))
    pilot.directory = tmp_path
    runner = RealPlanner(pilot)
    entered = asyncio.Event()

    class FailedReviewModel(ModelFixture):
        async def complete(
            self,
            model: str,
            messages: Sequence[ChatCompletionMessageParam],
            schema: dict[str, Any] | None,
            output_tokens: int,
        ) -> ModelReply:
            if schema and schema["title"] == "SemanticReview":
                return ModelReply("private-synthetic-response-marker")
            return await super().complete(model, messages, schema, output_tokens)

    ledger = CumulativeLimits(100, 100, 100)
    maps = MapFixture()
    tools = ToolExecutor(
        maps.open,
        ToolLimits(qps=10000, retries=0),
        UsageLedger(ledger, ErrorCode.TOOL_BUDGET_EXCEEDED),
    )
    model = ModelClient(
        "mock",
        FailedReviewModel(),
        UsageLedger(ledger, ErrorCode.MODEL_BUDGET_EXCEEDED),
        native_schema=True,
    )

    async def planning(
        _runner: RealPlanner,
        requirements: TravelRequirements,
        *,
        task_id: str,
        user_id: str,
        deadline: float,
        progress: Callable[[NodeEvent], None],
    ) -> PlanningResult:
        entered.set()
        if outcome != "failed":
            await asyncio.Future[None]()
        return await plan_trip(
            requirements,
            task_id=task_id,
            model=model,
            tools=tools,
            today=TODAY,
            model_task=ModelTask(
                user_id, deadline, ModelLimits(8, 500000, 1000, 100, 1, 0, 0)
            ),
            progress=progress,
        )

    app, users, _ = setup(
        tmp_path, runner, plan_timeout_seconds=0.2 if outcome == "timeout" else 10
    )
    pilot.user_id = next(
        user.id for user in users.read().users if user.username == "alice"
    )
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(RealPlanner, "__call__", planning)
        async with app.router.lifespan_context(app), client_for(app, "alice") as client:
            identity = await submit(client, days=2)
            await entered.wait()
            if outcome == "cancelled":
                assert (
                    await client.post(
                        BASE + f"/tasks/{identity}/cancel", headers=ORIGIN
                    )
                ).status_code == 200
            await finish(app, identity)
            assert (await client.get(BASE + "/workspace")).json()["workspace"] is None
    raw = (tmp_path / f"task-{identity}.json").read_text()
    report = json.loads(raw)
    assert "private-synthetic-response-marker" not in raw
    assert report["status"] == ("cancelled" if outcome == "cancelled" else "failed")
    assert (
        report["failure"]
        == {"failed": "MODEL_FORMAT_ERROR", "timeout": "TIMEOUT", "cancelled": None}[
            outcome
        ]
    )
    assert pilot.active is None and pilot.stopped
    if outcome == "failed":
        assert report["counts"]["llm_application_attempts"] == 3
        assert report["counts"]["mcp_application_attempts"] > 0
        assert maps.opened == maps.closed == 1
        assert any(
            event["kind"] == "model_format"
            and event["graph_node"] == "validate_itinerary"
            and event["schema_name"] == "SemanticReview"
            and event["prompt_id"] == "validate"
            for event in report["events"]
        )
