from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from tickertape_mcp import setup


class FakeClient:
    """Stands in for Telethon: already authorized, returns a fixed session."""

    created_with: list[str] = []

    def __init__(self, session, api_id, api_hash) -> None:
        FakeClient.created_with.append(session)
        self.session = SimpleNamespace(save=lambda: "new-session")

    async def connect(self) -> None:
        pass

    async def disconnect(self) -> None:
        pass

    async def is_user_authorized(self) -> bool:
        return True

    async def get_me(self):
        return SimpleNamespace(id=42, first_name="Ada", last_name=None, username="ada")


@pytest.fixture
def stored(monkeypatch) -> list[dict]:
    saved: list[dict] = []
    keychain = {"api_id": "123", "api_hash": "hash", "session": "keychain-session"}
    FakeClient.created_with = []
    monkeypatch.setattr(setup, "TelegramClient", FakeClient)
    # Real session strings are validated on construction; record the raw value.
    monkeypatch.setattr(setup, "StringSession", lambda value: value)
    monkeypatch.setattr(setup, "check_store", lambda: None)
    monkeypatch.setattr(setup, "get_secret", keychain.get)
    monkeypatch.setattr(setup, "store_credentials", lambda **kwargs: saved.append(kwargs))
    monkeypatch.setattr("builtins.input", lambda prompt="": "")
    return saved


def test_setup_reuses_and_stores_the_keychain_session(stored, capsys) -> None:
    asyncio.run(setup._authorize())
    assert FakeClient.created_with == ["keychain-session"]
    assert stored == [{"api_id": 123, "api_hash": "hash", "session": "new-session"}]
    assert "new-session" not in capsys.readouterr().out


def test_export_env_creates_a_separate_session_and_leaves_keychain_alone(stored, capsys) -> None:
    asyncio.run(setup._authorize(export_env=True))
    assert FakeClient.created_with == [""]
    assert stored == []
    output = capsys.readouterr().out
    assert "TELEGRAM_API_ID=123" in output
    assert "TELEGRAM_API_HASH=hash" in output
    assert "TELEGRAM_SESSION=new-session" in output


def test_setup_tolerates_a_missing_keychain_backend(monkeypatch) -> None:
    def no_backend(name: str) -> str | None:
        raise setup.KeyringError("no backend")

    monkeypatch.setattr(setup, "get_secret", no_backend)
    assert setup._stored("session") is None


def test_setup_stops_before_the_login_without_a_credential_store(stored, monkeypatch) -> None:
    def no_backend() -> None:
        raise setup.KeyringError("locked")

    monkeypatch.setattr(setup, "check_store", no_backend)
    with pytest.raises(SystemExit, match="locked"):
        asyncio.run(setup._authorize())
    assert FakeClient.created_with == []
    assert stored == []


def test_export_env_works_without_a_credential_store(stored, monkeypatch, capsys) -> None:
    def no_backend(*args) -> None:
        raise setup.KeyringError("no backend")

    answers = iter(["123"])
    monkeypatch.setattr(setup, "check_store", no_backend)
    monkeypatch.setattr(setup, "get_secret", no_backend)
    monkeypatch.setattr("builtins.input", lambda prompt="": next(answers))
    monkeypatch.setattr(setup.getpass, "getpass", lambda prompt="": "hash")
    asyncio.run(setup._authorize(export_env=True))
    assert "TELEGRAM_SESSION=new-session" in capsys.readouterr().out
