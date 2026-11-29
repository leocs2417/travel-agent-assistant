"""Async execution, progress and atomic publication. All tasks belong to one loop."""

import asyncio
import logging
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from time import monotonic
from typing import Protocol, get_args
from uuid import UUID, uuid4

from pydantic import ValidationError

from app.agent.planning import NodeEvent, plan_trip
from app.domain.planning import IssueCode, PlanningResult, TravelRequirements
from app.llm.client import ModelClient, ModelLimits, ModelTask, OpenAITransport
from app.state import ApplicationState, Session, Task, TaskStatus
from app.task_models import ErrorInfo, EventName, PublicStatus, TaskEvent, TaskSnapshot
from app.tool_resources import AdapterError, ErrorCode
from app.tool_settings import ToolSettings
from app.tools.executor import ToolExecutor
from app.users import UserConfigError

log = logging.getLogger(__name__)
TERMINAL = {"succeeded", "failed", "cancelled"}
STATUSES: dict[TaskStatus, PublicStatus] = {
    "pending": "PENDING",
    "running": "RUNNING",
    "succeeded": "SUCCEEDED",
    "failed": "FAILED",
    "cancelled": "CANCELLED",
}
STAGES = {
    "normalize_requirements": "正在核对旅行需求",
    "retrieve_pois": "正在检索并核对景点",
    "draft_itinerary": "正在编排行程草案",
    "enrich_itinerary": "正在补充路线与旅行信息",
    "finalize_itinerary": "正在计算时间和预算",
    "validate_itinerary": "正在校验行程",
    "repair_itinerary": "正在修正行程",
}
GRAPH_FAILURES = {
    "DEPARTURE_IN_PAST",
    "HARD_CONSTRAINT_CONFLICT",
    "INSUFFICIENT_VERIFIED_POIS",
    "INVALID_PLAN_DATA",
    "INVALID_REPAIR_DATES",
    "GRAPH_LIMIT_EXCEEDED",
    *get_args(IssueCode),
    *(item.value for item in ErrorCode),
}
RETRYABLE = {
    "TIMEOUT",
    "MODEL_TIMEOUT",
    "NETWORK_ERROR",
    "MODEL_NETWORK_ERROR",
    "RATE_LIMITED",
    "MODEL_RATE_LIMITED",
    "REVISION_CONFLICT",
}


@dataclass
class TaskRejected(Exception):
    status: int
    code: str
    message: str
    retryable: bool = False


class Planner(Protocol):
    async def __call__(
        self,
        requirements: TravelRequirements,
        *,
        task_id: str,
        user_id: str,
        deadline: float,
        progress: Callable[[NodeEvent], None],
    ) -> PlanningResult: ...


class RealPlanner:
    """Lazy service assembly, shared resource ledgers, no mock fallback."""

    def __init__(self) -> None:
        self.runtime: tuple[ModelClient, ModelLimits, ToolExecutor] | None = None
        self.transport: OpenAITransport | None = None

    async def __call__(
        self,
        requirements: TravelRequirements,
        *,
        task_id: str,
        user_id: str,
        deadline: float,
        progress: Callable[[NodeEvent], None],
    ) -> PlanningResult:
        if self.runtime is None:
            try:
                settings = ToolSettings()
                tools = ToolExecutor.real(settings)
                model, limits, transport = ModelClient.real(settings)
            except (ValidationError, ValueError):
                return PlanningResult(
                    status="failed", failure_code="SERVICE_NOT_CONFIGURED"
                )
            self.transport = transport
            self.runtime = model, limits, tools
        model, limits, tools = self.runtime
        return await plan_trip(
            requirements,
            task_id=task_id,
            model=model,
            model_task=ModelTask(user_id, deadline, limits),
            tools=tools,
            progress=progress,
        )

    async def close(self) -> None:
        if self.transport is not None:
            await self.transport.aclose()


def snapshot(task: Task) -> TaskSnapshot:
    return TaskSnapshot(
        task_id=task.id,
        status=STATUSES[task.status],
        workspace_id=task.workspace_id,
        stage=task.stage,
        message=task.message,
        tool_calls_used=task.tool_calls_used,
        model_calls_used=task.model_calls_used,
        started_at=task.started_at,
        finished_at=task.finished_at,
        error=task.error,
        sequence=task.sequence,
    )


class TaskManager:
    def __init__(self, state: ApplicationState, planner: Planner) -> None:
        self.state = state
        self.planner = planner
        self.executions: dict[UUID, tuple[Task, asyncio.Task[None]]] = {}
        self.accepting = True
        state.on_workspace_clear = self.revoke_workspace

    def submit(
        self,
        session: Session,
        requirements: TravelRequirements,
        confirm_replace: bool,
        request_id: str,
    ) -> Task:
        """Called with ApplicationState.lock held and current session verified."""
        if not self.accepting:
            raise TaskRejected(503, "SYSTEM_BUSY", "规划服务暂不可用", True)
        if any(t.user_id == session.user_id for t, _ in self.executions.values()):
            raise TaskRejected(409, "WORKSPACE_BUSY", "当前账号已有规划任务", True)
        if len(self.executions) >= self.state.settings.agent_concurrency:
            raise TaskRejected(503, "SYSTEM_BUSY", "规划服务繁忙，请稍后重试", True)
        workspace = self.state.workspaces.get(session)
        if (
            workspace is not None
            and workspace.itinerary is not None
            and not confirm_replace
        ):
            raise TaskRejected(409, "REVISION_CONFLICT", "请确认替换当前行程")
        task = Task(
            uuid4(),
            session.user_id,
            session.id,
            workspace.id if workspace else None,
            "pending",
            self.state.clock(),
            workspace_revision=workspace.revision if workspace else None,
            deadline=monotonic() + self.state.settings.plan_timeout_seconds,
            request_id=request_id,
            events=deque(maxlen=self.state.settings.task_event_capacity),
        )
        self.state.tasks.add(task)
        worker = asyncio.create_task(self.execute(task, requirements))
        self.executions[task.id] = (task, worker)
        worker.add_done_callback(lambda done: self.completed(task, done))
        return task

    def completed(self, task: Task, worker: asyncio.Task[None]) -> None:
        # Release admission only after the worker exits, even if never started.
        self.executions.pop(task.id, None)
        if not worker.cancelled() and worker.exception() is not None:
            log.error(
                "planning worker exited unexpectedly", extra={"task_id": str(task.id)}
            )
            self.fail(task, "INTERNAL_ERROR")

    def find(self, session: Session, identity: UUID) -> Task:
        task = self.state.tasks.get(identity, session)
        if task is None:
            raise TaskRejected(404, "TASK_NOT_FOUND", "未找到任务")
        return task

    def publish(self, task: Task, name: EventName) -> None:
        task.sequence += 1
        task.events.append(self.event(task, name))
        old, task.changed = task.changed, asyncio.Event()
        old.set()

    def event(self, task: Task, name: EventName = "task_snapshot") -> TaskEvent:
        return TaskEvent(
            **snapshot(task).model_dump(), event=name, timestamp=self.state.clock()
        )

    def progress(self, task: Task, event: NodeEvent) -> None:
        if task.status != "running" or event.task_id != str(task.id):
            return
        task.tool_calls_used = event.tool_calls
        task.model_calls_used = event.model_calls
        if event.status == "started" and event.node in STAGES:
            task.stage = event.node
            task.message = STAGES[event.node]
            self.publish(task, "stage_changed")
        if (
            event.status == "finished"
            and event.node == "validate_itinerary"
            and event.warnings
        ):
            task.message = "行程存在需要留意的提示"
            self.publish(task, "task_warning")

    def finish(
        self, task: Task, status: TaskStatus, message: str, name: EventName
    ) -> None:
        task.status = status
        task.finished_at = self.state.clock()
        task.message = message
        self.publish(task, name)

    def fail(self, task: Task, code: str) -> None:
        if task.status in TERMINAL:
            return
        message = {
            "TIMEOUT": "规划超时，请重试",
            "SERVICE_NOT_CONFIGURED": "规划服务配置尚未就绪",
            "REVISION_CONFLICT": "工作区已变化，未提交行程",
            "INTERNAL_ERROR": "规划失败，请稍后重试",
        }.get(code, "未能生成符合要求的行程")
        task.error = ErrorInfo(
            code=code,
            message=message,
            request_id=task.request_id,
            retryable=code in RETRYABLE,
        )
        self.finish(task, "failed", message, "task_failed")

    def cancel(self, task: Task) -> None:
        if task.status == "cancelled":
            return
        if task.status in TERMINAL:
            raise TaskRejected(409, "REVISION_CONFLICT", "任务已结束，无法取消")
        self.finish(task, "cancelled", "任务已取消", "task_cancelled")
        if entry := self.executions.get(task.id):
            entry[1].cancel()

    def revoke_workspace(self, session: Session) -> None:
        for task, _ in self.executions.values():
            if task.session_id == session.id and task.status not in TERMINAL:
                self.cancel(task)

    async def execute(self, task: Task, requirements: TravelRequirements) -> None:
        try:
            async with self.state.lock:
                if task.status != "pending":
                    return
                if monotonic() >= task.deadline:
                    self.fail(task, "TIMEOUT")
                    return
                task.status = "running"
                task.started_at = self.state.clock()
                task.stage = "running"
                task.message = "规划已开始"
                self.publish(task, "task_started")
            async with asyncio.timeout(max(0, task.deadline - monotonic())):
                result = await self.planner(
                    requirements,
                    task_id=str(task.id),
                    user_id=str(task.user_id),
                    deadline=task.deadline,
                    progress=lambda event: self.progress(task, event),
                )
                async with self.state.lock:
                    await self.commit(task, requirements, result)
        except asyncio.CancelledError:
            if task.status not in TERMINAL:
                self.finish(task, "cancelled", "任务已取消", "task_cancelled")
            raise
        except TimeoutError:
            async with self.state.lock:
                self.fail(task, "TIMEOUT")
        except UserConfigError:
            async with self.state.lock:
                self.fail(task, "SERVICE_NOT_CONFIGURED")
        except AdapterError as exc:
            async with self.state.lock:
                self.fail(task, exc.code)
        except Exception as exc:
            log.error(
                "planning execution failed",
                extra={"task_id": str(task.id), "failure_type": type(exc).__name__},
            )
            async with self.state.lock:
                self.fail(task, "INTERNAL_ERROR")

    async def commit(
        self,
        task: Task,
        requirements: TravelRequirements,
        result: PlanningResult,
    ) -> None:
        await self.state.refresh()
        session = self.state.sessions.by_id.get(task.session_id)
        if (
            task.status != "running"
            or session is None
            or self.state.tasks.get(task.id, session) is not task
        ):
            return
        if monotonic() >= task.deadline:
            self.fail(task, "TIMEOUT")
            return
        task.tool_calls_used = result.tool_calls
        task.model_calls_used = result.model_calls
        itinerary = result.itinerary
        if (
            result.status != "success"
            or itinerary is None
            or any(issue.severity == "blocking" for issue in result.issues)
        ):
            code = result.failure_code
            if code not in GRAPH_FAILURES and code != "SERVICE_NOT_CONFIGURED":
                code = "INTERNAL_ERROR"
            self.fail(task, code or "INTERNAL_ERROR")
            return
        if itinerary.requirements != requirements:
            self.fail(task, "INTERNAL_ERROR")
            return
        workspace = self.state.workspaces.get(session)
        baseline = (workspace.id, workspace.revision) if workspace else (None, None)
        if baseline != (task.workspace_id, task.workspace_revision):
            self.fail(task, "REVISION_CONFLICT")
            return
        if workspace is None:
            workspace = self.state.workspaces.create(
                session,
                self.state.clock(),
                self.state.settings.workspace_idle_ttl_seconds,
            )
        workspace.requirements = requirements
        workspace.itinerary = itinerary
        workspace.conversation = ()
        workspace.undo_snapshot = None
        workspace.revision += 1
        self.state.touch_workspace(workspace, session)
        task.workspace_id = workspace.id
        self.finish(task, "succeeded", "行程已提交", "task_succeeded")

    async def close(self) -> None:
        async with self.state.lock:
            self.accepting = False
            active = tuple(self.executions.values())
            for task, _ in active:
                if task.status not in TERMINAL:
                    self.cancel(task)
        if active:
            _, pending = await asyncio.wait(
                [worker for _, worker in active],
                timeout=self.state.settings.task_shutdown_timeout_seconds,
            )
            if pending:
                log.warning(
                    "planning worker shutdown timed out",
                    extra={"pending": len(pending)},
                )
        if isinstance(self.planner, RealPlanner):
            await self.planner.close()
