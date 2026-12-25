from __future__ import annotations

import pytest

from tickertape_mcp import keychain


@pytest.fixture(autouse=True)
def no_environment_credentials(monkeypatch) -> None:
    for env in keychain.ENV_NAMES.values():
        monkeypatch.delenv(env, raising=False)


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


@pytest.mark.parametrize("legacy_service", keychain.LEGACY_SERVICE_NAMES)
def test_get_secret_migrates_legacy_keychain_item(monkeypatch, legacy_service) -> None:
    stored: list[tuple[str, str, str]] = []

    def fake_get(service: str, name: str) -> str | None:
        if service == legacy_service and name == "session":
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


def test_environment_credentials_take_precedence_over_keychain(monkeypatch) -> None:
    def fail(name: str) -> str | None:
        raise AssertionError("Keychain must not be read when the environment is set")

    monkeypatch.setattr(keychain, "get_secret", fail)
    monkeypatch.setenv("TELEGRAM_API_ID", "456")
    monkeypatch.setenv("TELEGRAM_API_HASH", "env-hash")
    monkeypatch.setenv("TELEGRAM_SESSION", "env-session")
    assert keychain.load_credentials() == keychain.TelegramCredentials(
        456, "env-hash", "env-session"
    )


def test_partial_environment_credentials_are_an_error(monkeypatch) -> None:
    monkeypatch.setattr(keychain, "get_secret", lambda name: "from-keychain")
    monkeypatch.setenv("TELEGRAM_SESSION", "env-session")
    with pytest.raises(keychain.CredentialError, match="TELEGRAM_API_ID, TELEGRAM_API_HASH"):
        keychain.load_credentials()


def test_missing_keychain_backend_points_to_environment(monkeypatch) -> None:
    def no_backend(name: str) -> str | None:
        raise keychain.KeyringError("no backend")

    monkeypatch.setattr(keychain, "get_secret", no_backend)
    with pytest.raises(keychain.CredentialError, match="TELEGRAM_SESSION"):
        keychain.load_credentials()
