"""Application-owned state. Coordinate mutations under ApplicationState.lock."""

import asyncio
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from secrets import token_urlsafe
from typing import Literal
from uuid import UUID, uuid4

from app.config import Settings
from app.domain.planning import Itinerary, TravelRequirements, ValidationIssue
from app.domain.revision import RevisionConstraints
from app.task_models import ChatMessage, ErrorInfo, TaskEvent, TaskType
from app.users import User, UserConfigError, UserStore

Clock = Callable[[], datetime]
TaskStatus = Literal["pending", "running", "succeeded", "failed", "cancelled"]


def utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True)
class Session:
    id: str
    user_id: UUID
    credential_version: int
    created_at: datetime
    expires_at: datetime


class SessionStore:
    def __init__(self) -> None:
        self.by_id: dict[str, Session] = {}
        self.by_user: dict[UUID, Session] = {}

    def create(self, user: User, now: datetime, ttl: int) -> Session:
        if user.id in self.by_user:
            raise ValueError("Revoke the existing session before creating another")
        session = Session(
            token_urlsafe(32),
            user.id,
            user.credential_version,
            now,
            now + timedelta(seconds=ttl),
        )
        self.by_id[session.id] = session
        self.by_user[user.id] = session
        return session

    def remove(self, session: Session) -> None:
        if self.by_id.pop(session.id, None) is not None:
            self.by_user.pop(session.user_id, None)


@dataclass(frozen=True)
class WorkspaceBusiness:
    original_requirements: TravelRequirements
    itinerary: Itinerary
    constraints: RevisionConstraints
    warnings: tuple[ValidationIssue, ...] = ()


@dataclass(frozen=True)
class ConversationEntry:
    message: ChatMessage
    use_as_context: bool = True


@dataclass
class Workspace:
    id: UUID
    user_id: UUID
    session_id: str
    created_at: datetime
    expires_at: datetime
    revision: int = 0
    business: WorkspaceBusiness | None = None
    conversation: tuple[ConversationEntry, ...] = ()
    undo_snapshot: WorkspaceBusiness | None = None
    updated_at: datetime | None = None

    @property
    def itinerary(self) -> Itinerary | None:
        return self.business.itinerary if self.business else None

    @property
    def requirements(self) -> TravelRequirements | None:
        return self.business.constraints.request if self.business else None


class WorkspaceStore:
    def __init__(self) -> None:
        self.by_session: dict[str, Workspace] = {}

    def get(self, session: Session) -> Workspace | None:
        workspace = self.by_session.get(session.id)
        if workspace is not None and workspace.user_id == session.user_id:
            return workspace
        return None

    def create(self, session: Session, now: datetime, ttl: int) -> Workspace:
        if session.expires_at <= now or session.id in self.by_session:
            raise ValueError("An active session without a workspace is required")
        workspace = Workspace(
            uuid4(),
            session.user_id,
            session.id,
            now,
            min(session.expires_at, now + timedelta(seconds=ttl)),
        )
        self.by_session[session.id] = workspace
        return workspace

    def remove(self, session_id: str) -> None:
        self.by_session.pop(session_id, None)


@dataclass
class Task:
    id: UUID
    user_id: UUID
    session_id: str
    workspace_id: UUID | None
    status: TaskStatus
    created_at: datetime
    finished_at: datetime | None = None
    workspace_revision: int | None = None
    deadline: float = 0
    request_id: str = ""
    started_at: datetime | None = None
    stage: str = "pending"
    message: str = "任务已接受"
    tool_calls_used: int = 0
    model_calls_used: int = 0
    error: ErrorInfo | None = None
    sequence: int = 0
    events: deque[TaskEvent] = field(default_factory=lambda: deque(maxlen=100))
    changed: asyncio.Event = field(default_factory=asyncio.Event)
    task_type: TaskType = "generate"

    def __post_init__(self) -> None:
        if (self.status in {"pending", "running"}) != (self.finished_at is None):
            raise ValueError("Task status and finish time disagree")
        if self.finished_at is not None and self.finished_at < self.created_at:
            raise ValueError("Task finish time precedes creation")


class TaskStore:
    def __init__(self) -> None:
        self._by_id: dict[UUID, Task] = {}

    def add(self, task: Task) -> None:
        if task.id in self._by_id:
            raise ValueError("Task ID already exists")
        self._by_id[task.id] = task

    def get(self, task_id: UUID, session: Session) -> Task | None:
        task = self._by_id.get(task_id)
        if task is not None and (task.user_id, task.session_id) == (
            session.user_id,
            session.id,
        ):
            return task
        return None

    def active(
        self, session: Session, workspace: Workspace | None = None
    ) -> Task | None:
        return next(
            (
                task
                for task in self._by_id.values()
                if (task.user_id, task.session_id) == (session.user_id, session.id)
                and (workspace is None or task.workspace_id == workspace.id)
                and task.status in {"pending", "running"}
            ),
            None,
        )

    def remove_session(self, session_id: str) -> None:
        self._remove_matching(lambda task: task.session_id == session_id)

    def remove_user(self, user_id: UUID) -> None:
        self._remove_matching(lambda task: task.user_id == user_id)

    def expire(self, now: datetime, retention_seconds: int) -> None:
        threshold = now - timedelta(seconds=retention_seconds)
        self._remove_matching(
            lambda task: task.finished_at is not None and task.finished_at <= threshold
        )

    def _remove_matching(self, predicate: Callable[[Task], bool]) -> None:
        for key in [key for key, task in self._by_id.items() if predicate(task)]:
            del self._by_id[key]


class LoginLimiter:
    """Bounded peer buckets. Charge before hashing, release the charge on success."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.buckets: dict[str, tuple[datetime, int]] = {}

    def expire(self, now: datetime) -> None:
        for key in [key for key, (end, _) in self.buckets.items() if end <= now]:
            del self.buckets[key]

    def reserve(self, peer: str, now: datetime) -> datetime | None:
        self.expire(now)
        if (
            peer not in self.buckets
            and len(self.buckets) >= self.settings.login_limit_capacity
        ):
            return None
        end, count = self.buckets.get(
            peer, (now + timedelta(seconds=self.settings.login_window_seconds), 0)
        )
        if count >= self.settings.login_attempt_limit:
            return None
        self.buckets[peer] = end, count + 1
        return end

    def succeeded(self, peer: str, end: datetime) -> None:
        bucket = self.buckets.get(peer)
        if bucket is None or bucket[0] != end:
            return
        if bucket[1] == 1:
            del self.buckets[peer]
        else:
            self.buckets[peer] = end, bucket[1] - 1


class ApplicationState:
    def __init__(self, settings: Settings, clock: Clock) -> None:
        self.settings = settings
        self.clock = clock
        self.users = UserStore(settings.user_file)
        self.sessions = SessionStore()
        self.workspaces = WorkspaceStore()
        self.tasks = TaskStore()
        self.limiter = LoginLimiter(settings)
        self.lock = asyncio.Lock()
        self.password_slots = asyncio.Semaphore(2)
        self.on_workspace_clear: Callable[[Session], None] | None = None

    def clear_workspace(self, session: Session) -> None:
        if self.on_workspace_clear is not None:
            self.on_workspace_clear(session)
        self.workspaces.remove(session.id)
        self.tasks.remove_session(session.id)

    def revoke(self, session: Session) -> None:
        self.sessions.remove(session)
        self.clear_workspace(session)

    async def refresh(self) -> dict[UUID, User]:
        """Run under the application lock before authorizing or mutating state."""
        try:
            config = await asyncio.to_thread(self.users.read)
        except UserConfigError:
            for session in list(self.sessions.by_id.values()):
                self.revoke(session)
            raise
        users = {user.id: user for user in config.users}
        now = self.clock()
        for session in list(self.sessions.by_id.values()):
            user = users.get(session.user_id)
            if (
                session.expires_at <= now
                or user is None
                or not user.enabled
                or user.credential_version != session.credential_version
            ):
                self.revoke(session)
                continue
            workspace = self.workspaces.get(session)
            if workspace is not None and workspace.expires_at <= now:
                self.clear_workspace(session)
        self.tasks.expire(now, self.settings.task_retention_seconds)
        self.limiter.expire(now)
        return users

    def touch_workspace(self, workspace: Workspace, session: Session) -> None:
        workspace.expires_at = min(
            session.expires_at,
            self.clock() + timedelta(seconds=self.settings.workspace_idle_ttl_seconds),
        )
