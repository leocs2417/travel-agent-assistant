import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager, suppress
from secrets import token_urlsafe
from typing import Literal, cast
from uuid import uuid4

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.auth import ApiError, router
from app.config import ROOT, Settings
from app.pilot import PilotBudget
from app.services.task_manager import (
    Planner,
    RealPlanner,
    Reviser,
    TaskManager,
    TaskRejected,
)
from app.state import ApplicationState, Clock, utc_now
from app.task_api import router as task_router
from app.tool_settings import ToolSettings
from app.users import UserConfigError, hash_password

API_V1_PREFIX = "/api/v1"


class HealthResponse(BaseModel):
    status: Literal["ok"]


class ErrorResponse(BaseModel):
    code: str
    message: str
    request_id: str
    retryable: bool


async def cleanup_loop(state: ApplicationState) -> None:
    while True:
        await asyncio.sleep(state.settings.state_cleanup_interval_seconds)
        async with state.lock:
            with suppress(UserConfigError):
                await state.refresh()


def create_app(
    settings: Settings | None = None,
    clock: Clock = utc_now,
    *,
    planner: Planner | None = None,
    reviser: Reviser | None = None,
) -> FastAPI:
    config = settings if settings is not None else Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        state = ApplicationState(config, clock)
        app.state.application = state
        pilot = None
        if config.pilot_permit_path is not None:
            if planner is not None or reviser is not None:
                raise RuntimeError("Pilot requires the guarded real planner")
            try:
                services = ToolSettings()
            except ValueError:
                raise RuntimeError("Pilot service configuration is invalid") from None
            if not (
                services.real_llm_enabled
                and services.real_mcp_enabled
                and services.use_native_schema
            ):
                raise RuntimeError(
                    "Pilot requires both real services and native JSON Schema"
                )
            pilot = PilotBudget.arm(ROOT / config.pilot_permit_path, state.users)
        manager = TaskManager(
            state, planner if planner is not None else RealPlanner(pilot), reviser
        )
        app.state.task_manager = manager
        app.state.dummy_password_hash = await asyncio.to_thread(
            hash_password, token_urlsafe(32)
        )
        cleaner = asyncio.create_task(cleanup_loop(state))
        try:
            yield
        finally:
            cleaner.cancel()
            await manager.close()
            with suppress(asyncio.CancelledError):
                await cleaner
            for session in list(state.sessions.by_id.values()):
                state.revoke(session)

    application = FastAPI(title=config.app_name, lifespan=lifespan)

    def error_response(request: Request, error: ApiError) -> JSONResponse:
        request_id = cast(str, request.state.request_id)
        body = ErrorResponse(
            code=error.code,
            message=error.message,
            request_id=request_id,
            retryable=error.retryable,
        )
        data = body.model_dump()
        if business_path(request):
            if error.status == 401:
                data["code"] = "UNAUTHENTICATED"
            elif error.status == 422:
                data["code"] = "VALIDATION_ERROR"
            return JSONResponse({"error": data}, status_code=error.status)
        return JSONResponse(data, status_code=error.status)

    def business_path(request: Request) -> bool:
        return request.url.path.startswith(
            (
                f"{API_V1_PREFIX}/workspace",
                f"{API_V1_PREFIX}/tasks",
                f"{API_V1_PREFIX}/agent",
            )
        )

    @application.middleware("http")
    async def apply_headers(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request.state.request_id = uuid4().hex
        business = business_path(request)
        protected = business or request.url.path.startswith(f"{API_V1_PREFIX}/auth")
        response: Response
        origins = request.headers.getlist("origin")
        if (
            protected
            and request.method in {"POST", "DELETE", "PUT", "PATCH"}
            and (len(origins) != 1 or origins[0] not in config.allowed_origins)
        ):
            response = error_response(
                request, ApiError(403, "origin_forbidden", "请求来源不受信任")
            )
        else:
            try:
                response = await call_next(request)
            except Exception:
                if not business:
                    raise
                response = error_response(
                    request, ApiError(500, "INTERNAL_ERROR", "请求未能完成")
                )
        if protected and "Cache-Control" not in response.headers:
            response.headers["Cache-Control"] = "no-store"
        return response

    @application.exception_handler(TaskRejected)
    async def task_error(request: Request, error: TaskRejected) -> JSONResponse:
        return error_response(
            request, ApiError(error.status, error.code, error.message, error.retryable)
        )

    @application.exception_handler(ApiError)
    async def application_error(request: Request, error: ApiError) -> JSONResponse:
        return error_response(request, error)

    @application.exception_handler(UserConfigError)
    async def config_error(request: Request, _error: UserConfigError) -> JSONResponse:
        return error_response(
            request, ApiError(503, "user_config_unavailable", "账号配置不可用", True)
        )

    @application.exception_handler(RequestValidationError)
    async def validation_error(
        request: Request, error: RequestValidationError
    ) -> JSONResponse:
        for entry in error.errors():
            if entry["loc"] == ("body", "city") and entry["type"] in {
                "city_ambiguous",
                "city_not_supported",
            }:
                return error_response(
                    request, ApiError(422, "invalid_request", entry["msg"])
                )
        return error_response(request, ApiError(422, "invalid_request", "请求格式无效"))

    @application.exception_handler(StarletteHTTPException)
    async def http_error(
        request: Request, error: StarletteHTTPException
    ) -> JSONResponse:
        response = error_response(
            request,
            ApiError(error.status_code, f"http_{error.status_code}", "请求无法处理"),
        )
        if error.headers:
            response.headers.update(error.headers)
        return response

    @application.get("/health")
    async def health() -> HealthResponse:
        return HealthResponse(status="ok")

    application.include_router(router, prefix=API_V1_PREFIX)
    application.include_router(task_router, prefix=API_V1_PREFIX)
    return application


app = create_app()
