import asyncio
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from test_planning import TODAY, MapFixture, ModelFixture
from test_revision import PASS, RevisionModel, adapters, intent, patch
from test_task_management import (
    BASE,
    ORIGIN,
    PLAN,
    ControlledPlanner,
    Stream,
    client_for,
    finish,
    manager_for,
    setup,
    submit,
)

from app.agent.planning import NodeEvent, plan_trip
from app.agent.revision import revise_trip
from app.domain.planning import PlanningResult, TravelRequirements
from app.domain.revision import RevisionResult
from app.services.task_manager import ChatInput, conversation_context


@pytest.mark.asyncio
async def test_chat_requires_authenticated_formal_workspace(tmp_path: Path) -> None:
    app, _, _ = setup(tmp_path, ControlledPlanner())
    async with app.router.lifespan_context(app), client_for(app) as anonymous:
        data = {"message": "第一天去哪里？", "revision": 1}
        response = await anonymous.post(BASE + "/agent/chat", headers=ORIGIN, json=data)
        assert response.status_code == 401
        async with client_for(app, "alice") as alice:
            response = await alice.post(BASE + "/agent/chat", headers=ORIGIN, json=data)
            assert response.status_code == 404
            assert response.json()["error"]["code"] == "WORKSPACE_NOT_FOUND"


@pytest.mark.asyncio
async def test_chat_rejects_invalid_or_stale_requests(tmp_path: Path) -> None:
    planner = ControlledPlanner()
    planner.resume.set()
    app, _, _ = setup(tmp_path, planner)
    async with app.router.lifespan_context(app), client_for(app, "alice") as client:
        await finish(app, await submit(client))
        for message in ("   ", "x" * 2001):
            response = await client.post(
                BASE + "/agent/chat",
                headers=ORIGIN,
                json={"message": message, "revision": 1},
            )
            assert response.status_code == 422
        response = await client.post(
            BASE + "/agent/chat",
            headers=ORIGIN,
            json={"message": "你好", "revision": 0},
        )
        assert response.status_code == 409
        forged = await client.post(
            BASE + "/agent/chat",
            headers=ORIGIN,
            json={
                "message": "你好",
                "revision": 1,
                "intent": "MODIFY",
                "itinerary": {},
            },
        )
        assert forged.status_code == 422


async def chat_request(
    client: httpx.AsyncClient,
    message: str,
    revision: int,
) -> httpx.Response:
    return await client.post(
        BASE + "/agent/chat",
        headers=ORIGIN,
        json={"message": message, "revision": revision},
    )


async def chat_task(client: httpx.AsyncClient, message: str, revision: int) -> str:
    response = await chat_request(client, message, revision)
    assert response.status_code == 202, response.text
    assert response.json()["status"] == "PENDING"
    return str(response.json()["task_id"])


async def undo_request(client: httpx.AsyncClient, revision: int) -> httpx.Response:
    return await client.post(
        BASE + "/workspace/undo", headers=ORIGIN, json={"revision": revision}
    )


class GraphBackend:
    def __init__(self) -> None:
        self.ready = asyncio.Event()
        self.release = asyncio.Event()
        self.release.set()
        self.maps = MapFixture()
        self.inputs: list[ChatInput] = []

    async def plan(
        self,
        requirements: TravelRequirements,
        *,
        task_id: str,
        user_id: str,
        deadline: float,
        progress: Callable[[NodeEvent], None],
    ) -> PlanningResult:
        transport = ModelFixture()
        transport.need = bool(requirements.notes)
        model, task, tools = adapters(transport, self.maps)
        task.user_id, task.deadline = user_id, deadline
        return await plan_trip(
            requirements,
            task_id=task_id,
            model=model,
            model_task=task,
            tools=tools,
            progress=progress,
            today=TODAY,
        )

    async def revise(
        self,
        chat: ChatInput,
        *,
        task_id: str,
        user_id: str,
        deadline: float,
        progress: Callable[[NodeEvent], None],
    ) -> RevisionResult:
        self.inputs.append(chat)
        classification = intent("QUERY", query_topics=["visits"])
        script: list[dict[str, Any] | str]
        if chat.message == "这里":
            classification = intent("CLARIFY")
        elif chat.message == "改为两人，同时多停留":
            classification = intent(fixed_fields=["travelers"])
        if chat.message.startswith("停留"):
            minutes = int(chat.message.removeprefix("停留"))
            ids = [
                item.poi.id
                for item in chat.business.itinerary.days[0].items
                if item.poi
            ]
            script = [
                intent(requirements={"budget_cny": str(minutes * 10)}),
                patch(ids, minutes=minutes),
                PASS,
            ]
        elif chat.message == "格式失败":
            script = ["broken JSON"]
        else:
            script = [classification]
        model, task, tools = adapters(RevisionModel(script), self.maps)
        task.user_id, task.deadline = user_id, deadline
        result = await revise_trip(
            chat.business.itinerary,
            chat.business.constraints,
            chat.message,
            task_id=task_id,
            model=model,
            model_task=task,
            tools=tools,
            context=chat.context,
            progress=progress,
        )
        self.ready.set()
        await self.release.wait()
        return result


@pytest.mark.asyncio
async def test_real_revision_sse_atomic_commit_and_single_undo(tmp_path: Path) -> None:
    graph = GraphBackend()
    app, _, _ = setup(tmp_path, graph.plan, reviser=graph.revise)
    async with app.router.lifespan_context(app), client_for(app, "alice") as client:
        await finish(app, await submit(client, notes="必去合成景点3，避开合成景点0"))
        original = (await client.get(BASE + "/workspace")).json()["workspace"]
        assert original["constraints"]["required_places"] == ["合成景点3"]
        assert original["constraints"]["avoided_places"] == ["合成景点0"]
        assert not original["can_undo"]
        assert (await undo_request(client, 1)).json()["error"][
            "code"
        ] == "UNDO_UNAVAILABLE"

        graph.release.clear()
        first = await chat_task(client, "停留75", 1)
        await asyncio.wait_for(graph.ready.wait(), 2)
        active = (await client.get(BASE + "/workspace")).json()
        assert active["active_task"]["task_type"] == "chat"
        assert (
            active["active_task"]["task_id"] == first
            and active["workspace"] == original
        )
        task = (await client.get(BASE + f"/tasks/{first}")).json()
        stream = Stream(app, client, BASE + f"/tasks/{first}/events", cursor=0)
        await stream.start()
        graph.release.set()
        stages: set[str] = set()
        final = await stream.event()
        while final["event"] != "task_succeeded":
            if final["event"] == "stage_changed":
                stages.add(final["stage"])
            final = await stream.event()
        assert {
            "classify_intent",
            "resolve_scope",
            "revise_itinerary",
            "validate_revision",
        } <= stages
        assert final["task_type"] == "chat" and final["sequence"] > task["sequence"]
        assert "conversation" not in final and "itinerary" not in final
        changed = (await client.get(BASE + "/workspace")).json()["workspace"]
        assert changed["revision"] == 2 and changed["can_undo"]
        assert changed["requirements"]["budget_cny"] == "750"
        assert changed["constraints"] == original["constraints"]
        assert [x["kind"] for x in changed["conversation"]] == ["MODIFY", "MODIFY"]
        assert "undo_snapshot" not in changed
        assert graph.inputs[0].business.original_requirements.budget_cny is None
        assert await stream.get() == ""
        await stream.close()
        await finish(app, first)

        for message, kind in [
            ("这里", "CLARIFY"),
            ("第一天有哪些景点？", "QUERY"),
            ("改为两人，同时多停留", "UNSUPPORTED"),
        ]:
            await finish(app, await chat_task(client, message, 2))
            read = (await client.get(BASE + "/workspace")).json()["workspace"]
            assert read["revision"] == 2 and read["can_undo"]
            assert read["itinerary"] == changed["itinerary"]
            assert read["constraints"] == changed["constraints"]
            assert read["conversation"][-1]["kind"] == kind
        assert graph.inputs[2].context[-1].user == "这里"

        await finish(app, await chat_task(client, "停留90", 2))
        modified = (await client.get(BASE + "/workspace")).json()["workspace"]
        assert (
            modified["revision"] == 3
            and modified["requirements"]["budget_cny"] == "900"
        )
        await finish(app, await chat_task(client, "格式失败", 3))
        assert (await client.get(BASE + "/workspace")).json()["workspace"] == modified
        assert (await undo_request(client, 2)).status_code == 409
        before_tools = len(graph.maps.calls)
        undone_response = await undo_request(client, 3)
        assert undone_response.status_code == 200, undone_response.text
        undone = undone_response.json()
        assert undone["revision"] == 4 and not undone["can_undo"]
        for key in ("itinerary", "requirements", "constraints", "warnings"):
            assert undone[key] == changed[key]
        assert undone["conversation"][:-1] == modified["conversation"]
        assert undone["conversation"][-1]["role"] == "system"
        assert (await undo_request(client, 4)).status_code == 409
        assert len(graph.maps.calls) == before_tools
        await finish(app, await chat_task(client, "现在有哪些安排？", 4))
        assert (
            graph.inputs[-1].business.itinerary.model_dump(mode="json")
            == undone["itinerary"]
        )
        assert all(turn.user != "停留90" for turn in graph.inputs[-1].context)
        assert len(graph.maps.calls) == before_tools


class LateReviser:
    def __init__(self) -> None:
        self.started = asyncio.Event()
        self.cleaning = asyncio.Event()
        self.release = asyncio.Event()

    async def __call__(
        self,
        chat: ChatInput,
        *,
        task_id: str,
        user_id: str,
        deadline: float,
        progress: Callable[[NodeEvent], None],
    ) -> RevisionResult:
        self.started.set()
        try:
            await self.release.wait()
        except asyncio.CancelledError:
            self.cleaning.set()
            await self.release.wait()
        return RevisionResult(kind="QUERY", reply="这是迟到的结果")


@pytest.mark.asyncio
async def test_chat_shared_admission_and_execution_slot_cleanup(tmp_path: Path) -> None:
    planner, late = ControlledPlanner(), LateReviser()
    planner.resume.set()
    app, _, _ = setup(tmp_path, planner, reviser=late)
    async with (
        app.router.lifespan_context(app),
        client_for(app, "alice") as alice,
        client_for(app, "bobby") as bobby,
        client_for(app, "carol") as carol,
    ):
        for client in (alice, bobby, carol):
            await finish(app, await submit(client))
        one = await chat_task(alice, "正在处理", 1)
        await asyncio.wait_for(late.started.wait(), 2)
        two = await chat_task(bobby, "第二个任务", 1)
        assert (await chat_request(carol, "第三个任务", 1)).status_code == 503
        assert (await bobby.get(BASE + f"/tasks/{one}")).status_code == 404
        assert (await bobby.get(BASE + f"/tasks/{one}/events")).status_code == 404
        assert (await chat_request(alice, "重复请求", 1)).status_code == 409
        assert (await undo_request(alice, 1)).json()["error"][
            "code"
        ] == "WORKSPACE_BUSY"
        assert (
            await alice.post(
                BASE + "/agent/plan",
                headers=ORIGIN,
                json=PLAN | {"confirm_replace": True},
            )
        ).status_code == 409
        cancelled = await alice.post(BASE + f"/tasks/{one}/cancel", headers=ORIGIN)
        assert cancelled.json()["status"] == "CANCELLED"
        await asyncio.wait_for(late.cleaning.wait(), 2)
        assert (await chat_request(alice, "执行槽仍被占用", 1)).status_code == 409
        late.release.set()
        await finish(app, one)
        await finish(app, two)
        assert (await alice.get(BASE + "/workspace")).json()["workspace"][
            "conversation"
        ] == []
        assert not manager_for(app).executions


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "condition", ["expires", "disable", "password", "logout", "revision", "timeout"]
)
async def test_chat_cannot_commit_late_result(tmp_path: Path, condition: str) -> None:
    planner, late = ControlledPlanner(), LateReviser()
    planner.resume.set()
    app, users, clock = setup(
        tmp_path,
        planner,
        reviser=late,
        chat_timeout_seconds=0.075 if condition == "timeout" else 120,
    )
    async with app.router.lifespan_context(app), client_for(app, "alice") as client:
        await finish(app, await submit(client))
        identity = await chat_task(client, "运行中的请求", 1)
        await asyncio.wait_for(late.started.wait(), 2)
        if condition == "expires":
            clock.now += timedelta(days=2)
        elif condition == "disable":
            users.change("alice", enabled=False)
        elif condition == "password":
            users.change("alice", password="another-synthetic-password")
        elif condition == "logout":
            assert (
                await client.post(BASE + "/auth/logout", headers=ORIGIN)
            ).status_code == 204
        elif condition == "revision":
            manager = manager_for(app)
            async with manager.state.lock:
                next(iter(manager.state.workspaces.by_session.values())).revision += 1
        else:
            await asyncio.wait_for(late.cleaning.wait(), 2)
        late.release.set()
        await finish(app, identity)
        manager = manager_for(app)
        assert not manager.executions
        if condition in {"expires", "disable", "password", "logout"}:
            assert not manager.state.workspaces.by_session
            assert (await client.get(BASE + "/workspace")).status_code == 401
        else:
            error = (await client.get(BASE + f"/tasks/{identity}")).json()["error"]
            assert error["code"] == (
                "TIMEOUT" if condition == "timeout" else "REVISION_CONFLICT"
            )
            assert (await client.get(BASE + "/workspace")).json()["workspace"][
                "conversation"
            ] == []


@pytest.mark.asyncio
async def test_cancel_revision_and_replacement_lifecycle(tmp_path: Path) -> None:
    graph = GraphBackend()
    planner = ControlledPlanner()
    planner.resume.set()
    app, _, _ = setup(tmp_path, planner, reviser=graph.revise)
    async with app.router.lifespan_context(app), client_for(app, "alice") as client:
        await finish(app, await submit(client))
        await finish(app, await chat_task(client, "停留70", 1))
        committed = (await client.get(BASE + "/workspace")).json()["workspace"]
        assert committed["revision"] == 2 and committed["can_undo"]
        graph.ready.clear()
        graph.release.clear()
        identity = await chat_task(client, "停留90", 2)
        await asyncio.wait_for(graph.ready.wait(), 2)
        pending = (await client.get(BASE + "/workspace")).json()["workspace"]
        assert (
            not pending["can_undo"] and pending["itinerary"] == committed["itinerary"]
        )
        stopped = await client.post(BASE + f"/tasks/{identity}/cancel", headers=ORIGIN)
        assert stopped.json()["status"] == "CANCELLED"
        graph.release.set()
        await finish(app, identity)
        assert (await client.get(BASE + "/workspace")).json()["workspace"] == committed

        planner.failure = True
        await finish(app, await submit(client, confirm_replace=True))
        assert (await client.get(BASE + "/workspace")).json()["workspace"] == committed
        planner.failure = False
        await finish(app, await submit(client, confirm_replace=True))
        replacement = (await client.get(BASE + "/workspace")).json()["workspace"]
        assert replacement["revision"] == 3
        assert replacement["requirements"]["budget_cny"] is None
        assert replacement["conversation"] == [] and not replacement["can_undo"]
        await finish(app, await chat_task(client, "第一天在哪里？", 3))
        assert graph.inputs[-1].context == ()
        assert (
            await client.delete(BASE + "/workspace", headers=ORIGIN)
        ).status_code == 204
        assert (await client.get(BASE + "/workspace")).json()["workspace"] is None
        assert (await chat_request(client, "你好", 3)).status_code == 404


@pytest.mark.asyncio
async def test_chat_visible_history_and_model_context_are_bounded(
    tmp_path: Path,
) -> None:
    planner, reviser = ControlledPlanner(), LateReviser()
    planner.resume.set()
    reviser.release.set()
    app, _, _ = setup(tmp_path, planner, reviser=reviser)
    async with app.router.lifespan_context(app), client_for(app, "alice") as client:
        await finish(app, await submit(client))
        for index in range(14):
            await finish(app, await chat_task(client, f"问题 {index}", 1))
        manager = manager_for(app)
        workspace = next(iter(manager.state.workspaces.by_session.values()))
        read = (await client.get(BASE + "/workspace")).json()["workspace"]
        assert len(read["conversation"]) == 24 and read["revision"] == 1
        assert read["conversation"][0]["content"] == "问题 2"
        context = conversation_context(workspace)
        assert len(context) == 6 and context[0].user == "问题 8"
