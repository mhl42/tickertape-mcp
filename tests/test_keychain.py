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


class FakeStore:
    """An in-memory credential store."""

    def __init__(self, items: dict[tuple[str, str], str] | None = None) -> None:
        self.items = items or {}

    def get_password(self, service: str, name: str) -> str | None:
        return self.items.get((service, name))

    def set_password(self, service: str, name: str, value: str) -> None:
        self.items[service, name] = value

    def delete_password(self, service: str, name: str) -> None:
        del self.items[service, name]


def use_store(monkeypatch, store) -> None:
    monkeypatch.setattr(keychain, "_store", lambda: store)


@pytest.mark.parametrize("legacy_service", keychain.LEGACY_SERVICE_NAMES)
def test_get_secret_migrates_legacy_keychain_item(monkeypatch, legacy_service) -> None:
    store = FakeStore({(legacy_service, "session"): "legacy-session"})
    use_store(monkeypatch, store)
    assert keychain.get_secret("session") == "legacy-session"
    assert store.items[keychain.SERVICE_NAME, "session"] == "legacy-session"


def test_legacy_item_is_used_when_migration_is_denied(monkeypatch) -> None:
    store = FakeStore({(keychain.LEGACY_SERVICE_NAMES[0], "session"): "legacy-session"})

    def denied(*args) -> None:
        raise OSError("denied")

    store.set_password = denied
    use_store(monkeypatch, store)
    assert keychain.get_secret("session") == "legacy-session"


def test_store_failures_become_keyring_errors(monkeypatch) -> None:
    store = FakeStore()

    def broken(*args) -> None:
        raise OSError("CredRead failed")

    store.get_password = store.set_password = broken
    use_store(monkeypatch, store)
    for call in (
        lambda: keychain.get_secret("session"),
        lambda: keychain.set_secret("session", "value"),
        keychain.check_store,
    ):
        with pytest.raises(keychain.KeyringError, match="CredRead failed"):
            call()


def test_check_store_leaves_nothing_behind(monkeypatch) -> None:
    store = FakeStore()
    use_store(monkeypatch, store)
    keychain.check_store()
    assert store.items == {}


def test_check_store_rejects_a_store_that_drops_values(monkeypatch) -> None:
    from keyring.backends.null import Keyring

    use_store(monkeypatch, Keyring())
    with pytest.raises(keychain.KeyringError, match="test value"):
        keychain.check_store()


def test_plaintext_backends_are_never_picked_automatically(monkeypatch, tmp_path) -> None:
    from keyring import backend, core

    class PlaintextKeyring(FakeStore, backend.KeyringBackend):
        priority = 100

    monkeypatch.delenv("PYTHON_KEYRING_BACKEND", raising=False)
    monkeypatch.setattr(core, "load_config", lambda: None)
    monkeypatch.setattr(backend, "get_all_keyring", lambda: [PlaintextKeyring(), core.fail.Keyring()])
    monkeypatch.setattr(core, "_keyring_backend", None)
    monkeypatch.setattr(backend, "_limit", None)
    keychain._store.cache_clear()
    try:
        with pytest.raises(keychain.KeyringError) as error:
            keychain.check_store()
    finally:
        keychain._store.cache_clear()
    # The library's own message recommends a plaintext package.
    assert "keyrings.alt" not in keychain.store_unavailable_message(error.value)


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
