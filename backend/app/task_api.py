"""Planning submission, workspace snapshots and bounded SSE replay."""

import asyncio
from collections.abc import AsyncIterator
from typing import cast
from uuid import UUID

from fastapi import APIRouter, Request, Response
from fastapi.responses import StreamingResponse

from app.auth import active_session, state_for
from app.domain.planning import BEIJING, TravelRequirements
from app.services.task_manager import TERMINAL, TaskManager, TaskRejected, snapshot
from app.state import Session, Workspace
from app.task_models import (
    ChatRequest,
    PlanRequest,
    PublicConstraints,
    TaskAccepted,
    TaskEvent,
    TaskSnapshot,
    UndoRequest,
    WorkspaceResponse,
    WorkspaceSnapshot,
)
from app.users import UserConfigError

router = APIRouter()


def api_context(request: Request) -> TaskManager:
    return cast(TaskManager, request.app.state.task_manager)


@router.post("/agent/plan", status_code=202)
async def submit_plan(body: PlanRequest, request: Request) -> TaskAccepted:
    state, manager = state_for(request), api_context(request)
    requirements = TravelRequirements.model_validate(
        body.model_dump(exclude={"confirm_replace"})
    )
    async with state.lock:
        await state.refresh()
        session = active_session(request, state)
        if requirements.departure < state.clock().astimezone(BEIJING).date():
            raise TaskRejected(422, "VALIDATION_ERROR", "出发日期不能早于北京时间今天")
        task = manager.submit(
            session,
            requirements,
            body.confirm_replace,
            cast(str, request.state.request_id),
        )
        return TaskAccepted(task_id=task.id)


@router.post("/agent/chat", status_code=202)
async def submit_chat(body: ChatRequest, request: Request) -> TaskAccepted:
    state, manager = state_for(request), api_context(request)
    async with state.lock:
        await state.refresh()
        session = active_session(request, state)
        task = manager.submit_chat(
            session, body.message, body.revision, cast(str, request.state.request_id)
        )
        return TaskAccepted(task_id=task.id)


def workspace_snapshot(
    workspace: Workspace, *, busy: bool = False
) -> WorkspaceSnapshot:
    business = workspace.business
    assert business is not None
    c = business.constraints.extracted
    return WorkspaceSnapshot(
        id=workspace.id,
        revision=workspace.revision,
        requirements=business.constraints.request,
        itinerary=business.itinerary,
        constraints=PublicConstraints(
            required_places=c.required_places,
            avoided_places=c.avoided_places,
            hard_needs=c.hard_needs,
            extra_interests=c.extra_interests,
            hard_budget_cny=c.hard_budget_cny,
            day_paces={str(day): pace for day, pace in business.constraints.day_paces},
        ),
        warnings=business.warnings,
        conversation=tuple(entry.message for entry in workspace.conversation),
        can_undo=workspace.undo_snapshot is not None and not busy,
    )


@router.post("/workspace/undo")
async def undo_workspace(body: UndoRequest, request: Request) -> WorkspaceSnapshot:
    state, manager = state_for(request), api_context(request)
    async with state.lock:
        await state.refresh()
        session = active_session(request, state)
        return workspace_snapshot(manager.undo(session, body.revision))


@router.get("/tasks/{task_id}")
async def task_status(task_id: UUID, request: Request) -> TaskSnapshot:
    state, manager = state_for(request), api_context(request)
    async with state.lock:
        await state.refresh()
        session = active_session(request, state)
        return snapshot(manager.find(session, task_id))


@router.post("/tasks/{task_id}/cancel")
async def cancel_task(task_id: UUID, request: Request) -> TaskSnapshot:
    state, manager = state_for(request), api_context(request)
    async with state.lock:
        await state.refresh()
        session = active_session(request, state)
        task = manager.find(session, task_id)
        manager.cancel(task)
        return snapshot(task)


@router.get("/workspace")
async def workspace(request: Request) -> WorkspaceResponse:
    state, manager = state_for(request), api_context(request)
    async with state.lock:
        await state.refresh()
        session = active_session(request, state)
        current = state.workspaces.get(session)
        active = state.tasks.active(session)
        formal = None
        if current is not None:
            state.touch_workspace(current, session)
            if current.business is not None:
                formal = workspace_snapshot(current, busy=manager.is_busy(session))
        return WorkspaceResponse(
            map_sdk_allowed=state.settings.pilot_permit_path is None,
            status="ready" if formal is not None else "empty",
            id=current.id if current is not None else None,
            revision=current.revision if current is not None else None,
            active_task_id=active.id if active is not None else None,
            workspace=formal,
            active_task=snapshot(active) if active is not None else None,
        )


@router.delete("/workspace", status_code=204)
async def delete_workspace(request: Request) -> Response:
    state, manager = state_for(request), api_context(request)
    async with state.lock:
        await state.refresh()
        session = active_session(request, state)
        if state.tasks.active(session) is not None or manager.is_busy(session):
            raise TaskRejected(409, "WORKSPACE_BUSY", "当前工作区有运行中的任务", True)
        state.clear_workspace(session)
    return Response(status_code=204)


def encode(event: TaskEvent) -> str:
    return (
        f"id: {event.sequence}\nevent: {event.event}\n"
        f"data: {event.model_dump_json()}\n\n"
    )


async def event_stream(
    manager: TaskManager,
    session: Session,
    identity: UUID,
    cursor: int | None,
) -> AsyncIterator[str]:
    state = manager.state
    initial = True
    heartbeat = False
    while True:
        async with state.lock:
            try:
                await state.refresh()
            except UserConfigError:
                return
            if state.sessions.by_id.get(session.id) != session:
                return
            task = state.tasks.get(identity, session)
            if task is None:
                return
            terminal = task.status in TERMINAL
            events: list[TaskEvent] = []
            # Capture the cursor boundary and notification object under one lock.
            if cursor is None or cursor > task.sequence or (initial and terminal):
                events = [manager.event(task)]
            elif task.events and cursor < task.events[0].sequence - 1:
                events = [manager.event(task)]
            else:
                events = [item for item in task.events if item.sequence > cursor]
            initial = False
            if events:
                cursor = events[-1].sequence
            changed = task.changed
            time_left = (session.expires_at - state.clock()).total_seconds()
            timeout = min(state.settings.sse_heartbeat_seconds, max(0, time_left))
        for item in events:
            if (
                state.sessions.by_id.get(session.id) != session
                or session.expires_at <= state.clock()
            ):
                return
            yield encode(item)
        if terminal:
            return
        if heartbeat and not events:
            yield ": heartbeat\n\n"
        heartbeat = False
        try:
            async with asyncio.timeout(timeout):
                await changed.wait()
        except TimeoutError:
            heartbeat = True


@router.get("/tasks/{task_id}/events", response_class=StreamingResponse)
async def events(task_id: UUID, request: Request) -> StreamingResponse:
    state, manager = state_for(request), api_context(request)
    event_ids = request.headers.getlist("last-event-id")
    cursor = None
    if event_ids:
        value = event_ids[0]
        if (
            len(event_ids) != 1
            or not value.isascii()
            or not value.isdecimal()
            or len(value) > 20
        ):
            raise TaskRejected(
                400, "INVALID_REQUEST", "Last-Event-ID 必须是非负事件序号"
            )
        cursor = int(value)
    async with state.lock:
        await state.refresh()
        session = active_session(request, state)
        manager.find(session, task_id)
    return StreamingResponse(
        event_stream(manager, session, task_id, cursor),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store, no-transform", "X-Accel-Buffering": "no"},
    )
