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
from app.config import Settings
from app.state import ApplicationState, Clock, utc_now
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


def create_app(settings: Settings | None = None, clock: Clock = utc_now) -> FastAPI:
    config = settings if settings is not None else Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        state = ApplicationState(config, clock)
        app.state.application = state
        app.state.dummy_password_hash = await asyncio.to_thread(
            hash_password, token_urlsafe(32)
        )
        cleaner = asyncio.create_task(cleanup_loop(state))
        try:
            yield
        finally:
            cleaner.cancel()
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
        return JSONResponse(body.model_dump(), status_code=error.status)

    @application.middleware("http")
    async def apply_headers(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request.state.request_id = uuid4().hex
        protected = request.url.path.startswith(
            (f"{API_V1_PREFIX}/auth", f"{API_V1_PREFIX}/workspace")
        )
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
            response = await call_next(request)
        if protected:
            response.headers["Cache-Control"] = "no-store"
        return response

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
        request: Request, _error: RequestValidationError
    ) -> JSONResponse:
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
    return application


app = create_app()
