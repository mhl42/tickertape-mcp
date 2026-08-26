from __future__ import annotations

import pytest

from telegram_codex_mcp import keychain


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
