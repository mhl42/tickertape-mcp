from __future__ import annotations

import pytest

from telegram_mcp import keychain


def test_load_credentials_reports_missing_items(monkeypatch) -> None:
    monkeypatch.setattr(keychain, "get_secret", lambda name: None)
    with pytest.raises(keychain.CredentialError, match="api_id, api_hash, session"):
        keychain.load_credentials()


def test_load_credentials_parses_api_id(monkeypatch) -> None:
    values = {"api_id": "123", "api_hash": "hash", "session": "session"}
    monkeypatch.setattr(keychain, "get_secret", values.get)
    result = keychain.load_credentials()
    assert result.api_id == 123
    assert result.api_hash == "hash"
    assert result.session == "session"


def test_get_secret_migrates_legacy_keychain_item(monkeypatch) -> None:
    stored: list[tuple[str, str, str]] = []

    def fake_get(service: str, name: str) -> str | None:
        if service == keychain.LEGACY_SERVICE_NAMES[0] and name == "session":
            return "legacy-session"
        return None

    monkeypatch.setattr(keychain.keyring, "get_password", fake_get)
    monkeypatch.setattr(
        keychain.keyring,
        "set_password",
        lambda service, name, value: stored.append((service, name, value)),
    )

    assert keychain.get_secret("session") == "legacy-session"
    assert stored == [(keychain.SERVICE_NAME, "session", "legacy-session")]
