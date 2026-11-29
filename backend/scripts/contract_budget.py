"""Hard HTTP dispatch caps for the explicitly authorized Phase 4.3-B probe."""

import json
from collections import Counter
from dataclasses import dataclass, field

import httpx

from app.tool_resources import AdapterError, ErrorCode
from app.tools.mcp_client import SCHEMAS

MAP_LIMITS = {
    "initialize": 1,
    "tools/list": 1,
    "tools/call": 6,
    "notifications/initialized": 1,
    "GET": 1,
    "DELETE": 1,
}


@dataclass
class ContractBudget:
    model_limit: int = 3
    counts: Counter[str] = field(default_factory=Counter)
    blocked: Counter[str] = field(default_factory=Counter)
    map_tools: set[str] = field(default_factory=set)

    def _take(self, category: str, limit: int, code: ErrorCode) -> None:
        if self.counts[category] >= limit:
            self._reject(category, code)
        self.counts[category] += 1

    def _reject(self, category: str, code: ErrorCode) -> None:
        self.blocked[category] += 1
        raise AdapterError(code)

    async def model(self, request: httpx.Request) -> None:
        if request.method != "POST" or not request.url.path.endswith(
            "/chat/completions"
        ):
            self._reject("unexpected_model_request", ErrorCode.MODEL_INVALID_REQUEST)
        self._take("llm", min(3, self.model_limit), ErrorCode.MODEL_BUDGET_EXCEEDED)

    async def amap(self, request: httpx.Request) -> None:
        code = ErrorCode.TOOL_BUDGET_EXCEEDED
        if request.method in ("GET", "DELETE"):
            if request.headers.get("last-event-id") is not None:
                self._reject("resumption", code)
            self._take(request.method, MAP_LIMITS[request.method], code)
            return
        if request.method != "POST":
            self._reject("unexpected_method", code)
        try:
            body = json.loads(request.content)
            method = body["method"]
            parameters = body.get("params") or {}
            if not isinstance(method, str) or not isinstance(parameters, dict):
                raise ValueError
        except (ValueError, KeyError, TypeError, AttributeError):
            self._reject("invalid_rpc", code)
            raise AssertionError("unreachable") from None
        if method not in MAP_LIMITS or method in ("GET", "DELETE"):
            self._reject("unexpected_rpc", code)
        if method == "tools/list" and parameters.get("cursor") is not None:
            self._reject("pagination", code)
        if method == "tools/call":
            name = parameters.get("name")
            if (
                not isinstance(name, str)
                or name not in SCHEMAS
                or name in self.map_tools
            ):
                self._reject("duplicate_or_unknown_tool", code)
            else:
                self.map_tools.add(name)
        self._take(method, MAP_LIMITS[method], code)
