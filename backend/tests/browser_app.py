"""Local Playwright ASGI entry point with offline model and MCP transports."""

import asyncio
from collections.abc import AsyncIterator, Callable, Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, cast

from fastapi import Request, Response
from mcp.types import CallToolResult
from openai.types.chat import ChatCompletionMessageParam
from pydantic_settings import SettingsConfigDict
from starlette.middleware.base import RequestResponseEndpoint
from starlette.responses import StreamingResponse
from test_planning import MapFixture, ModelFixture
from test_revision import RevisionModel, adapters

from app.agent.planning import NodeEvent, plan_trip
from app.agent.revision import revise_trip
from app.config import Settings
from app.domain.planning import BEIJING, PlanningResult, TravelRequirements
from app.domain.revision import RevisionResult
from app.llm.client import ModelClient, ModelLimits, ModelReply, ModelTask
from app.main import create_app
from app.services.task_manager import ChatInput, TaskManager
from app.tool_resources import CumulativeLimits, ErrorCode, UsageLedger
from app.tools.executor import ToolExecutor, ToolLimits
from app.users import UserStore

directory = TemporaryDirectory(prefix="travel-browser-test-")
users = UserStore(Path(directory.name) / "users.json")
users.add("browser-test", "synthetic-browser-password")
users.add("browser-chat", "synthetic-browser-password")
gates: dict[str, asyncio.Event] = {}
cut_streams: set[str] = set()
resume_cursors: dict[str, str] = {}


def clock() -> datetime:
    return datetime.now(UTC)


class BrowserMap(MapFixture):
    async def call_tool(
        self, name: str, arguments: dict[str, object]
    ) -> CallToolResult:
        result = await super().call_tool(name, arguments)
        payload = result.structuredContent
        if name == "maps_search_detail" and payload and arguments["id"] == "0":
            payload["name"] = "合成景点零号滨海历史文化与自然景观综合展示中心"
            payload["address"] = "示例区测试路东段文化步行街公共观景平台访客入口"
        return result


async def run(
    requirements: TravelRequirements,
    *,
    task_id: str,
    user_id: str,
    deadline: float,
    progress: Callable[[NodeEvent], None],
) -> PlanningResult:
    gate = asyncio.Event()
    gates[task_id] = gate

    class GatedModel(ModelFixture):
        async def complete(
            self,
            model: str,
            messages: Sequence[ChatCompletionMessageParam],
            schema: dict[str, Any] | None,
            output_tokens: int,
        ) -> ModelReply:
            if requirements.notes == "测试暂停规划" and not gate.is_set():
                await gate.wait()
            return await super().complete(model, messages, schema, output_tokens)

    model = GatedModel()
    model.bad_format = requirements.notes == "测试规划失败"
    try:
        return await plan_trip(
            requirements,
            task_id=task_id,
            model=ModelClient(
                "mock",
                model,
                UsageLedger(
                    CumulativeLimits(100, 100, 100), ErrorCode.MODEL_BUDGET_EXCEEDED
                ),
                native_schema=True,
            ),
            tools=ToolExecutor(
                BrowserMap(weather=False).open,
                ToolLimits(qps=10000, retries=0),
                UsageLedger(
                    CumulativeLimits(100, 100, 100), ErrorCode.TOOL_BUDGET_EXCEEDED
                ),
            ),
            today=clock().astimezone(BEIJING).date(),
            model_task=ModelTask(
                user_id, deadline, ModelLimits(10, 500000, 1000, 100, 30)
            ),
            progress=progress,
        )
    finally:
        gates.pop(task_id, None)


async def revise(
    chat: ChatInput,
    *,
    task_id: str,
    user_id: str,
    deadline: float,
    progress: Callable[[NodeEvent], None],
) -> RevisionResult:
    gate = asyncio.Event()
    gates[task_id] = gate
    day = chat.business.itinerary.days[0]
    first = next(item for item in day.items if item.poi)
    assert first.poi
    script: list[dict[str, Any] | str]
    if "失败" in chat.message:
        script = ["invalid output"]
    elif "改成两人" in chat.message:
        script = [{"kind": "UNSUPPORTED", "reason": "fixed_conditions"}]
    elif chat.message == "调整一下":
        script = [{"kind": "CLARIFY", "question": "你想调整哪一天的行程？"}]
    elif "分钟" in chat.message:
        minutes = 90 if "90" in chat.message else 75
        current = int((first.end - first.start).total_seconds() // 60)
        script = [
            {
                "kind": "ADJUST_DURATION",
                "date": str(day.date),
                "poi_id": first.poi.id,
                "delta_minutes": minutes - current,
            }
        ]
    else:
        script = [{"kind": "QUERY", "date": str(day.date), "topic": "visits"}]

    class GatedRevision(RevisionModel):
        async def complete(
            self,
            model: str,
            messages: Sequence[ChatCompletionMessageParam],
            schema: dict[str, Any] | None,
            output_tokens: int,
        ) -> ModelReply:
            if (
                schema is not None
                and schema["title"] == "RevisionOperation"
                and "暂停" in chat.message
            ):
                await gate.wait()
            return await super().complete(model, messages, schema, output_tokens)

    model, task, tools = adapters(GatedRevision(script), BrowserMap(weather=False))
    task.user_id, task.deadline = user_id, deadline
    try:
        return await revise_trip(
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
    finally:
        gates.pop(task_id, None)


class BrowserSettings(Settings):
    model_config = SettingsConfigDict(env_file=None)


app = create_app(
    BrowserSettings(
        users_config_path=users.path,
        environment="development",
        cookie_secure=False,
        sse_heartbeat_seconds=0.25,
    ),
    clock,
    planner=run,
    reviser=revise,
)


@app.post("/test-only/release/{task_id}", status_code=204)
async def release(task_id: str) -> None:
    gates[task_id].set()


@app.post("/test-only/reset-login-limit", status_code=204)
async def reset_login_limit() -> None:
    manager = cast(TaskManager, app.state.task_manager)
    async with manager.state.lock:
        manager.state.limiter.buckets.clear()


@app.post("/test-only/expire-session/{username}", status_code=204)
async def expire_session(username: str) -> None:
    manager = cast(TaskManager, app.state.task_manager)
    async with manager.state.lock:
        users = await manager.state.refresh()
        user = next(
            account for account in users.values() if account.username == username
        )
        session = manager.state.sessions.by_user[user.id]
        session = replace(session, expires_at=clock() - timedelta(seconds=1))
        manager.state.sessions.by_id[session.id] = session
        manager.state.sessions.by_user[session.user_id] = session


@app.post("/test-only/disconnect/{task_id}", status_code=204)
async def disconnect(task_id: str) -> None:
    cut_streams.add(f"/api/v1/tasks/{task_id}/events")


@app.get("/test-only/resume-cursor/{task_id}")
async def resume_cursor(task_id: str) -> dict[str, str | None]:
    return {"cursor": resume_cursors.get(f"/api/v1/tasks/{task_id}/events")}


@app.middleware("http")
async def cut_one_stream(
    request: Request, call_next: RequestResponseEndpoint
) -> Response:
    path = request.url.path
    if path.startswith("/api/v1/tasks/") and path.endswith("/events"):
        if cursor := request.headers.get("last-event-id"):
            resume_cursors[path] = cursor
    response = await call_next(request)
    if path not in cut_streams or response.status_code != 200:
        return response
    cut_streams.remove(path)

    # BaseHTTPMiddleware exposes its stream through body_iterator.
    stream = cast(StreamingResponse, response)

    async def first_event() -> AsyncIterator[bytes | str | memoryview]:
        async for chunk in stream.body_iterator:
            yield chunk
            break

    return StreamingResponse(
        first_event(), status_code=response.status_code, headers=response.headers
    )
