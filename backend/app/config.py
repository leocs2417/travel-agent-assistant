from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[1]
PositiveSeconds = Annotated[int, Field(gt=0)]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="TRAVEL_", env_file=ROOT / ".env", extra="ignore"
    )

    app_name: str = "Travel Agent Assistant"
    users_config_path: Path = ROOT / "runtime" / "users.json"
    session_ttl_seconds: PositiveSeconds = 86400
    workspace_idle_ttl_seconds: PositiveSeconds = 86400
    task_retention_seconds: PositiveSeconds = 1800
    state_cleanup_interval_seconds: PositiveSeconds = 300
    agent_concurrency: Annotated[int, Field(ge=1, le=2)] = 2
    plan_timeout_seconds: Annotated[float, Field(gt=0, allow_inf_nan=False)] = 300
    chat_timeout_seconds: Annotated[float, Field(gt=0, le=120, allow_inf_nan=False)] = (
        120
    )
    sse_heartbeat_seconds: Annotated[float, Field(gt=0, allow_inf_nan=False)] = 15
    task_event_capacity: Annotated[int, Field(ge=1, le=100)] = 100
    task_shutdown_timeout_seconds: Annotated[
        float, Field(gt=0, allow_inf_nan=False)
    ] = 5
    pilot_permit_path: Path | None = None
    environment: Literal["development", "production"] = "production"
    cookie_secure: bool | None = None
    allowed_origins: tuple[str, ...] = ("http://localhost:3000",)
    login_attempt_limit: PositiveSeconds = 8
    login_window_seconds: PositiveSeconds = 60
    login_limit_capacity: PositiveSeconds = 1024

    @model_validator(mode="after")
    def require_secure_production_cookie(self) -> "Settings":
        if self.pilot_permit_path is not None and self.environment != "development":
            raise ValueError("Pilot permit requires a separate development process")
        if self.environment == "production" and self.cookie_secure is False:
            raise ValueError("Production session cookies require Secure")
        return self

    @property
    def secure_cookie(self) -> bool:
        if self.cookie_secure is not None:
            return self.cookie_secure
        return self.environment == "production"

    @property
    def user_file(self) -> Path:
        return ROOT / self.users_config_path
