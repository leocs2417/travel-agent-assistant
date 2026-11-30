"""Event-loop-local budgets shared by the model and map adapters."""

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from time import monotonic
from zoneinfo import ZoneInfo


class ErrorCode(StrEnum):
    AUTH_ERROR = "AUTH_ERROR"
    INVALID_PARAMS = "INVALID_PARAMS"
    EMPTY_RESULT = "EMPTY_RESULT"
    INVALID_RESPONSE = "INVALID_RESPONSE"
    NETWORK_ERROR = "NETWORK_ERROR"
    TIMEOUT = "TIMEOUT"
    RATE_LIMITED = "RATE_LIMITED"
    QUOTA_EXCEEDED = "QUOTA_EXCEEDED"
    TOOL_BUDGET_EXCEEDED = "TOOL_BUDGET_EXCEEDED"
    MCP_PROTOCOL_ERROR = "MCP_PROTOCOL_ERROR"
    MCP_SESSION_EXPIRED = "MCP_SESSION_EXPIRED"
    MODEL_AUTH_ERROR = "MODEL_AUTH_ERROR"
    MODEL_INVALID_REQUEST = "MODEL_INVALID_REQUEST"
    MODEL_INVALID_RESPONSE = "MODEL_INVALID_RESPONSE"
    MODEL_NETWORK_ERROR = "MODEL_NETWORK_ERROR"
    MODEL_TIMEOUT = "MODEL_TIMEOUT"
    MODEL_RATE_LIMITED = "MODEL_RATE_LIMITED"
    MODEL_QUOTA_EXCEEDED = "MODEL_QUOTA_EXCEEDED"
    MODEL_BUDGET_EXCEEDED = "MODEL_BUDGET_EXCEEDED"
    MODEL_FORMAT_ERROR = "MODEL_FORMAT_ERROR"


@dataclass(frozen=True)
class VendorStatus:
    """Desensitized transport-failure context for error observation.

    Carries only the HTTP status, the vendor error code, and the vendor
    request association id. Never a message body, request payload, key,
    or user data.
    """

    http_status: int
    vendor_code: str | None
    request_id: str | None


class AdapterError(Exception):
    def __init__(self, code: ErrorCode, detail: VendorStatus | None = None) -> None:
        self.code = code
        self.detail = detail
        super().__init__(code.value)


@dataclass(frozen=True)
class CumulativeLimits:
    user_daily: int
    daily: int
    monthly: int

    def __post_init__(self) -> None:
        if min(self.user_daily, self.daily, self.monthly) < 1:
            raise ValueError("Cumulative limits must be positive")


class UsageLedger:
    """One per service per process. Transactions have no suspension points."""

    def __init__(
        self,
        limits: CumulativeLimits,
        error: ErrorCode,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self.limits = limits
        self.error = error
        self.clock = clock
        self._date = ""
        self._month = ""
        self.daily = 0
        self.monthly = 0
        self.by_user: dict[str, int] = {}

    def check(self, user_id: str) -> None:
        day = self.clock().astimezone(ZoneInfo("Asia/Shanghai")).date().isoformat()
        if day != self._date:
            self._date = day
            self.daily = 0
            self.by_user.clear()
        if day[:7] != self._month:
            self._month = day[:7]
            self.monthly = 0
        used = self.by_user.get(user_id, 0)
        if (
            used >= self.limits.user_daily
            or self.daily >= self.limits.daily
            or self.monthly >= self.limits.monthly
        ):
            raise AdapterError(self.error)

    def reserve(self, user_id: str) -> None:
        self.check(user_id)
        # At most one user entry per authorized call in the current day.
        self.daily += 1
        self.monthly += 1
        self.by_user[user_id] = self.by_user.get(user_id, 0) + 1


def remaining(deadline: float, timeout_error: ErrorCode) -> float:
    seconds = deadline - monotonic()
    if seconds <= 0:
        raise AdapterError(timeout_error)
    return seconds


async def backoff(deadline: float, delay: float, timeout_error: ErrorCode) -> None:
    if remaining(deadline, timeout_error) <= delay:
        raise AdapterError(timeout_error)
    await asyncio.sleep(delay)


def silence_sdk_payload_logs(*namespaces: str) -> None:
    """Keep third-party payload diagnostics out of the application's audit log."""
    for namespace in namespaces:
        logging.getLogger(namespace).setLevel(logging.CRITICAL + 1)
    for name, logger in logging.Logger.manager.loggerDict.copy().items():
        if isinstance(logger, logging.Logger) and any(
            name.startswith(f"{namespace}.") for namespace in namespaces
        ):
            logger.setLevel(logging.CRITICAL + 1)
