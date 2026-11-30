import asyncio
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from time import monotonic
from uuid import uuid4

import httpx
import pytest

from app.observation import Observation, current, llm_http_status, mcp_http_status
from app.pilot import TOTAL, PilotBudget
from app.tool_resources import AdapterError
from app.tools.mcp_client import DETAIL, SEARCH
from app.users import UserStore


@pytest.mark.asyncio
async def test_wire_grants_cleanup_and_retries() -> None:
    owner, task = uuid4(), uuid4()
    pilot = PilotBudget(owner, datetime.now(UTC) + timedelta(hours=1))
    with pytest.raises(ValueError):
        pilot.admit(task, uuid4(), "generate", True, monotonic() + 60)
    pilot.admit(task, owner, "generate", True, monotonic() + 60)
    sent: list[str] = []

    async def fake(request: httpx.Request) -> httpx.Response:
        sent.append(request.method)
        return httpx.Response(503)

    async def exercise() -> None:
        async with (
            httpx.AsyncClient(
                transport=httpx.MockTransport(fake),
                event_hooks={"request": [pilot.model], "response": [llm_http_status]},
            ) as llm,
            httpx.AsyncClient(
                transport=httpx.MockTransport(fake),
                event_hooks={"request": [pilot.amap], "response": [mcp_http_status]},
            ) as mcp,
        ):
            for method in ("initialize", "notifications/initialized", "tools/list"):
                await mcp.post("https://maps.invalid/mcp", json={"method": method})
            for _ in range(4):
                pilot.grant_tool(SEARCH)
                await mcp.post(
                    "https://maps.invalid/mcp",
                    json={"method": "tools/call", "params": {"name": SEARCH}},
                )
            pilot.grant_model(25_000)
            endpoint = "https://models.invalid/chat/completions"
            assert (await llm.post(endpoint)).status_code == 503
            with pytest.raises(AdapterError):
                await llm.post(endpoint)
            with pytest.raises(AdapterError):
                await mcp.post(
                    "https://maps.invalid/mcp", json={"method": "tools/list"}
                )
            await mcp.delete("https://maps.invalid/mcp")
            with pytest.raises(AdapterError):
                await mcp.delete("https://maps.invalid/mcp")

    context = pilot.task_context(task)
    obs = Observation(str(task))
    context.run(current.set, obs)
    await asyncio.create_task(exercise(), context=context)
    assert obs.counts["llm_http_error_status"] == 1
    assert obs.counts["mcp_http_error_status"] == 8
    assert obs.counts["llm_wire_rejected"] == 1
    assert obs.counts["mcp_wire_rejected"] == 2
    headers = [ev for ev in obs.events if ev["kind"] == "http_response_headers"]
    assert headers[-1]["operation"] == "DELETE"
    assert len(sent) == 9
    assert pilot.totals == {
        "llm": 1,
        "tokens": 25_000,
        "business": 4,
        "search": 4,
        "protocol": 4,
    }
    pilot.release(task)
    with pytest.raises(ValueError):
        pilot.admit(uuid4(), owner, "generate", True, monotonic() + 60)


@pytest.mark.asyncio
@pytest.mark.parametrize("boundary", ["tokens", "search", "pagination", "resume"])
async def test_rejects_outside_wire_limits(boundary: str) -> None:
    owner, task = uuid4(), uuid4()
    pilot = PilotBudget(owner, datetime.now(UTC) + timedelta(hours=1))
    pilot.admit(task, owner, "generate", True, monotonic() + 60)

    async def never(request: httpx.Request) -> httpx.Response:
        pytest.fail(f"Rejected {request.method} reached the HTTP transport")

    async def exercise() -> None:
        hook = pilot.model if boundary == "tokens" else pilot.amap
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(never), event_hooks={"request": [hook]}
        ) as client:
            with pytest.raises(AdapterError):
                if boundary == "tokens":
                    pilot.grant_model(200_001)
                    await client.post("https://models.invalid/chat/completions")
                elif boundary == "pagination":
                    await client.post(
                        "https://maps.invalid/mcp",
                        json={"method": "tools/list", "params": {"cursor": "more"}},
                    )
                elif boundary == "resume":
                    await client.get(
                        "https://maps.invalid/mcp", headers={"Last-Event-ID": "1"}
                    )
                else:
                    assert pilot.active is not None
                    pilot.active.counts["search"] = 4
                    pilot.grant_tool(SEARCH)
                    await client.post(
                        "https://maps.invalid/mcp",
                        json={"method": "tools/call", "params": {"name": SEARCH}},
                    )

    await asyncio.create_task(exercise(), context=pilot.task_context(task))
    assert not pilot.totals
    assert pilot.stopped


def test_spent_permit_is_not_reset_by_restart(tmp_path: Path) -> None:
    users = UserStore(tmp_path / "users.json")
    users.add("pilot-user", "test-password-only")
    permit = tmp_path / "permit.json"
    permit.write_text(
        json.dumps(
            {
                "account": "pilot-user",
                "expires_at": (datetime.now(UTC) + timedelta(hours=1)).isoformat(),
            }
        )
    )
    permit.chmod(0o600)
    assert PilotBudget.arm(permit, users).user_id == users.read().users[0].id
    assert permit.with_suffix(".json.spent").is_file()
    with pytest.raises(RuntimeError, match="already spent"):
        PilotBudget.arm(permit, users)


@pytest.mark.asyncio
async def test_all_steps_share_hard_totals() -> None:
    owner = uuid4()
    pilot = PilotBudget(owner, datetime.now(UTC) + timedelta(hours=1))
    actual = 0

    async def fake(_request: httpx.Request) -> httpx.Response:
        nonlocal actual
        actual += 1
        return httpx.Response(200)

    async def exercise() -> None:
        assert pilot.active is not None
        limits = pilot.active.step.limits
        async with (
            httpx.AsyncClient(
                transport=httpx.MockTransport(fake),
                event_hooks={"request": [pilot.model]},
            ) as llm,
            httpx.AsyncClient(
                transport=httpx.MockTransport(fake),
                event_hooks={"request": [pilot.amap]},
            ) as mcp,
        ):
            for _ in range(limits["llm"]):
                pilot.grant_model(limits["tokens"] // limits["llm"])
                await llm.post("https://models.invalid/chat/completions")
            if not limits["business"]:
                return
            for method in ("initialize", "notifications/initialized", "tools/list"):
                await mcp.post("https://maps.invalid/mcp", json={"method": method})
            await mcp.get("https://maps.invalid/mcp")
            for index in range(limits["business"]):
                tool = SEARCH if index < limits["search"] else DETAIL
                pilot.grant_tool(tool)
                await mcp.post(
                    "https://maps.invalid/mcp",
                    json={"method": "tools/call", "params": {"name": tool}},
                )
            await mcp.delete("https://maps.invalid/mcp")

    for index, kind in enumerate(("plan", "query", "modify", "modify")):
        task = uuid4()
        pilot.admit(
            task,
            owner,
            "generate" if index == 0 else "chat",
            index == 0,
            monotonic() + 60,
        )
        await asyncio.create_task(exercise(), context=pilot.task_context(task))
        assert pilot.matches_result(task, kind)
        pilot.settle(task, True)
        pilot.release(task)
    assert dict(pilot.totals) == TOTAL
    assert actual == 20 + 36 + 10
    with pytest.raises(ValueError):
        pilot.admit(uuid4(), owner, "chat", False, monotonic() + 60)


@pytest.mark.asyncio
async def test_query_step_token_budget_reports_rule_without_sending() -> None:
    owner, task = uuid4(), uuid4()
    pilot = PilotBudget(owner, datetime.now(UTC) + timedelta(hours=1))
    pilot.position = 1
    pilot.admit(task, owner, "chat", False, monotonic() + 60)
    observation = Observation(str(task))
    context = pilot.task_context(task)
    context.run(current.set, observation)

    def never(_request: httpx.Request) -> httpx.Response:
        pytest.fail("Over-budget request reached transport")

    async def attempt() -> None:
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(never), event_hooks={"request": [pilot.model]}
        ) as client:
            pilot.grant_model(36_001)
            with pytest.raises(AdapterError, match="MODEL_BUDGET_EXCEEDED"):
                await client.post("https://models.invalid/chat/completions")

    await asyncio.create_task(attempt(), context=context)
    (stop,) = observation.events
    assert (stop["rule"], stop["resource"], stop["code"]) == (
        "step_budget",
        "tokens",
        "MODEL_BUDGET_EXCEEDED",
    )
    snapshot = pilot.diagnostic_snapshot(task)
    assert stop["budget"] == snapshot and snapshot
    assert snapshot["step_http_counts"] == {}
    assert snapshot["step_remaining"] == {
        "llm": 2,
        "tokens": 36_000,
        "business": 0,
        "search": 0,
        "protocol": 0,
    }
    assert pilot.stopped
