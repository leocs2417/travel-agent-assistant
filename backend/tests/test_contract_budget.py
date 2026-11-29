import httpx
import pytest

from app.tool_resources import AdapterError
from app.tools.mcp_client import SCHEMAS
from scripts.contract_budget import ContractBudget

URL = "https://example.invalid"


@pytest.mark.asyncio
async def test_mcp_guard_caps_sdk_requests_before_transport() -> None:
    guard = ContractBudget()
    reached: list[str] = []

    def send(request: httpx.Request) -> httpx.Response:
        reached.append(request.method)
        return httpx.Response(200)

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(send), event_hooks={"request": [guard.amap]}
    ) as client:
        for method in ("initialize", "tools/list", "notifications/initialized"):
            await client.post(URL, json={"method": method})
            with pytest.raises(AdapterError):
                await client.post(URL, json={"method": method})
        with pytest.raises(AdapterError):
            await client.post(
                URL, json={"method": "tools/list", "params": {"cursor": "x"}}
            )
        for name in SCHEMAS:
            await client.post(
                URL, json={"method": "tools/call", "params": {"name": name}}
            )
        with pytest.raises(AdapterError):
            await client.post(
                URL,
                json={"method": "tools/call", "params": {"name": next(iter(SCHEMAS))}},
            )
        await client.get(URL)
        with pytest.raises(AdapterError):
            await client.get(URL)
        with pytest.raises(AdapterError):
            await client.get(URL, headers={"Last-Event-ID": "old"})
        await client.delete(URL)
        with pytest.raises(AdapterError):
            await client.delete(URL)
    assert len(reached) == sum(guard.counts.values()) == 11
    assert guard.counts["tools/call"] == 6
    assert guard.blocked["pagination"] == guard.blocked["resumption"] == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("configured", [2, 3, 10])
async def test_llm_wire_cap_never_expands_configured_budget(configured: int) -> None:
    guard = ContractBudget(model_limit=configured)
    hits = 0

    def send(request: httpx.Request) -> httpx.Response:
        nonlocal hits
        hits += 1
        return httpx.Response(200)

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(send), event_hooks={"request": [guard.model]}
    ) as client:
        for _ in range(min(configured, 3)):
            await client.post(URL + "/chat/completions")
        with pytest.raises(AdapterError, match="MODEL_BUDGET_EXCEEDED"):
            await client.post(URL + "/chat/completions")
    assert hits == min(configured, 3)
