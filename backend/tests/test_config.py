import pytest

from app.config import Settings


def test_settings_load_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TRAVEL_APP_NAME", "Test application")
    assert Settings().app_name == "Test application"
