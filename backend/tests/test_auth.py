from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.users import UserStore

ORIGIN = {"Origin": "http://localhost:3000"}
PASSWORD = "a-long-test-password"


def test_login_rotation_and_logout(tmp_path: Path) -> None:
    path = tmp_path / "users.json"
    UserStore(path).add("Alice", PASSWORD)
    app = create_app(Settings(users_config_path=path, environment="development"))
    with TestClient(app) as client:
        assert client.get("/api/v1/auth/me").status_code == 401
        assert client.post("/api/v1/auth/login", json={}).status_code == 403
        login = {"username": "alice", "password": PASSWORD}
        response = client.post("/api/v1/auth/login", json=login, headers=ORIGIN)
        assert response.status_code == 200
        assert "HttpOnly" in response.headers["set-cookie"]
        old = client.cookies.get("travel_session")
        assert (
            client.post("/api/v1/auth/login", json=login, headers=ORIGIN).status_code
            == 200
        )
        assert client.cookies.get("travel_session") != old
        assert client.post("/api/v1/auth/logout", headers=ORIGIN).status_code == 204
        assert client.get("/api/v1/auth/me").status_code == 401


def test_cookie_origin_validation_and_rate_limit(tmp_path: Path) -> None:
    path = tmp_path / "users.json"
    UserStore(path).add("alice", PASSWORD)
    app = create_app(
        Settings(
            users_config_path=path,
            login_attempt_limit=2,
            environment="production",
            cookie_secure=True,
        )
    )
    with TestClient(app, base_url="https://local.test") as client:
        valid = {"username": "alice", "password": PASSWORD}
        assert (
            client.post(
                "/api/v1/auth/login",
                json=valid,
                headers={"Origin": "https://attacker.test"},
            ).status_code
            == 403
        )
        malformed = client.post(
            "/api/v1/auth/login", json={"password": PASSWORD}, headers=ORIGIN
        )
        assert malformed.status_code == 422 and PASSWORD not in malformed.text
        response = client.post("/api/v1/auth/login", json=valid, headers=ORIGIN)
        assert response.status_code == 200
        assert response.headers["cache-control"] == "no-store"
        legacy, cookie = response.headers.get_list("set-cookie")
        assert "Path=/api/v1" in legacy and "Max-Age=0" in legacy
        assert "Path=/;" in cookie
        for attribute in ("HttpOnly", "Secure", "SameSite=lax"):
            assert attribute in cookie
        assert client.delete("/api/v1/workspace").status_code == 403
        assert client.post("/api/v1/auth/logout").status_code == 403
        wrong = client.post(
            "/api/v1/auth/login", json={**valid, "password": "wrong"}, headers=ORIGIN
        )
        missing = client.post(
            "/api/v1/auth/login", json={**valid, "username": "unknown"}, headers=ORIGIN
        )
        assert wrong.status_code == missing.status_code == 401
        assert wrong.json()["message"] == missing.json()["message"]
        assert (
            client.post(
                "/api/v1/auth/login",
                json=valid,
                headers={
                    **ORIGIN,
                    "X-Forwarded-For": "203.0.113.7",
                },
            ).status_code
            == 429
        )


def test_user_reload_revokes_old_sessions(tmp_path: Path) -> None:
    path = tmp_path / "users.json"
    store = UserStore(path)
    store.add("alice", PASSWORD)
    app = create_app(Settings(users_config_path=path, environment="development"))
    with TestClient(app) as client:
        login = {"username": "alice", "password": PASSWORD}
        assert (
            client.post("/api/v1/auth/login", json=login, headers=ORIGIN).status_code
            == 200
        )
        store.change("alice", enabled=False)
        assert (
            client.post("/api/v1/auth/login", json=login, headers=ORIGIN).status_code
            == 401
        )
        store.change("alice", enabled=True)
        assert client.get("/api/v1/auth/me").status_code == 401
        assert (
            client.post("/api/v1/auth/login", json=login, headers=ORIGIN).status_code
            == 200
        )
        store.change("alice", password="updated-test-password")
        assert client.get("/api/v1/auth/me").status_code == 401
        login["password"] = "updated-test-password"
        assert (
            client.post("/api/v1/auth/login", json=login, headers=ORIGIN).status_code
            == 200
        )
        snapshot = path.read_bytes()
        path.write_text("broken")
        broken = client.get("/api/v1/auth/me")
        assert broken.status_code == 503
        assert broken.headers["cache-control"] == "no-store"
        path.write_bytes(snapshot)
        assert client.get("/api/v1/auth/me").status_code == 401
