"""Allowlisted MCP transport, with one lazily opened SDK session per task."""

import asyncio
import json
import logging
import re
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass
from typing import Protocol

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.exceptions import McpError
from mcp.types import CallToolResult, ListToolsResult

from app.observation import mcp_http_status
from app.tool_resources import AdapterError, ErrorCode, silence_sdk_payload_logs
from app.tool_settings import ToolSettings

log = logging.getLogger(__name__)
ENDPOINT = "https://mcp.amap.com/mcp"
SEARCH = "maps_text_search"
DETAIL = "maps_search_detail"
WALK = "maps_direction_walking"
DRIVE = "maps_direction_driving"
TRANSIT = "maps_direction_transit_integrated"
WEATHER = "maps_weather"

SCHEMAS: dict[str, tuple[dict[str, str], frozenset[str]]] = {
    SEARCH: (
        {"keywords": "string", "city": "string", "citylimit": "boolean"},
        frozenset({"keywords"}),
    ),
    DETAIL: ({"id": "string"}, frozenset({"id"})),
    WALK: (
        {"origin": "string", "destination": "string"},
        frozenset({"origin", "destination"}),
    ),
    DRIVE: (
        {"origin": "string", "destination": "string"},
        frozenset({"origin", "destination"}),
    ),
    TRANSIT: (
        {
            "origin": "string",
            "destination": "string",
            "city": "string",
            "cityd": "string",
        },
        frozenset({"origin", "destination", "city", "cityd"}),
    ),
    WEATHER: ({"city": "string"}, frozenset({"city"})),
}

RECONNECT = {ErrorCode.NETWORK_ERROR, ErrorCode.TIMEOUT, ErrorCode.MCP_SESSION_EXPIRED}

PROVIDER_CODES = {
    ErrorCode.AUTH_ERROR: {
        "10001",
        "10005",
        "10006",
        "10007",
        "10008",
        "10009",
        "10012",
        "10013",
        "INVALID_USER_KEY",
        "USERKEY_PLAT_NOMATCH",
        "INVALID_USER_IP",
        "INVALID_USER_DOMAIN",
        "INVALID_USER_SIGNATURE",
        "INVALID_USER_SCODE",
        "INSUFFICIENT_PRIVILEGES",
        "USER_KEY_RECYCLED",
    },
    ErrorCode.INVALID_PARAMS: {
        "20000",
        "20001",
        "20002",
        "MISSING_REQUIRED_PARAMS",
        "INVALID_PARAMS",
        "ILLEGAL_REQUEST",
    },
    ErrorCode.QUOTA_EXCEEDED: {
        "10003",
        "DAILY_QUERY_OVER_LIMIT",
        "MONTHLY_QUERY_OVER_LIMIT",
        "USER_DAILY_QUERY_OVER_LIMIT",
        "API_DAILY_QUERY_OVER_LIMIT",
    },
    ErrorCode.RATE_LIMITED: {
        "10004",
        "10014",
        "10019",
        "10020",
        "10021",
        "ACCESS_TOO_FREQUENT",
        "CQPS_HAS_EXCEEDED_THE_LIMIT",
        "CKQPS_HAS_EXCEEDED_THE_LIMIT",
        "CUQPS_HAS_EXCEEDED_THE_LIMIT",
        "QPS_HAS_EXCEEDED_THE_LIMIT",
    },
}


def provider_error(*values: object) -> ErrorCode:
    symbols = {
        token
        for value in values
        if isinstance(value, str | int)
        for token in re.findall(r"[A-Z0-9_]+", str(value).upper())
    }
    for code, aliases in PROVIDER_CODES.items():
        if symbols & aliases:
            return code
    return ErrorCode.INVALID_RESPONSE


def classify(error: Exception) -> ErrorCode:
    if isinstance(error, ExceptionGroup):
        for exception in error.exceptions:
            code = classify(exception)
            if code != ErrorCode.MCP_PROTOCOL_ERROR:
                return code
        return ErrorCode.MCP_PROTOCOL_ERROR
    if isinstance(error, AdapterError):
        return error.code
    if isinstance(error, httpx.HTTPStatusError):
        status = error.response.status_code
        if status in (401, 403):
            return ErrorCode.AUTH_ERROR
        if status == 429:
            return ErrorCode.RATE_LIMITED
        if status == 402:
            return ErrorCode.QUOTA_EXCEEDED
        if status in (400, 422):
            return ErrorCode.INVALID_PARAMS
        if status in (408, 504):
            return ErrorCode.TIMEOUT
        if status in (502, 503):
            return ErrorCode.NETWORK_ERROR
        return ErrorCode.MCP_PROTOCOL_ERROR
    if isinstance(error, (TimeoutError, httpx.TimeoutException)):
        return ErrorCode.TIMEOUT
    if isinstance(error, (httpx.TransportError, OSError)):
        return ErrorCode.NETWORK_ERROR
    if isinstance(error, McpError):
        if error.error.code == -32602:
            return ErrorCode.INVALID_PARAMS
        if error.error.code == 404:
            return ErrorCode.MCP_SESSION_EXPIRED
        return ErrorCode.MCP_PROTOCOL_ERROR
    return ErrorCode.MCP_PROTOCOL_ERROR


def validate_arguments(name: str, arguments: dict[str, object]) -> None:
    spec = SCHEMAS.get(name)
    if spec is None:
        raise AdapterError(ErrorCode.INVALID_PARAMS)
    fields, required = spec
    if not required <= arguments.keys() or not arguments.keys() <= fields.keys():
        raise AdapterError(ErrorCode.INVALID_PARAMS)
    for field, value in arguments.items():
        if fields[field] == "string" and (
            not isinstance(value, str) or not value.strip() or len(value) > 256
        ):
            raise AdapterError(ErrorCode.INVALID_PARAMS)
        if fields[field] == "boolean" and not isinstance(value, bool):
            raise AdapterError(ErrorCode.INVALID_PARAMS)


def decode(result: CallToolResult) -> dict[str, object]:
    fragments = [piece.text for piece in result.content if piece.type == "text"]
    raw: object = result.structuredContent
    details = (raw.get("info"), raw.get("infocode")) if isinstance(raw, dict) else ()
    if result.isError:
        raise AdapterError(provider_error(*fragments, *details))
    if raw is None:
        if len(fragments) != 1:
            raise AdapterError(ErrorCode.INVALID_RESPONSE)
        try:
            raw = json.loads(fragments[0])
        except (json.JSONDecodeError, RecursionError):
            raise AdapterError(provider_error(fragments[0])) from None
    if not isinstance(raw, dict):
        raise AdapterError(ErrorCode.INVALID_RESPONSE)
    if "status" in raw and raw["status"] not in ("1", 1, "OK", "ok"):
        raise AdapterError(provider_error(raw.get("info"), raw.get("infocode")))
    return raw


class Session(Protocol):
    async def initialize(self) -> object: ...

    async def list_tools(self, cursor: str | None) -> ListToolsResult: ...

    async def call_tool(
        self, name: str, arguments: dict[str, object]
    ) -> CallToolResult: ...


SessionFactory = Callable[[], AbstractAsyncContextManager[Session]]


@asynccontextmanager
async def real_session(
    config: ToolSettings,
    before_send: Callable[[httpx.Request], Awaitable[None]] | None = None,
) -> AsyncIterator[Session]:
    if not config.real_mcp_enabled or config.amap_web_service_key is None:
        raise ValueError("Real MCP transport is disabled")
    silence_sdk_payload_logs("mcp", "httpx", "httpcore")
    key = config.amap_web_service_key.get_secret_value()

    async def authorize(request: httpx.Request) -> None:
        url = request.url
        if (url.scheme, url.host, url.port, url.path) != (
            "https",
            "mcp.amap.com",
            None,
            "/mcp",
        ):
            raise AdapterError(ErrorCode.MCP_PROTOCOL_ERROR)
        if before_send is not None:
            await before_send(request)
        request.url = url.copy_set_param("key", key)

    async with (
        httpx.AsyncClient(
            event_hooks={"request": [authorize], "response": [mcp_http_status]},
            trust_env=False,
            follow_redirects=False,
            timeout=config.mcp_timeout_seconds,
        ) as http_client,
        streamable_http_client(ENDPOINT, http_client=http_client) as streams,
    ):
        async with ClientSession(streams[0], streams[1]) as session:
            yield session


@dataclass
class ProtocolStats:
    initializations: int = 0
    tool_list_requests: int = 0


@dataclass
class _Request:
    name: str
    args: dict[str, object]
    timeout: Callable[[], float]
    before_send: Callable[[], Awaitable[None]]
    result: asyncio.Future[dict[str, object]]


class TaskMcpClient:
    """The worker owns SDK cancel scopes from first open through final teardown."""

    def __init__(self, factory: SessionFactory) -> None:
        self.factory = factory
        self.stats = ProtocolStats()
        self._queue: asyncio.Queue[_Request | None] = asyncio.Queue(maxsize=1)
        self._worker: asyncio.Task[None] | None = None

    async def call(
        self,
        name: str,
        args: dict[str, object],
        timeout: Callable[[], float],
        before_send: Callable[[], Awaitable[None]],
    ) -> dict[str, object]:
        validate_arguments(name, args)
        future: asyncio.Future[dict[str, object]] = (
            asyncio.get_running_loop().create_future()
        )
        request = _Request(name, args, timeout, before_send, future)
        if self._worker is None or self._worker.done():
            self._worker = asyncio.create_task(self._serve(request))
        else:
            self._queue.put_nowait(request)
        try:
            worker = self._worker
            assert worker is not None
            await asyncio.wait((future, worker), return_when=asyncio.FIRST_COMPLETED)
            if not future.done():
                await self.close()
                raise AdapterError(ErrorCode.MCP_SESSION_EXPIRED)
            return future.result()
        except asyncio.CancelledError:
            future.cancel()
            await self.close()
            raise

    async def _serve(self, request: _Request) -> None:
        current = request
        try:
            async with self.factory() as session:
                async with asyncio.timeout(current.timeout()):
                    await self._initialize(session)
                while True:
                    try:
                        await current.before_send()
                        async with asyncio.timeout(current.timeout()):
                            value = decode(
                                await session.call_tool(current.name, current.args)
                            )
                    except (
                        AdapterError,
                        McpError,
                        TimeoutError,
                        httpx.HTTPError,
                        OSError,
                    ) as error:
                        code = classify(error)
                        if code in RECONNECT:
                            # Release the old session before retrying.
                            raise AdapterError(code) from None
                        if not current.result.done():
                            current.result.set_exception(AdapterError(code))
                    else:
                        if not current.result.done():
                            current.result.set_result(value)
                    next_request = await self._queue.get()
                    if next_request is None:
                        return
                    current = next_request
        except Exception as error:
            if not current.result.done():
                current.result.set_exception(AdapterError(classify(error)))
        except asyncio.CancelledError:
            if not current.result.done():
                current.result.cancel()
            raise

    async def _initialize(self, session: Session) -> None:
        self.stats.initializations += 1
        await session.initialize()
        cursor = None
        observed: set[str] = set()
        cursors: set[str] = set()
        for _ in range(8):
            self.stats.tool_list_requests += 1
            result = await session.list_tools(cursor)
            for tool in result.tools:
                if tool.name not in SCHEMAS:
                    continue
                fields, required = SCHEMAS[tool.name]
                schema = tool.inputSchema
                props = schema.get("properties")
                actual_required = schema.get("required", [])
                if (
                    tool.name in observed
                    or schema.get("type") != "object"
                    or not isinstance(props, dict)
                    or props.keys() != fields.keys()
                    or any(
                        not isinstance(props[k], dict) or props[k].get("type") != t
                        for k, t in fields.items()
                    )
                    or not isinstance(actual_required, list)
                    or any(not isinstance(x, str) for x in actual_required)
                    or frozenset(actual_required) != required
                ):
                    raise AdapterError(ErrorCode.MCP_PROTOCOL_ERROR)
                observed.add(tool.name)
            cursor = result.nextCursor
            if cursor is None:
                if observed != SCHEMAS.keys():
                    raise AdapterError(ErrorCode.MCP_PROTOCOL_ERROR)
                return
            if cursor in cursors:
                break
            cursors.add(cursor)
        raise AdapterError(ErrorCode.MCP_PROTOCOL_ERROR)

    async def close(self, grace: float = 0) -> None:
        worker, self._worker = self._worker, None
        while not self._queue.empty():
            queued = self._queue.get_nowait()
            if queued is not None:
                queued.result.cancel()
        try:
            if worker is not None and not worker.done():
                if grace > 0:
                    self._queue.put_nowait(None)
                    try:
                        async with asyncio.timeout(grace):
                            await worker
                    except TimeoutError:
                        pass
                else:
                    worker.cancel()
                    await asyncio.gather(worker, return_exceptions=True)
        finally:
            while not self._queue.empty():
                self._queue.get_nowait()
