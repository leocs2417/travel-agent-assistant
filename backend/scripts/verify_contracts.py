"""Explicit Phase 4.3-B live probe. No network access without operator flags."""

import argparse
import asyncio
import json
from collections.abc import Awaitable, Callable
from dataclasses import asdict
from pathlib import Path
from time import monotonic
from typing import Literal

from openai.types.chat import ChatCompletionMessageParam
from pydantic import BaseModel, ConfigDict, ValidationError

from app.llm.client import ModelClient, ModelTask
from app.tool_resources import AdapterError, ErrorCode
from app.tool_settings import ToolSettings
from app.tools.executor import ToolExecutor
from app.tools.models import POI, Coordinate, Mode
from scripts.contract_budget import ContractBudget


class Details(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    label: str


class SyntheticResult(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    quantity: int
    color: Literal["red", "blue"]
    details: Details


STOP = {
    ErrorCode.MODEL_AUTH_ERROR,
    ErrorCode.MODEL_QUOTA_EXCEEDED,
    ErrorCode.MODEL_BUDGET_EXCEEDED,
    ErrorCode.AUTH_ERROR,
    ErrorCode.QUOTA_EXCEEDED,
    ErrorCode.TOOL_BUDGET_EXCEEDED,
    ErrorCode.MCP_SESSION_EXPIRED,
    ErrorCode.NETWORK_ERROR,
    ErrorCode.MCP_PROTOCOL_ERROR,
    ErrorCode.TIMEOUT,
}


def capped(configured: int | None, maximum: int) -> int | None:
    return min(configured, maximum) if configured is not None else None


async def check(
    test_id: str,
    operation: Callable[[], Awaitable[object]],
) -> tuple[dict[str, object], ErrorCode | None]:
    started = monotonic()
    try:
        await operation()
    except AdapterError as exc:
        return {
            "id": test_id,
            "status": "FAIL",
            "error": exc.code,
            "elapsed_seconds": monotonic() - started,
        }, exc.code
    return {
        "id": test_id,
        "status": "PASS",
        "elapsed_seconds": monotonic() - started,
    }, None


def not_run(prefix: str, length: int, reason: str) -> dict[str, object]:
    return {
        "results": [
            {"id": f"{prefix}{i:02}", "status": "NOT_RUN", "reason": reason}
            for i in range(1, length + 1)
        ]
    }


async def llm() -> dict[str, object]:
    try:
        base = ToolSettings()
        settings = ToolSettings.model_validate(
            base.model_dump()
            | {
                "real_llm_enabled": True,
                "real_mcp_enabled": False,
                "llm_retries": 0,
                "llm_format_repairs": 0,
                "llm_native_schema_verified": False,
                "llm_task_calls": capped(base.llm_task_calls, 3),
            }
        )
        assert settings.llm_task_calls and settings.llm_timeout_seconds
        guard = ContractBudget(model_limit=settings.llm_task_calls)
        client, limits, transport = ModelClient.real(settings, guard.model)
    except (ValidationError, ValueError):
        return not_run("L", 3, "Model configuration incomplete or invalid")
    task = ModelTask("phase43b", monotonic() + settings.llm_timeout_seconds * 3, limits)
    simple: list[ChatCompletionMessageParam] = [
        {"role": "user", "content": "Say hello in one short sentence."}
    ]
    structured: list[ChatCompletionMessageParam] = [
        {
            "role": "user",
            "content": (
                'Return quantity 2, color red and details with label "synthetic".'
            ),
        }
    ]
    results: list[dict[str, object]] = []
    blocked = False
    try:
        for index in range(1, 4):
            label = f"L{index:02}"
            if blocked or guard.counts["llm"] >= guard.model_limit:
                results.append(
                    {
                        "id": label,
                        "status": "NOT_RUN",
                        "reason": "Stopped after service error or budget cap",
                    }
                )
                continue
            client.native_schema = index == 2
            before = task.charged_tokens
            before_http = guard.counts["llm"]
            before_attempts = len(task.attempts)

            async def operation() -> object:
                if index == 1:
                    return await client.text(task, simple)
                return await client.structured(task, structured, SyntheticResult)

            result, error = await check(label, operation)
            result["tokens_charged_before"] = before
            result["tokens_charged_after"] = task.charged_tokens
            result["http_dispatches"] = guard.counts["llm"] - before_http
            result["attempts"] = [
                asdict(item) for item in task.attempts[before_attempts:]
            ]
            if (
                error == ErrorCode.MODEL_BUDGET_EXCEEDED
                and not result["http_dispatches"]
            ):
                result["status"] = "NOT_RUN"
            results.append(result)
            blocked = error in STOP
    finally:
        await transport.aclose()
    return {
        "results": results,
        "model": client.model,
        "counts": dict(guard.counts),
        "blocked_requests": dict(guard.blocked),
        "task_token_limit": limits.tokens,
    }


def dalian_points() -> tuple[POI, POI]:
    root = Path(__file__).resolve().parents[2]
    evidence = root / "poc/results/raw/configured-20261128-223757-427353/points.json"
    rows = json.loads(evidence.read_text())

    def from_sample(name: str) -> POI:
        row = next(
            item
            for item in rows
            if item.get("name") == name and item.get("city") == "大连市"
        )
        longitude, latitude = map(float, row["location"].split(","))
        return POI(
            id=row["id"],
            name=row["name"],
            address=row["address"],
            city=row["city"],
            coordinate=Coordinate(longitude=longitude, latitude=latitude),
        )

    return from_sample("星海广场"), from_sample("大连老虎滩海洋公园")


async def amap() -> dict[str, object]:
    try:
        base = ToolSettings()
        settings = ToolSettings.model_validate(
            base.model_dump()
            | {
                "real_mcp_enabled": True,
                "real_llm_enabled": False,
                "mcp_retries": 0,
                "mcp_plan_calls": min(base.mcp_plan_calls, 6),
            }
        )
        origin, destination = dalian_points()
    except (ValidationError, ValueError, OSError, KeyError, StopIteration):
        return not_run(
            "M", 6, "MCP configuration or locally verified POI samples unavailable"
        )
    guard = ContractBudget()
    executor = ToolExecutor.real(settings, guard.amap)
    results: list[dict[str, object]] = []
    blocked = False
    async with executor.task("phase43b", "plan", monotonic() + 180) as tools:

        def route(mode: Mode) -> Callable[[], Awaitable[object]]:
            return lambda: tools.get_route(origin, destination, mode)

        operations: list[Callable[[], Awaitable[object]]] = [
            lambda: tools.search_pois("星海广场", "大连"),
            lambda: tools.get_poi_detail(origin.id, "大连"),
            route("walking"),
            route("transit"),
            route("driving"),
            lambda: tools.get_weather("大连"),
        ]
        for index, operation in enumerate(operations, 1):
            label = f"M{index:02}"
            if blocked or guard.counts["tools/call"] >= settings.mcp_plan_calls:
                results.append(
                    {
                        "id": label,
                        "status": "NOT_RUN",
                        "reason": "Stopped after service error or budget cap",
                    }
                )
                continue
            before = guard.counts["tools/call"]
            result, error = await check(label, operation)
            result["http_dispatches"] = guard.counts["tools/call"] - before
            results.append(result)
            blocked = (
                error in STOP
                or bool(guard.blocked["pagination"])
                or bool(guard.blocked["initialize"])
            )
    return {
        "results": results,
        "counts": dict(guard.counts),
        "blocked_requests": dict(guard.blocked),
        "budget": settings.mcp_plan_calls,
        "tool_stats": asdict(tools.stats),
        "protocol_stats": asdict(tools.protocol_stats),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("service", choices=("llm", "amap"))
    parser.add_argument("--quota-confirmed", action="store_true")
    parser.add_argument("--local-processing-permitted", action="store_true")
    args = parser.parse_args()
    if not args.quota_confirmed or (
        args.service == "amap" and not args.local_processing_permitted
    ):
        parser.error("Confirm service quota and, for Amap, local processing permission")
    print(
        json.dumps(
            asyncio.run(llm() if args.service == "llm" else amap()), ensure_ascii=False
        )
    )


if __name__ == "__main__":
    main()
