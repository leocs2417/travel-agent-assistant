"""Shared map governance and the only business entry point to MCP."""

import asyncio
import json
import logging
import math
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from copy import deepcopy
from dataclasses import dataclass
from time import monotonic
from typing import Literal, cast

import httpx

from app.observation import count, record
from app.tool_resources import AdapterError, ErrorCode, UsageLedger, backoff, remaining
from app.tool_settings import ToolSettings
from app.tools.mcp_client import (
    DETAIL,
    DRIVE,
    RECONNECT,
    SEARCH,
    TRANSIT,
    WALK,
    WEATHER,
    ProtocolStats,
    SessionFactory,
    TaskMcpClient,
    real_session,
    validate_arguments,
)
from app.tools.models import (
    POI,
    Mode,
    POICandidate,
    RouteResult,
    WeatherForecast,
    candidates,
    city_argument,
    forecast,
    poi,
    route_result,
    same_city,
)

log = logging.getLogger(__name__)
RETRYABLE = RECONNECT | {ErrorCode.RATE_LIMITED}
ROUTES = {"walking": WALK, "transit": TRANSIT, "driving": DRIVE}
QUOTA_GROUPS = {
    SEARCH: "search",
    DETAIL: "search",
    WALK: "routing",
    TRANSIT: "routing",
    DRIVE: "routing",
    WEATHER: "weather",
}


@dataclass(frozen=True)
class ToolLimits:
    plan_calls: int = 80
    revision_calls: int = 20
    search_calls: int = 8
    timeout: float = 15
    concurrency: int = 2
    retries: int = 1
    qps: float = 1

    def __post_init__(self) -> None:
        if (
            min(
                self.plan_calls,
                self.revision_calls,
                self.search_calls,
                self.concurrency,
            )
            < 1
            or not math.isfinite(self.timeout)
            or self.timeout <= 0
            or not math.isfinite(self.qps)
            or self.qps <= 0
            or self.retries not in (0, 1)
        ):
            raise ValueError("Invalid map tool limits")


@dataclass
class ToolStats:
    business_calls: int = 0
    keyword_searches: int = 0
    cache_hits: int = 0


class ToolExecutor:
    """Construct once per application/event loop, then create isolated task views."""

    def __init__(
        self,
        factory: SessionFactory,
        limits: ToolLimits,
        ledger: UsageLedger,
        grant_wire: Callable[[str], None] | None = None,
    ) -> None:
        self.factory = factory
        self.limits = limits
        self.ledger = ledger
        self.grant_wire = grant_wire
        self._slots = asyncio.Semaphore(limits.concurrency)
        self._rate_lock = asyncio.Lock()
        self._next_send = 0.0

    @classmethod
    def real(
        cls,
        settings: ToolSettings,
        before_send: Callable[[httpx.Request], Awaitable[None]] | None = None,
        grant_wire: Callable[[str], None] | None = None,
    ) -> "ToolExecutor":
        if not settings.real_mcp_enabled or settings.mcp_qps is None:
            raise ValueError("Real MCP transport is disabled")
        return cls(
            lambda: real_session(settings, before_send),
            ToolLimits(
                settings.mcp_plan_calls,
                settings.mcp_revision_calls,
                settings.mcp_search_calls,
                settings.mcp_timeout_seconds,
                settings.mcp_concurrency,
                settings.mcp_retries,
                settings.mcp_qps,
            ),
            UsageLedger(settings.mcp_limits(), ErrorCode.TOOL_BUDGET_EXCEEDED),
            grant_wire,
        )

    @asynccontextmanager
    async def task(
        self,
        user_id: str,
        kind: Literal["plan", "revision"],
        deadline: float,
    ) -> AsyncIterator["DomainTools"]:
        if not user_id or not math.isfinite(deadline):
            raise ValueError("Task requires an authenticated owner and finite deadline")
        tools = DomainTools(self, user_id, kind, deadline)
        try:
            yield tools
        finally:
            await tools.close()

    async def _pace(self, deadline: float) -> None:
        async with self._rate_lock:
            delay = self._next_send - monotonic()
            if delay > 0:
                await backoff(deadline, delay, ErrorCode.TIMEOUT)
            remaining(deadline, ErrorCode.TIMEOUT)
            self._next_send = monotonic() + 1 / self.limits.qps


class DomainTools:
    def __init__(
        self,
        executor: ToolExecutor,
        user_id: str,
        kind: Literal["plan", "revision"],
        deadline: float,
    ) -> None:
        self._executor = executor
        self._user_id = user_id
        self._deadline = deadline
        self._budget = (
            executor.limits.plan_calls
            if kind == "plan"
            else executor.limits.revision_calls
        )
        self._mcp = TaskMcpClient(executor.factory)
        self.stats = ToolStats()
        self._lock = asyncio.Lock()
        self._cache: dict[str, object] = {}
        self._closed = False
        self._blocked: dict[str, ErrorCode] = {}

    @property
    def remaining_calls(self) -> int:
        return self._budget - self.stats.business_calls

    @property
    def remaining_searches(self) -> int:
        return self._executor.limits.search_calls - self.stats.keyword_searches

    @property
    def protocol_stats(self) -> ProtocolStats:
        return self._mcp.stats

    async def close(self) -> None:
        self._closed = True
        self._cache.clear()
        await self._mcp.close(grace=max(0, min(self._deadline - monotonic(), 1)))

    async def search_pois(self, keywords: str, city: str) -> list[POICandidate]:
        return await self._invoke(
            SEARCH,
            {
                "keywords": keywords.strip(),
                "city": city_argument(city),
                "citylimit": True,
            },
            candidates,
        )

    async def get_poi_detail(self, poi_id: str, city: str) -> POI:
        identity, target = poi_id.strip(), city_argument(city)
        return await self._invoke(
            DETAIL,
            {"id": identity},
            lambda data: poi(data, identity, target),
            context=target,
        )

    async def get_route(self, origin: POI, destination: POI, mode: Mode) -> RouteResult:
        if mode not in ROUTES or not same_city(origin.city, destination.city):
            raise AdapterError(ErrorCode.INVALID_PARAMS)
        arguments: dict[str, object] = {
            "origin": origin.coordinate.as_argument(),
            "destination": destination.coordinate.as_argument(),
        }
        if mode == "transit":
            arguments.update(city=origin.city, cityd=origin.city)
        return await self._invoke(
            ROUTES[mode],
            arguments,
            lambda data: route_result(data, origin, destination, mode),
            context=(origin.id, destination.id),
        )

    async def get_weather(self, city: str) -> WeatherForecast:
        target = city_argument(city)
        return await self._invoke(
            WEATHER, {"city": target}, lambda data: forecast(data, target)
        )

    def _check_task_budget(self, name: str) -> None:
        if (
            self.stats.business_calls >= self._budget
            or name == SEARCH
            and self.stats.keyword_searches >= self._executor.limits.search_calls
        ):
            raise AdapterError(ErrorCode.TOOL_BUDGET_EXCEEDED)

    async def _reserve(self, name: str) -> None:
        self._check_task_budget(name)
        started = monotonic()
        try:
            await self._executor._pace(self._deadline)
        finally:
            record("mcp_qps_wait", tool=name, elapsed_seconds=monotonic() - started)
        self._executor.ledger.reserve(self._user_id)
        self.stats.business_calls += 1
        if name == SEARCH:
            self.stats.keyword_searches += 1
        if self._executor.grant_wire is not None:
            self._executor.grant_wire(name)

    async def _invoke[T](
        self,
        name: str,
        args: dict[str, object],
        parse: Callable[[dict[str, object]], T],
        *,
        context: object = None,
    ) -> T:
        validate_arguments(name, args)
        key = json.dumps([name, args, context], sort_keys=True)
        try:
            async with (
                asyncio.timeout(remaining(self._deadline, ErrorCode.TIMEOUT)),
                self._lock,
            ):
                if self._closed:
                    raise RuntimeError("Tool task is closed")
                if key in self._cache:
                    self.stats.cache_hits += 1
                    count("mcp_cache_hits")
                    return deepcopy(cast(T, self._cache[key]))
                group = QUOTA_GROUPS[name]
                blocked = self._blocked.get("all") or self._blocked.get(group)
                if blocked:
                    raise AdapterError(blocked)
                for attempt in range(self._executor.limits.retries + 1):
                    self._check_task_budget(name)
                    self._executor.ledger.check(self._user_id)
                    if (
                        self.protocol_stats.initializations
                        >= self._budget + self._executor.limits.retries + 1
                    ):
                        raise AdapterError(ErrorCode.TOOL_BUDGET_EXCEEDED)
                    started = monotonic()
                    error: ErrorCode | None = None
                    dispatched = self.stats.business_calls
                    succeeded = False
                    try:
                        async with self._executor._slots:
                            record(
                                "mcp_concurrency_wait",
                                tool=name,
                                elapsed_seconds=monotonic() - started,
                            )
                            raw = await self._mcp.call(
                                name,
                                args,
                                lambda: min(
                                    self._executor.limits.timeout,
                                    remaining(self._deadline, ErrorCode.TIMEOUT),
                                ),
                                lambda: self._reserve(name),
                            )
                        result = parse(raw)
                        self._cache[key] = deepcopy(result)
                        succeeded = True
                        return result
                    except AdapterError as exc:
                        error = exc.code
                        if error == ErrorCode.AUTH_ERROR:
                            self._blocked["all"] = error
                        elif error == ErrorCode.QUOTA_EXCEEDED:
                            self._blocked[group] = error
                        if (
                            error not in RETRYABLE
                            or attempt == self._executor.limits.retries
                        ):
                            raise
                    finally:
                        count("mcp_application_attempts")
                        if not succeeded:
                            count("mcp_application_failures")
                        record(
                            "mcp_attempt",
                            tool=name,
                            elapsed_seconds=monotonic() - started,
                            success=succeeded,
                            error=error,
                            dispatched=self.stats.business_calls != dispatched,
                        )
                        log.info(
                            "map tool invocation",
                            extra={
                                "tool_name": name,
                                "elapsed_seconds": monotonic() - started,
                                "success": succeeded,
                                "error_category": error,
                                "dispatched": self.stats.business_calls != dispatched,
                            },
                        )
                    await backoff(self._deadline, 0.05, ErrorCode.TIMEOUT)
        except AdapterError as exc:
            if exc.code == ErrorCode.TOOL_BUDGET_EXCEEDED:
                count("mcp_budget_rejected")
            raise
        except TimeoutError:
            raise AdapterError(ErrorCode.TIMEOUT) from None
        raise AssertionError("unreachable")
