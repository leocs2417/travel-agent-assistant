import asyncio
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import cast
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

import app.auth as auth
from app.config import Settings
from app.main import create_app
from app.state import ApplicationState, Task
from app.users import UserStore, verify_password

ORIGIN = {"Origin": "http://localhost:3000"}
PASSWORD = "a-long-test-password"


class TestClock:
    __test__ = False

    def __init__(self) -> None:
        self.now = datetime(2026, 1, 1, tzinfo=UTC)

    def read(self) -> datetime:
        return self.now

    def advance(self, seconds: int) -> None:
        self.now += timedelta(seconds=seconds)


def test_state_isolation_recovery_expiry_and_restart(tmp_path: Path) -> None:
    file = tmp_path / "users.json"
    users = UserStore(file)
    users.add("alice", PASSWORD)
    users.add("bobby", PASSWORD)
    settings = Settings(
        users_config_path=file,
        environment="development",
        session_ttl_seconds=30,
        workspace_idle_ttl_seconds=10,
        task_retention_seconds=4,
    )
    clock = TestClock()
    app = create_app(settings, clock.read)
    with TestClient(app) as alice:
        bobby = TestClient(app)
        for client, name in ((alice, "alice"), (bobby, "bobby")):
            login = {"username": name, "password": PASSWORD}
            assert (
                client.post(
                    "/api/v1/auth/login", json=login, headers=ORIGIN
                ).status_code
                == 200
            )
            assert client.get("/api/v1/workspace").json() == {
                "status": "empty",
                "id": None,
                "revision": None,
                "active_task_id": None,
                "workspace": None,
                "active_task": None,
            }
        state = cast(ApplicationState, app.state.application)
        a_session = state.sessions.by_id[cast(str, alice.cookies.get(auth.COOKIE))]
        b_session = state.sessions.by_id[cast(str, bobby.cookies.get(auth.COOKIE))]
        a_space = state.workspaces.create(a_session, clock.now, 10)
        b_space = state.workspaces.create(b_session, clock.now, 10)
        running = Task(
            uuid4(), a_session.user_id, a_session.id, a_space.id, "running", clock.now
        )
        finished = Task(
            uuid4(),
            b_session.user_id,
            b_session.id,
            b_space.id,
            "succeeded",
            clock.now,
            clock.now,
        )
        state.tasks.add(running)
        state.tasks.add(finished)
        assert state.tasks.get(running.id, b_session) is None
        assert state.tasks.get(finished.id, a_session) is None
        assert alice.get("/api/v1/workspace").json()["active_task_id"] == str(
            running.id
        )
        assert bobby.get("/api/v1/workspace").json()["id"] == str(b_space.id)
        assert bobby.get("/api/v1/workspace").json()["active_task_id"] is None
        assert alice.delete("/api/v1/workspace", headers=ORIGIN).status_code == 409
        clock.advance(4)
        assert bobby.get("/api/v1/workspace").status_code == 200
        assert state.tasks.get(finished.id, b_session) is None
        assert alice.post("/api/v1/auth/logout", headers=ORIGIN).status_code == 204
        assert state.workspaces.get(a_session) is None
        assert state.tasks.get(running.id, a_session) is None
        assert state.workspaces.get(b_session) is not None
        clock.advance(10)
        assert bobby.get("/api/v1/workspace").json()["id"] is None
        clock.advance(16)
        assert bobby.get("/api/v1/auth/me").status_code == 401
        assert state.sessions.by_id == {}
        login = {"username": "bobby", "password": PASSWORD}
        assert (
            bobby.post("/api/v1/auth/login", headers=ORIGIN, json=login).status_code
            == 200
        )
        before_restart = cast(str, bobby.cookies.get(auth.COOKIE))
        bobby.close()
    with TestClient(create_app(settings, clock.read)) as restarted:
        restarted.cookies.set(auth.COOKIE, before_restart, path="/api/v1")
        assert restarted.get("/api/v1/auth/me").status_code == 401
        assert (
            restarted.post("/api/v1/auth/login", headers=ORIGIN, json=login).status_code
            == 200
        )
        assert restarted.get("/api/v1/workspace").json()["id"] is None


def test_concurrent_login_and_account_change(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = tmp_path / "users.json"
    users = UserStore(path)
    users.add("alice", PASSWORD)
    app = create_app(Settings(users_config_path=path, environment="development"))
    entered = threading.Event()
    release = threading.Event()
    original = verify_password

    def pause(encoded: str, supplied: str) -> bool:
        entered.set()
        assert release.wait(5)
        return original(encoded, supplied)

    async def exercise() -> None:
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://local.test"
            ) as client:
                args = {"username": "alice", "password": PASSWORD}
                responses = await asyncio.gather(
                    *(
                        client.post("/api/v1/auth/login", json=args, headers=ORIGIN)
                        for _ in range(2)
                    )
                )
                assert all(response.status_code == 200 for response in responses)
                tokens = [
                    cast(str, response.cookies.get(auth.COOKIE))
                    for response in responses
                ]
                state = cast(ApplicationState, app.state.application)
                assert len(state.sessions.by_id) == 1
                assert sum(token in state.sessions.by_id for token in tokens) == 1
                monkeypatch.setattr(auth, "verify_password", pause)
                pending = asyncio.create_task(
                    client.post("/api/v1/auth/login", json=args, headers=ORIGIN)
                )
                try:
                    assert await asyncio.to_thread(entered.wait, 5)
                    await asyncio.to_thread(users.change, "alice", enabled=False)
                    await asyncio.to_thread(users.change, "alice", enabled=True)
                finally:
                    release.set()
                assert (await pending).status_code == 401
                assert state.sessions.by_id == {}

    asyncio.run(exercise())


def test_account_change_clears_only_its_own_state(tmp_path: Path) -> None:
    path = tmp_path / "users.json"
    users = UserStore(path)
    users.add("alice", PASSWORD)
    users.add("bobby", PASSWORD)

    async def exercise() -> None:
        state = ApplicationState(Settings(users_config_path=path), TestClock().read)
        async with state.lock:
            accounts = await state.refresh()
            sessions = {
                user.username: state.sessions.create(user, state.clock(), 30)
                for user in accounts.values()
            }
            tasks = {}
            for name, session in sessions.items():
                space = state.workspaces.create(session, state.clock(), 20)
                tasks[name] = Task(
                    uuid4(),
                    session.user_id,
                    session.id,
                    space.id,
                    "running",
                    state.clock(),
                )
                state.tasks.add(tasks[name])
            await asyncio.to_thread(
                users.change, "alice", password="changed-test-password"
            )
            await state.refresh()
            for name, session in sessions.items():
                count = name == "bobby"
                assert (session.id in state.sessions.by_id) == count
                assert (state.workspaces.get(session) is not None) == count
                assert (state.tasks.get(tasks[name].id, session) is not None) == count

    asyncio.run(exercise())


def test_login_buckets_release_capacity_after_expiry() -> None:
    clock = TestClock()
    state = ApplicationState(
        Settings(
            login_attempt_limit=1, login_window_seconds=10, login_limit_capacity=1
        ),
        clock.read,
    )
    limiter = state.limiter
    assert limiter.reserve("first", clock.now) is not None
    assert limiter.reserve("first", clock.now) is None
    assert limiter.reserve("second", clock.now) is None
    clock.advance(10)
    assert limiter.reserve("second", clock.now) is not None
    assert list(limiter.buckets) == ["second"]
