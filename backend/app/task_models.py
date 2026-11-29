"""Public task and workspace contracts. Session identifiers never leave the store."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StrictBool

from app.domain.planning import Itinerary, TravelRequirements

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


class ErrorInfo(BaseModel):
    model_config = ConfigDict(frozen=True)

    code: str
    message: str
    request_id: str
    retryable: bool


class TaskSnapshot(BaseModel):
    task_id: UUID
    task_type: Literal["generate"] = "generate"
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


class WorkspaceResponse(BaseModel):
    status: Literal["empty", "ready"] = "empty"
    id: UUID | None = None
    revision: int | None = None
    active_task_id: UUID | None = None
    workspace: WorkspaceSnapshot | None = None
    active_task: TaskSnapshot | None = None
