"""Async execution, progress and atomic publication. All tasks belong to one loop."""

import asyncio
import logging
from collections import deque
from collections.abc import Callable
from contextvars import copy_context
from dataclasses import dataclass, replace
from time import monotonic
from typing import Literal, Protocol, get_args
from uuid import UUID, uuid4

from pydantic import ValidationError

from app.agent.planning import NodeEvent, plan_trip
from app.agent.revision import revise_trip
from app.domain.planning import IssueCode, PlanningResult, TravelRequirements
from app.domain.revision import (
    ConversationTurn,
    IntentKind,
    RevisionConstraints,
    RevisionResult,
)
from app.llm.client import ModelClient, ModelLimits, ModelTask, OpenAITransport
from app.observation import Observation, current
from app.pilot import PilotBudget
from app.state import (
    ApplicationState,
    ConversationEntry,
    Session,
    Task,
    TaskStatus,
    Workspace,
    WorkspaceBusiness,
)
from app.task_models import (
    ChatMessage,
    ErrorInfo,
    EventName,
    PublicStatus,
    TaskEvent,
    TaskSnapshot,
)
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
    "parse_operation": "正在理解您的请求",
    "validate_operation": "正在核对操作与范围",
    "execute_operation": "正在调整行程",
    "validate_candidate": "正在校验修改",
    "finalize_result": "正在整理结果",
}
GRAPH_FAILURES = {
    "DEPARTURE_IN_PAST",
    "HARD_CONSTRAINT_CONFLICT",
    "INSUFFICIENT_VERIFIED_POIS",
    "INVALID_PLAN_DATA",
    "INVALID_REPAIR_DATES",
    "GRAPH_LIMIT_EXCEEDED",
    "INVALID_MESSAGE",
    "INVALID_BASELINE",
    "INVALID_SCOPE",
    "INVALID_REVISION_DATA",
    "CONSTRAINT_CONFLICT",
    "REVISION_VALIDATION_FAILED",
    "NO_CHANGE",
    "LAST_POI",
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


@dataclass(frozen=True)
class ChatInput:
    message: str
    business: WorkspaceBusiness
    context: tuple[ConversationTurn, ...]


class Reviser(Protocol):
    async def __call__(
        self,
        chat: ChatInput,
        *,
        task_id: str,
        user_id: str,
        deadline: float,
        progress: Callable[[NodeEvent], None],
    ) -> RevisionResult: ...


def conversation_context(workspace: Workspace) -> tuple[ConversationTurn, ...]:
    turns: list[ConversationTurn] = []
    for user, assistant in zip(workspace.conversation, workspace.conversation[1:]):
        if (
            user.use_as_context
            and assistant.use_as_context
            and user.message.role == "user"
            and assistant.message.role == "assistant"
        ):
            turns.append(
                ConversationTurn(
                    user=user.message.content, assistant=assistant.message.content
                )
            )
    return tuple(turns[-6:])


class RealPlanner:
    """Lazy service assembly, shared resource ledgers, no mock fallback."""

    def __init__(self, pilot: PilotBudget | None = None) -> None:
        self.pilot = pilot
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
        try:
            model, limits, tools = self.services()
        except (ValidationError, ValueError):
            return PlanningResult(
                status="failed", failure_code="SERVICE_NOT_CONFIGURED"
            )
        return await plan_trip(
            requirements,
            task_id=task_id,
            model=model,
            model_task=ModelTask(user_id, deadline, limits),
            tools=tools,
            progress=progress,
        )

    def services(self) -> tuple[ModelClient, ModelLimits, ToolExecutor]:
        if self.runtime is None:
            settings = ToolSettings()
            pilot = self.pilot
            tools = ToolExecutor.real(
                settings,
                pilot.amap if pilot else None,
                pilot.grant_tool if pilot else None,
            )
            model, limits, self.transport = ModelClient.real(
                settings,
                pilot.model if pilot else None,
                pilot.grant_model if pilot else None,
            )
            self.runtime = model, limits, tools
        return self.runtime

    async def revise(
        self,
        chat: ChatInput,
        *,
        task_id: str,
        user_id: str,
        deadline: float,
        progress: Callable[[NodeEvent], None],
    ) -> RevisionResult:
        try:
            model, limits, tools = self.services()
        except (ValidationError, ValueError):
            return RevisionResult(
                kind="FAILED",
                reply="服务配置尚未就绪",
                failure_code="SERVICE_NOT_CONFIGURED",
            )
        return await revise_trip(
            chat.business.itinerary,
            chat.business.constraints,
            chat.message,
            task_id=task_id,
            model=model,
            model_task=ModelTask(user_id, deadline, limits),
            tools=tools,
            progress=progress,
            context=chat.context,
        )

    async def close(self) -> None:
        if self.transport is not None:
            await self.transport.aclose()


def snapshot(task: Task) -> TaskSnapshot:
    return TaskSnapshot(
        task_id=task.id,
        task_type=task.task_type,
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
    def __init__(
        self, state: ApplicationState, planner: Planner, reviser: Reviser | None = None
    ) -> None:
        self.state = state
        self.planner = planner
        self.pilot = planner.pilot if isinstance(planner, RealPlanner) else None
        self.reviser = (
            reviser
            if reviser is not None
            else planner.revise
            if isinstance(planner, RealPlanner)
            else None
        )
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
        self.check_admission(session)
        workspace = self.state.workspaces.get(session)
        if (
            workspace is not None
            and workspace.itinerary is not None
            and not confirm_replace
        ):
            raise TaskRejected(409, "REVISION_CONFLICT", "请确认替换当前行程")
        return self.start_task(session, workspace, requirements, request_id)

    def is_busy(self, session: Session) -> bool:
        return any(
            task.user_id == session.user_id for task, _ in self.executions.values()
        )

    def check_admission(self, session: Session) -> None:
        if not self.accepting:
            raise TaskRejected(503, "SYSTEM_BUSY", "规划服务暂不可用", True)
        if self.is_busy(session):
            raise TaskRejected(409, "WORKSPACE_BUSY", "当前账号已有规划任务", True)
        if len(self.executions) >= self.state.settings.agent_concurrency:
            raise TaskRejected(503, "SYSTEM_BUSY", "规划服务繁忙，请稍后重试", True)

    def submit_chat(
        self, session: Session, message: str, revision: int, request_id: str
    ) -> Task:
        self.check_admission(session)
        workspace = self.formal_workspace(session, revision)
        business = workspace.business
        assert business is not None
        chat = ChatInput(
            message,
            WorkspaceBusiness(
                business.original_requirements.model_copy(deep=True),
                business.itinerary.model_copy(deep=True),
                business.constraints.model_copy(deep=True),
                business.warnings,
            ),
            conversation_context(workspace),
        )
        return self.start_task(session, workspace, chat, request_id)

    def formal_workspace(self, session: Session, revision: int) -> Workspace:
        workspace = self.state.workspaces.get(session)
        if workspace is None or workspace.business is None:
            raise TaskRejected(404, "WORKSPACE_NOT_FOUND", "暂无正式行程")
        if workspace.revision != revision:
            raise TaskRejected(
                409, "REVISION_CONFLICT", "工作区版本已变化，请刷新", True
            )
        return workspace

    def start_task(
        self,
        session: Session,
        workspace: Workspace | None,
        data: TravelRequirements | ChatInput,
        request_id: str,
    ) -> Task:
        chat = isinstance(data, ChatInput)
        settings = self.state.settings
        budget = (
            settings.chat_timeout_seconds if chat else settings.plan_timeout_seconds
        )
        task = Task(
            uuid4(),
            session.user_id,
            session.id,
            workspace.id if workspace else None,
            "pending",
            self.state.clock(),
            workspace_revision=workspace.revision if workspace else None,
            deadline=monotonic() + budget,
            task_type="chat" if chat else "generate",
            request_id=request_id,
            events=deque(maxlen=self.state.settings.task_event_capacity),
        )
        context = copy_context()
        if self.pilot is not None:
            valid_plan = (
                workspace is None
                and isinstance(data, TravelRequirements)
                and data.city == "大连"
                and data.days == 2
                and data.travelers == 1
                and data.transport == "transit"
                and data.pace == "moderate"
                and not data.notes
                and data.budget_cny is None
            )
            try:
                self.pilot.admit(
                    task.id, session.user_id, task.task_type, valid_plan, task.deadline
                )
            except ValueError:
                raise TaskRejected(
                    409, "PILOT_NOT_AUTHORIZED", "本次操作不在先导授权范围"
                ) from None
            context = self.pilot.task_context(task.id)
        observation = Observation(str(task.id))
        context.run(current.set, observation)
        self.state.tasks.add(task)
        worker = asyncio.create_task(self.execute(task, data), context=context)
        self.executions[task.id] = (task, worker)
        worker.add_done_callback(lambda done: self.completed(task, done, observation))
        return task

    def completed(
        self,
        task: Task,
        worker: asyncio.Task[None],
        observation: Observation | None = None,
    ) -> None:
        # Release admission only after the worker exits, even if never started.
        self.executions.pop(task.id, None)
        if not worker.cancelled() and worker.exception() is not None:
            log.error(
                "planning worker exited unexpectedly", extra={"task_id": str(task.id)}
            )
            self.fail(task, "INTERNAL_ERROR")
        pilot = self.pilot
        try:
            if observation is not None:
                observation.finish(
                    task.status,
                    task.error.code if task.error else None,
                    pilot.diagnostic_snapshot(task.id) if pilot else None,
                    pilot.directory if pilot else None,
                )
        finally:
            if pilot is not None:
                pilot.release(task.id)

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
            and event.node in {"validate_itinerary", "validate_candidate"}
            and event.warnings
        ):
            task.message = "行程存在需要留意的提示"
            self.publish(task, "task_warning")

    def finish(
        self, task: Task, status: TaskStatus, message: str, name: EventName
    ) -> None:
        if self.pilot is not None:
            self.pilot.settle(task.id, status == "succeeded")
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
            "MODEL_BUDGET_EXCEEDED": "本次规划的模型调用预算已用完，行程未保存。",
            "INVALID_REPAIR_DATES": "行程修正时日期不一致，未能保存行程。",
            "OPENING_CONFLICT": "游览时间与景点营业时段冲突，未能完成行程调整",
            "PILOT_STOPPED": "先导任务结果超出授权范围，已停止",
        }.get(code, "未能生成符合要求的行程")
        if task.task_type == "chat":
            message = {
                "TIMEOUT": "对话任务超时，请重试",
                "INTERNAL_ERROR": "对话任务失败，请稍后重试",
                "LAST_POI": "不能删除当天最后一个景点",
                "TIME_CONFLICT": "修改与现有行程时段或餐休安排冲突",
                "CONSTRAINT_CONFLICT": "无法确认修改仍满足已有硬约束",
                "ROUTE_UNAVAILABLE": "无法核实修改后的相邻路线",
                "NO_CHANGE": "当前行程已符合该操作",
                "BUDGET_UNVERIFIABLE": "部分费用未知，无法确认满足预算上限",
                "BUDGET_EXCEEDED": "已知费用预计超出预算上限",
                "MODEL_FORMAT_ERROR": "请重新描述需求，每次只提出一项操作。",
                "MODEL_BUDGET_EXCEEDED": "对话模型调用预算已用完",
                "TOOL_BUDGET_EXCEEDED": "本次修改的地图调用预算已用完",
            }.get(
                code,
                "未能完成本次对话请求"
                if code
                not in {
                    "SERVICE_NOT_CONFIGURED",
                    "REVISION_CONFLICT",
                    "PILOT_STOPPED",
                    "OPENING_CONFLICT",
                }
                else message,
            )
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

    async def execute(self, task: Task, data: TravelRequirements | ChatInput) -> None:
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
                task.message = (
                    "对话任务已开始" if task.task_type == "chat" else "规划已开始"
                )
                self.publish(task, "task_started")
            async with asyncio.timeout(max(0, task.deadline - monotonic())):

                def progress(event: NodeEvent) -> None:
                    self.progress(task, event)

                if isinstance(data, ChatInput):
                    if self.reviser is None:
                        result: PlanningResult | RevisionResult = RevisionResult(
                            kind="FAILED",
                            reply="对话服务配置尚未就绪",
                            failure_code="SERVICE_NOT_CONFIGURED",
                        )
                    else:
                        result = await self.reviser(
                            data,
                            task_id=str(task.id),
                            user_id=str(task.user_id),
                            deadline=task.deadline,
                            progress=progress,
                        )
                else:
                    result = await self.planner(
                        data,
                        task_id=str(task.id),
                        user_id=str(task.user_id),
                        deadline=task.deadline,
                        progress=progress,
                    )
                async with self.state.lock:
                    await self.commit(task, data, result)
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
        data: TravelRequirements | ChatInput,
        result: PlanningResult | RevisionResult,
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
        workspace = self.state.workspaces.get(session)
        baseline = (workspace.id, workspace.revision) if workspace else (None, None)
        if baseline != (task.workspace_id, task.workspace_revision):
            self.fail(task, "REVISION_CONFLICT")
            return
        if (
            isinstance(data, ChatInput)
            and isinstance(result, RevisionResult)
            and workspace
        ):
            self.commit_chat(task, session, workspace, data, result)
            return
        if not isinstance(data, TravelRequirements) or not isinstance(
            result, PlanningResult
        ):
            self.fail(task, "INTERNAL_ERROR")
            return
        if (
            self.pilot is not None
            and result.status == "success"
            and not self.pilot.matches_result(task.id, "plan", node=task.stage)
        ):
            self.fail(task, "PILOT_STOPPED")
            return
        itinerary, constraints = result.itinerary, result.constraints
        if (
            result.status != "success"
            or itinerary is None
            or constraints is None
            or any(issue.severity == "blocking" for issue in result.issues)
        ):
            self.fail_graph_result(task, result.failure_code)
            return
        if (
            itinerary.requirements != data
            or constraints.request != data
            or constraints.dates != tuple(day.date for day in itinerary.days)
        ):
            self.fail(task, "INTERNAL_ERROR")
            return
        business = WorkspaceBusiness(
            data,
            itinerary,
            RevisionConstraints.model_validate(constraints.model_dump()),
            tuple(issue for issue in result.issues if issue.severity == "warning"),
        )
        if workspace is None:
            workspace = self.state.workspaces.create(
                session,
                self.state.clock(),
                self.state.settings.workspace_idle_ttl_seconds,
            )
        workspace.business = business
        workspace.conversation = ()
        workspace.undo_snapshot = None
        workspace.revision += 1
        self.updated(workspace, session)
        task.workspace_id = workspace.id
        self.finish(task, "succeeded", "行程已提交", "task_succeeded")

    def fail_graph_result(self, task: Task, code: str | None) -> None:
        if code not in GRAPH_FAILURES and code != "SERVICE_NOT_CONFIGURED":
            code = "INTERNAL_ERROR"
        self.fail(task, code or "INTERNAL_ERROR")

    def updated(self, workspace: Workspace, session: Session) -> None:
        workspace.updated_at = self.state.clock()
        self.state.touch_workspace(workspace, session)

    def chat_message(
        self,
        role: Literal["user", "assistant", "system"],
        content: str,
        kind: IntentKind | Literal["UNDO"],
        revision: int,
    ) -> ConversationEntry:
        return ConversationEntry(
            ChatMessage(
                id=uuid4(),
                role=role,
                content=content[:2000],
                kind=kind,
                revision=revision,
                created_at=self.state.clock(),
            )
        )

    def commit_chat(
        self,
        task: Task,
        session: Session,
        workspace: Workspace,
        chat: ChatInput,
        result: RevisionResult,
    ) -> None:
        if result.kind == "FAILED":
            self.fail_graph_result(task, result.failure_code)
            return
        if self.pilot is not None and not self.pilot.matches_result(
            task.id, result.kind.lower(), node=task.stage
        ):
            self.fail(task, "PILOT_STOPPED")
            return
        old = workspace.business
        if (
            old is None
            or old != chat.business
            or not result.reply.strip()
            or result.failure_code
            or any(
                issue.severity == "blocking"
                for issue in (*result.issues, *result.warnings)
            )
        ):
            self.fail(task, "INTERNAL_ERROR")
            return

        candidate = old
        revision = workspace.revision
        undo = workspace.undo_snapshot
        if result.kind == "MODIFY":
            itinerary, requirements, constraints, scope = (
                result.itinerary,
                result.requirements,
                result.constraints,
                result.scope,
            )
            if (
                itinerary is None
                or requirements is None
                or constraints is None
                or scope is None
                or itinerary.requirements != requirements
                or constraints.request != requirements
                or constraints.dates != old.constraints.dates
                or tuple(day.date for day in itinerary.days) != constraints.dates
                or not set(scope.dates).issubset(constraints.dates)
                or any(
                    getattr(requirements, name)
                    != getattr(old.original_requirements, name)
                    for name in ("city", "departure", "days", "travelers")
                )
                or any(
                    before != after
                    for before, after in zip(old.itinerary.days, itinerary.days)
                    if before.date not in scope.dates
                )
            ):
                self.fail(task, "INVALID_REVISION_DATA")
                return
            prior, revised = old.constraints.extracted, constraints.extracted
            prior_cap, revised_cap = prior.hard_budget_cny, revised.hard_budget_cny
            if (
                revised.conflict
                or (
                    prior_cap is not None
                    and (revised_cap is None or revised_cap > prior_cap)
                )
                or any(
                    not set(getattr(prior, field)).issubset(getattr(revised, field))
                    for field in ("required_places", "avoided_places", "hard_needs")
                )
            ):
                self.fail(task, "INVALID_REVISION_DATA")
                return
            unaffected_warnings = tuple(
                issue
                for issue in old.warnings
                if issue.date is not None and issue.date not in scope.dates
            )
            candidate = WorkspaceBusiness(
                old.original_requirements,
                itinerary,
                constraints,
                tuple(dict.fromkeys((*unaffected_warnings, *result.warnings))),
            )
            revision += 1
            undo = old
        elif (
            result.itinerary is not None
            or result.constraints is not None
            or result.requirements is not None
        ):
            self.fail(task, "INVALID_REVISION_DATA")
            return

        conversation = (
            *workspace.conversation,
            self.chat_message("user", chat.message, result.kind, revision),
            self.chat_message("assistant", result.reply, result.kind, revision),
        )[-24:]
        workspace.business = candidate
        workspace.undo_snapshot = undo
        workspace.revision = revision
        workspace.conversation = conversation
        self.updated(workspace, session)
        self.finish(
            task,
            "succeeded",
            "行程已提交" if result.kind == "MODIFY" else "回复已提交",
            "task_succeeded",
        )

    def undo(self, session: Session, revision: int) -> Workspace:
        workspace = self.formal_workspace(session, revision)
        if self.is_busy(session):
            raise TaskRejected(409, "WORKSPACE_BUSY", "当前工作区有运行中的任务", True)
        previous = workspace.undo_snapshot
        if previous is None:
            raise TaskRejected(409, "UNDO_UNAVAILABLE", "没有可撤销的修改")
        next_revision = revision + 1
        conversation = tuple(
            replace(entry, use_as_context=False)
            if entry.message.revision == revision
            else entry
            for entry in workspace.conversation
        )
        event = self.chat_message(
            "system", "已撤销最近一次行程修改。", "UNDO", next_revision
        )
        workspace.business = previous
        workspace.undo_snapshot = None
        workspace.revision = next_revision
        workspace.conversation = (*conversation, event)[-24:]
        self.updated(workspace, session)
        return workspace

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
