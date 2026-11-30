from typing import Annotated, Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.config import ROOT, PositiveSeconds
from app.tool_resources import CumulativeLimits

PositiveFloat = Annotated[float, Field(gt=0, allow_inf_nan=False)]
ThinkingMode = Literal["enabled", "disabled"]
RetryCount = Annotated[int, Field(ge=0, le=1)]
DEFAULT_LLM_MODEL = "glm-5.3-flash"


class ToolSettings(BaseSettings):
    """Loaded by task assembly, independently of the FastAPI startup settings."""

    model_config = SettingsConfigDict(
        env_prefix="TRAVEL_", env_file=ROOT / ".env", extra="ignore"
    )
    real_llm_enabled: bool = False
    llm_base_url: str | None = None
    llm_model: str = DEFAULT_LLM_MODEL
    llm_api_key: SecretStr | None = None
    llm_native_schema_verified: bool | None = None
    llm_thinking_mode: ThinkingMode | None = None
    llm_timeout_seconds: PositiveFloat | None = None
    llm_task_calls: PositiveSeconds | None = None
    llm_task_tokens: PositiveSeconds | None = None
    llm_max_output_tokens: PositiveSeconds | None = None
    llm_input_reserve_tokens: PositiveSeconds | None = None
    llm_user_daily_calls: PositiveSeconds | None = None
    llm_system_daily_calls: PositiveSeconds | None = None
    llm_system_monthly_calls: PositiveSeconds | None = None
    llm_retries: RetryCount = 1
    llm_format_repairs: Annotated[int, Field(ge=0, le=2)] = 1

    real_mcp_enabled: bool = False
    amap_web_service_key: SecretStr | None = None
    mcp_plan_calls: PositiveSeconds = 80
    mcp_revision_calls: PositiveSeconds = 20
    mcp_search_calls: PositiveSeconds = 8
    mcp_timeout_seconds: PositiveFloat = 15
    mcp_concurrency: PositiveSeconds = 2
    mcp_retries: RetryCount = 1
    mcp_qps: PositiveFloat | None = None
    mcp_user_daily_calls: PositiveSeconds | None = None
    mcp_system_daily_calls: PositiveSeconds | None = None
    mcp_system_monthly_calls: PositiveSeconds | None = None

    @model_validator(mode="after")
    def validate_enabled_modes(self) -> "ToolSettings":
        if self.real_mcp_enabled:
            if not (
                self.amap_web_service_key
                and self.amap_web_service_key.get_secret_value().strip()
                and self.mcp_qps is not None
            ):
                raise ValueError("Real MCP requires key and QPS configuration")
            self.mcp_limits()
        if self.real_llm_enabled:
            if not (
                self.llm_api_key
                and self.llm_api_key.get_secret_value().strip()
                and self.llm_base_url
                and self.llm_model
                and self.llm_model.strip()
                and self.llm_timeout_seconds
                and self.llm_task_calls
                and self.llm_task_tokens
                and self.llm_max_output_tokens
                and self.llm_input_reserve_tokens
            ):
                raise ValueError(
                    "Real LLM requires endpoint, model, key and task limits"
                )
            self.llm_limits()
        return self

    @property
    def use_native_schema(self) -> bool:
        if self.llm_native_schema_verified is not None:
            return self.llm_native_schema_verified
        return self.llm_model == DEFAULT_LLM_MODEL

    def mcp_limits(self) -> CumulativeLimits:
        return configured_limits(
            self.mcp_user_daily_calls,
            self.mcp_system_daily_calls,
            self.mcp_system_monthly_calls,
        )

    def llm_limits(self) -> CumulativeLimits:
        return configured_limits(
            self.llm_user_daily_calls,
            self.llm_system_daily_calls,
            self.llm_system_monthly_calls,
        )


def configured_limits(
    user_daily: int | None, daily: int | None, monthly: int | None
) -> CumulativeLimits:
    if user_daily is None or daily is None or monthly is None:
        raise ValueError("Explicit cumulative service limits are required")
    return CumulativeLimits(user_daily, daily, monthly)
