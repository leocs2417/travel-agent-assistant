from datetime import UTC, datetime

import pytest
from pydantic_settings import SettingsConfigDict

from app.tool_resources import AdapterError, CumulativeLimits, ErrorCode, UsageLedger
from app.tool_settings import ToolSettings


def test_daily_user_system_and_monthly_budgets() -> None:
    now = datetime(2026, 11, 28, 15, tzinfo=UTC)
    ledger = UsageLedger(
        CumulativeLimits(1, 2, 3), ErrorCode.TOOL_BUDGET_EXCEEDED, lambda: now
    )
    ledger.reserve("a")
    with pytest.raises(AdapterError, match="TOOL_BUDGET_EXCEEDED"):
        ledger.reserve("a")
    ledger.reserve("b")
    with pytest.raises(AdapterError, match="TOOL_BUDGET_EXCEEDED"):
        ledger.reserve("c")
    now = datetime(2026, 11, 28, 16, tzinfo=UTC)
    ledger.reserve("a")
    assert ledger.by_user == {"a": 1}
    with pytest.raises(AdapterError):
        ledger.reserve("b")
    now = datetime(2026, 11, 30, 16, tzinfo=UTC)
    ledger.reserve("a")
    assert ledger.monthly == 1


class UnconfiguredTools(ToolSettings):
    model_config = SettingsConfigDict(env_file=None, env_prefix="PHASE43_TEST_")


def test_real_modes_require_explicit_configuration() -> None:

    assert not UnconfiguredTools().real_mcp_enabled
    with pytest.raises(ValueError, match="Real MCP requires"):
        UnconfiguredTools(real_mcp_enabled=True)
    with pytest.raises(ValueError, match="Real LLM requires"):
        UnconfiguredTools(real_llm_enabled=True)


def test_reviewed_model_and_structure_defaults() -> None:
    defaults = UnconfiguredTools()
    assert defaults.llm_model == "glm-5.3-flash"
    assert defaults.use_native_schema
    assert not UnconfiguredTools(llm_native_schema_verified=False).use_native_schema
    assert not UnconfiguredTools(llm_model="different-model").use_native_schema
    assert UnconfiguredTools(
        llm_model="different-model", llm_native_schema_verified=True
    ).use_native_schema
