import asyncio
from dataclasses import dataclass
from typing import Annotated, Literal, cast
from uuid import UUID

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from app.state import ApplicationState, Session
from app.users import User, normalize_username, verify_password

router = APIRouter()
COOKIE = "travel_session"
COOKIE_PATH = "/api/v1"


@dataclass
class ApiError(Exception):
    status: int
    code: str
    message: str
    retryable: bool = False


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    username: Annotated[str, Field(min_length=1, max_length=128)]
    password: Annotated[SecretStr, Field(min_length=1, max_length=1024)]


class AccountResponse(BaseModel):
    id: UUID
    username: str


class WorkspaceResponse(BaseModel):
    status: Literal["empty"] = "empty"
    id: UUID | None = None
    revision: int | None = None
    active_task_id: UUID | None = None


def state_for(request: Request) -> ApplicationState:
    return cast(ApplicationState, request.app.state.application)


def unauthorized() -> ApiError:
    return ApiError(401, "authentication_required", "请重新登录")


def active_session(request: Request, state: ApplicationState) -> Session:
    token = request.cookies.get(COOKIE)
    session = state.sessions.by_id.get(token) if token is not None else None
    if session is None:
        raise unauthorized()
    if session.expires_at <= state.clock():
        state.revoke(session)
        raise unauthorized()
    return session


def account_for(user: User) -> AccountResponse:
    return AccountResponse(id=user.id, username=user.username)


@router.post("/auth/login")
async def login(
    body: LoginRequest, request: Request, response: Response
) -> AccountResponse:
    state = state_for(request)
    try:
        name = normalize_username(body.username)
    except ValueError:
        name = ""
    # Use the direct peer only. Uvicorn is started with proxy headers disabled.
    peer = request.client.host if request.client is not None else "unknown"

    async with state.lock:
        reservation = state.limiter.reserve(peer, state.clock())
        if reservation is None:
            raise ApiError(429, "login_rate_limited", "登录尝试过多，请稍后再试", True)
        users = await state.refresh()
        candidate = next(
            (user for user in users.values() if user.username == name), None
        )

    async with state.password_slots:
        dummy = cast(str, request.app.state.dummy_password_hash)
        encoded = candidate.password_hash if candidate is not None else dummy
        valid = await asyncio.to_thread(
            verify_password, encoded, body.password.get_secret_value()
        )

    async with state.lock:
        users = await state.refresh()
        user = users.get(candidate.id) if candidate is not None else None
        if not valid or user is None or not user.enabled or user != candidate:
            raise ApiError(401, "invalid_credentials", "用户名或密码错误")
        if previous := state.sessions.by_user.get(user.id):
            state.revoke(previous)
        settings = state.settings
        session = state.sessions.create(
            user, state.clock(), settings.session_ttl_seconds
        )
        state.limiter.succeeded(peer, reservation)
        response.set_cookie(
            COOKIE,
            session.id,
            max_age=settings.session_ttl_seconds,
            httponly=True,
            secure=settings.secure_cookie,
            samesite="lax",
            path=COOKIE_PATH,
        )
        return account_for(user)


@router.post("/auth/logout", status_code=204)
async def logout(request: Request) -> Response:
    state = state_for(request)
    async with state.lock:
        # Revocation and cookie removal remain available if the account file is corrupt.
        token = request.cookies.get(COOKIE)
        if token and (session := state.sessions.by_id.get(token)):
            state.revoke(session)
    response = Response(status_code=204)
    response.delete_cookie(
        COOKIE,
        path=COOKIE_PATH,
        secure=state.settings.secure_cookie,
        httponly=True,
        samesite="lax",
    )
    return response


@router.get("/auth/me")
async def me(request: Request) -> AccountResponse:
    state = state_for(request)
    async with state.lock:
        users = await state.refresh()
        session = active_session(request, state)
        return account_for(users[session.user_id])


@router.get("/workspace")
async def workspace(request: Request) -> WorkspaceResponse:
    state = state_for(request)
    async with state.lock:
        await state.refresh()
        session = active_session(request, state)
        current = state.workspaces.get(session)
        if current is None:
            return WorkspaceResponse()
        state.touch_workspace(current, session)
        task = state.tasks.active(session, current)
        return WorkspaceResponse(
            id=current.id,
            revision=current.revision,
            active_task_id=task.id if task else None,
        )


@router.delete("/workspace", status_code=204)
async def delete_workspace(request: Request) -> Response:
    state = state_for(request)
    async with state.lock:
        await state.refresh()
        session = active_session(request, state)
        current = state.workspaces.get(session)
        if current is not None and state.tasks.active(session, current) is not None:
            raise ApiError(409, "workspace_busy", "当前工作区有运行中的任务")
        state.clear_workspace(session)
    return Response(status_code=204)
