"""Public task and workspace contracts. Session identifiers never leave the store."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StringConstraints

from app.domain.planning import (
    Itinerary,
    Money,
    Pace,
    TravelRequirements,
    ValidationIssue,
)
from app.domain.revision import IntentKind

TaskType = Literal["generate", "chat"]
PublicStatus = Literal["PENDING", "RUNNING", "SUCCEEDED", "FAILED", "CANCELLED"]
EventName = Literal[
    "task_snapshot",
    "task_started",
    "stage_changed",
    "task_warning",
    "task_succeeded",
    "task_failed",
    "task_cancelled",
]


class PlanRequest(TravelRequirements):
    confirm_replace: StrictBool = False


class UndoRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: Annotated[int, Field(strict=True, ge=0)]


class ChatRequest(UndoRequest):
    message: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)
    ]


class ChatMessage(BaseModel):
    model_config = ConfigDict(frozen=True)
    id: UUID
    role: Literal["user", "assistant", "system"]
    content: str
    kind: IntentKind | Literal["UNDO"]
    revision: int
    created_at: datetime


class PublicConstraints(BaseModel):
    required_places: tuple[str, ...]
    avoided_places: tuple[str, ...]
    hard_needs: tuple[str, ...]
    extra_interests: tuple[str, ...]
    hard_budget_cny: Money | None
    day_paces: dict[str, Pace]


class ErrorInfo(BaseModel):
    model_config = ConfigDict(frozen=True)

    code: str
    message: str
    request_id: str
    retryable: bool


class TaskSnapshot(BaseModel):
    task_id: UUID
    task_type: TaskType = "generate"
    status: PublicStatus
    workspace_id: UUID | None
    stage: str
    message: str
    tool_calls_used: int
    model_calls_used: int
    started_at: datetime | None
    finished_at: datetime | None
    error: ErrorInfo | None
    sequence: int


class TaskEvent(TaskSnapshot):
    event: EventName
    timestamp: datetime


class TaskAccepted(BaseModel):
    task_id: UUID
    status: Literal["PENDING"] = "PENDING"


class WorkspaceSnapshot(BaseModel):
    id: UUID
    revision: int
    requirements: TravelRequirements
    itinerary: Itinerary
    constraints: PublicConstraints
    warnings: tuple[ValidationIssue, ...] = ()
    conversation: tuple[ChatMessage, ...] = ()
    can_undo: bool = False


class WorkspaceResponse(BaseModel):
    map_sdk_allowed: bool = Field(default=True, exclude_if=lambda allowed: allowed)
    status: Literal["empty", "ready"] = "empty"
    id: UUID | None = None
    revision: int | None = None
    active_task_id: UUID | None = None
    workspace: WorkspaceSnapshot | None = None
    active_task: TaskSnapshot | None = None
