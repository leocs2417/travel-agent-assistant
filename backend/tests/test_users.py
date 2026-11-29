import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from app.users import UserConfigError, UserStore, verify_password
from scripts import manage_users

PASSWORD = "a-long-test-password"


def test_user_changes_keep_stable_id_and_rotate_version(tmp_path: Path) -> None:
    store = UserStore(tmp_path / "users.json")
    assert store.read().users == []
    assert not store.path.exists()
    store.add(" Alice ", PASSWORD)
    first = store.read().users[0]
    assert first.username == "alice"
    assert first.password_hash.startswith("$argon2id$")
    assert verify_password(first.password_hash, PASSWORD)
    assert PASSWORD not in store.path.read_text()
    assert store.path.stat().st_mode & 0o777 == 0o600
    with pytest.raises(ValueError, match="already exists"):
        store.add("ALICE", PASSWORD)
    with pytest.raises(ValueError, match="Username must have"):
        store.add("foo/bar", PASSWORD)
    store.change("alice", enabled=False)
    assert not store.read().users[0].enabled
    store.change("alice", enabled=True)
    store.change("alice", password="updated-long-password")
    updated = store.read().users[0]
    assert updated.id == first.id
    assert updated.enabled
    assert updated.credential_version == first.credential_version + 3
    assert not verify_password(updated.password_hash, PASSWORD)
    assert verify_password(updated.password_hash, "updated-long-password")


def test_strict_invalid_configuration_and_permissions(tmp_path: Path) -> None:
    store = UserStore(tmp_path / "users.json")
    store.add("alice", PASSWORD)
    data = json.loads(store.path.read_text())
    store.path.chmod(0o644)
    with pytest.raises(UserConfigError, match="owner-only"):
        store.read()
    store.path.chmod(0o600)
    data["users"].append(data["users"][0])
    store.path.write_text(json.dumps(data))
    with pytest.raises(UserConfigError):
        store.read()


def test_writer_failure_preserves_previous_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = UserStore(tmp_path / "users.json")
    store.add("alice", PASSWORD)
    expected = store.path.read_bytes()

    def fail(*_args: object) -> None:
        raise OSError("Synthetic replacement failure")

    monkeypatch.setattr(os, "replace", fail)
    with pytest.raises(UserConfigError, match="Cannot write"):
        store.change("alice", enabled=False)
    assert store.path.read_bytes() == expected
    assert set(tmp_path.iterdir()) == {store.path, store.path.with_suffix(".json.lock")}


def test_concurrent_writers_do_not_lose_updates(tmp_path: Path) -> None:
    path = tmp_path / "users.json"
    with ThreadPoolExecutor(max_workers=3) as executor:
        jobs = [
            executor.submit(UserStore(path).add, name, PASSWORD)
            for name in ("alice", "bobby", "carol")
        ]
        for job in jobs:
            job.result()
    assert {u.username for u in UserStore(path).read().users} == {
        "alice",
        "bobby",
        "carol",
    }


def test_cli_commands_and_redaction(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    path = tmp_path / "users.json"
    monkeypatch.setenv("TRAVEL_USERS_CONFIG_PATH", str(path))

    def run(*args: str) -> int:
        monkeypatch.setattr(sys, "argv", ["manage_users", *args])
        return manage_users.main()

    monkeypatch.setattr(manage_users, "getpass", lambda _prompt: PASSWORD)
    assert run("add", "Alice") == 0
    assert run("add", "ALICE") == 1
    assert run("disable", "alice") == 0
    assert run("enable", "alice") == 0
    monkeypatch.setattr(manage_users, "getpass", lambda _prompt: "new-test-password")
    assert run("reset-password", "alice") == 0
    assert run("reset-password", "missing") == 1
    assert run("list") == 0
    assert capsys.readouterr().out == "alice enabled\n"
    user = UserStore(path).read().users[0]
    assert verify_password(user.password_hash, "new-test-password")
    answers = iter([PASSWORD, "different-password"])
    monkeypatch.setattr(manage_users, "getpass", lambda _prompt: next(answers))
    assert run("add", "other") == 1
    assert len(UserStore(path).read().users) == 1
