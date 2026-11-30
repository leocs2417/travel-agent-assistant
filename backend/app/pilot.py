"""Single-use, operator-armed limits for the Phase 4.8-B real pilot."""

import json
import logging
import os
import stat
from collections import Counter
from contextvars import Context, ContextVar, copy_context
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic
from typing import Literal
from uuid import UUID

import httpx
from pydantic import AwareDatetime, BaseModel, ConfigDict, ValidationError

from app.observation import count, record
from app.tool_resources import AdapterError, ErrorCode
from app.tools.mcp_client import SCHEMAS, SEARCH
from app.users import UserConfigError, UserStore

log = logging.getLogger(__name__)

Resource = Literal["llm", "tokens", "business", "search", "protocol"]
TOTAL: dict[Resource, int] = {
    "llm": 20,
    "tokens": 476_000,
    "business": 36,
    "search": 6,
    "protocol": 10,
}


@dataclass(frozen=True)
class Step:
    kind: str
    limits: dict[Resource, int]


STEPS = (
    Step(
        "plan",
        {"llm": 8, "tokens": 200_000, "business": 24, "search": 4, "protocol": 5},
    ),
    Step(
        "query", {"llm": 2, "tokens": 36_000, "business": 0, "search": 0, "protocol": 0}
    ),
    Step(
        "modify",
        {"llm": 5, "tokens": 120_000, "business": 0, "search": 0, "protocol": 0},
    ),
    Step(
        "replace",
        {"llm": 5, "tokens": 120_000, "business": 12, "search": 2, "protocol": 5},
    ),
)
_PROTOCOL = {"initialize", "tools/list", "notifications/initialized", "GET", "DELETE"}


class PilotPermit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    account: str
    expires_at: AwareDatetime


@dataclass
class ActiveStep:
    task_id: UUID
    step: Step
    deadline: float
    counts: Counter[Resource] = field(default_factory=Counter)
    methods: Counter[str] = field(default_factory=Counter)
    llm_grant: int | None = None
    tool_grant: str | None = None
    settled: bool = False


_task_identity: ContextVar[UUID | None] = ContextVar("pilot_task", default=None)


class PilotBudget:
    def __init__(self, user_id: UUID, expires_at: datetime) -> None:
        self.directory: Path | None = None
        self.user_id = user_id
        self.expires_at = expires_at
        self.totals: Counter[Resource] = Counter()
        self.active: ActiveStep | None = None
        self.position = 0
        self.stopped = False

    @classmethod
    def arm(cls, file: Path, users: UserStore) -> "PilotBudget":
        """Persist the spent marker before exposing any externally capable routes."""
        try:
            parent = file.parent.stat()
            if parent.st_uid != os.getuid() or parent.st_mode & 0o077:
                raise ValueError
            descriptor = os.open(file, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            with os.fdopen(descriptor, "rb") as source:
                mode = os.fstat(source.fileno())
                if (
                    not stat.S_ISREG(mode.st_mode)
                    or mode.st_uid != os.getuid()
                    or mode.st_mode & 0o077
                    or mode.st_size > 4096
                ):
                    raise ValueError
                permit = PilotPermit.model_validate_json(source.read(4097))
            if permit.expires_at <= datetime.now(UTC):
                raise ValueError
            owner = next(
                (
                    user
                    for user in users.read().users
                    if user.username == permit.account and user.enabled
                ),
                None,
            )
            if owner is None:
                raise ValueError
            marker = file.with_name(file.name + ".spent")
            fd = os.open(marker, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as spent:
                spent.write(b"Consumed before runtime activation.\n")
                spent.flush()
                os.fsync(spent.fileno())
            directory = os.open(file.parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        except (OSError, ValueError, ValidationError, UserConfigError):
            raise RuntimeError(
                "Pilot permit unavailable, invalid, or already spent"
            ) from None
        budget = cls(owner.id, permit.expires_at)
        budget.directory = file.parent
        return budget

    @staticmethod
    def task_context(task_id: UUID) -> Context:
        context = copy_context()
        context.run(_task_identity.set, task_id)
        return context

    def admit(
        self,
        task_id: UUID,
        user_id: UUID,
        task_type: str,
        valid_plan: bool,
        deadline: float,
    ) -> None:
        if (
            self.stopped
            or datetime.now(UTC) >= self.expires_at
            or self.active
            or self.position >= len(STEPS)
            or self.user_id != user_id
        ):
            raise ValueError("Pilot admission declined")
        step = STEPS[self.position]
        if (task_type == "generate") != (step.kind == "plan") or (
            step.kind == "plan" and not valid_plan
        ):
            raise ValueError("Pilot step does not match")
        self.active = ActiveStep(task_id, step, deadline)

    def matches_result(
        self, task_id: UUID, kind: str, *, node: str | None = None
    ) -> bool:
        active = self.active
        expected = None
        if active is None or active.task_id != task_id:
            rule = "result_task_mismatch"
        else:
            expected = "modify" if active.step.kind == "replace" else active.step.kind
            if self.stopped:
                rule = "pilot_already_stopped"
            elif datetime.now(UTC) >= self.expires_at:
                rule = "permit_expired"
            elif monotonic() >= active.deadline:
                rule = "task_deadline_expired"
            elif kind != expected:
                rule = "result_kind_mismatch"
            else:
                return True
        record(
            "pilot_stop",
            code="PILOT_STOPPED",
            rule=rule,
            expected_result=expected,
            actual_result=kind,
            node=node,
            budget=self.diagnostic_snapshot(task_id),
        )
        return False

    def settle(self, task_id: UUID, success: bool) -> None:
        if self.active and self.active.task_id == task_id and not self.active.settled:
            self.active.settled = True
            self.stopped |= not success
            if success:
                self.position += 1

    def diagnostic_snapshot(self, task_id: UUID) -> dict[str, object] | None:
        if not self.active or self.active.task_id != task_id:
            return None
        active = self.active
        return {
            "step": active.step.kind,
            "step_http_counts": dict(active.counts),
            "protocol_methods": dict(active.methods),
            "total_http_counts": dict(self.totals),
            "step_remaining": {
                resource: cap - active.counts[resource]
                for resource, cap in active.step.limits.items()
            },
            "remaining": {
                resource: cap - self.totals[resource] for resource, cap in TOTAL.items()
            },
        }

    def release(self, task_id: UUID) -> None:
        if self.active and self.active.task_id == task_id:
            self.settle(task_id, False)
            log.info(
                "pilot task requests accounted",
                extra={
                    "task_id": str(task_id),
                    "pilot_step": self.active.step.kind,
                    "step_requests": dict(self.active.counts),
                    "pilot_total": dict(self.totals),
                },
            )
            self.active = None

    def _deny(self, model: bool, rule: str, resource: Resource | None = None) -> None:
        count("llm_wire_rejected" if model else "mcp_wire_rejected")
        self.stopped = True
        code = (
            ErrorCode.MODEL_BUDGET_EXCEEDED if model else ErrorCode.TOOL_BUDGET_EXCEEDED
        )
        task_id = _task_identity.get()
        record(
            "pilot_stop",
            code=code,
            rule=rule,
            resource=resource,
            budget=self.diagnostic_snapshot(task_id) if task_id else None,
        )
        raise AdapterError(code)

    def _current(self, *, model: bool = False, cleanup: bool = False) -> ActiveStep:
        active = self.active
        if (
            not active
            or active.task_id != _task_identity.get()
            or (
                not cleanup
                and (
                    self.stopped
                    or active.settled
                    or datetime.now(UTC) >= self.expires_at
                    or monotonic() >= active.deadline
                )
            )
        ):
            self._deny(model, "wire_task_or_lifecycle")
        assert active is not None
        return active

    def _charge(self, active: ActiveStep, **amounts: int) -> None:
        counts = Counter[Resource]()
        for resource in TOTAL:
            increment = amounts.get(resource, 0)
            if active.counts[resource] + increment > active.step.limits[resource]:
                self._deny("llm" in amounts, "step_budget", resource)
            if self.totals[resource] + increment > TOTAL[resource]:
                self._deny("llm" in amounts, "cumulative_budget", resource)
            counts[resource] = increment
        active.counts.update(counts)
        self.totals.update(counts)

    def grant_model(self, reserved: int) -> None:
        active = self._current(model=True)
        active.llm_grant = reserved

    async def model(self, request: httpx.Request) -> None:
        active = self._current(model=True)
        reserve, active.llm_grant = active.llm_grant, None
        if (
            reserve is None
            or reserve <= 0
            or request.method != "POST"
            or not request.url.path.endswith("/chat/completions")
        ):
            self._deny(True, "model_wire_grant")
        assert reserve is not None
        self._charge(active, llm=1, tokens=reserve)
        request.extensions["pilot_wire_started"] = monotonic()

    def grant_tool(self, name: str) -> None:
        self._current().tool_grant = name

    async def amap(self, request: httpx.Request) -> None:
        method = request.method
        tool = None
        if request.headers.get("last-event-id") is not None:
            self._deny(False, "mcp_resume")
        if method == "POST":
            try:
                body = json.loads(request.content)
                method = body["method"]
                params = body.get("params", {})
                if not isinstance(method, str) or not isinstance(params, dict):
                    raise ValueError
                if method == "tools/list" and params.get("cursor") is not None:
                    raise ValueError
                tool = params.get("name")
                if method in {"GET", "DELETE"}:
                    raise ValueError
            except (ValueError, KeyError, TypeError, AttributeError):
                self._deny(False, "mcp_request_shape_or_pagination")
        elif method not in {"GET", "DELETE"}:
            self._deny(False, "mcp_http_method")
        active = self._current(cleanup=method == "DELETE")
        if method == "tools/call":
            grant, active.tool_grant = active.tool_grant, None
            if not isinstance(tool, str) or tool not in SCHEMAS or grant != tool:
                self._deny(False, "mcp_wire_grant")
            self._charge(active, business=1, search=int(tool == SEARCH))
            request.extensions["pilot_wire_started"] = monotonic()
            request.extensions["pilot_wire_operation"] = tool
            return
        if (
            method not in _PROTOCOL
            or active.methods[method]
            or (method == "DELETE" and not active.methods["initialize"])
            or (
                method != "DELETE"
                and (
                    active.counts["protocol"] >= active.step.limits["protocol"] - 1
                    or self.totals["protocol"] >= TOTAL["protocol"] - 1
                )
            )
        ):
            self._deny(False, "mcp_protocol_policy")
        self._charge(active, protocol=1)
        active.methods[method] += 1
        request.extensions["pilot_wire_started"] = monotonic()
        request.extensions["pilot_wire_operation"] = method
