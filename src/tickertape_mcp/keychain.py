"""Telegram credential storage.

Locally the credentials live in the operating system's credential store: macOS
Keychain, Windows Credential Manager, or a Secret Service keyring on Linux. A
hosted deployment has none of these, so it supplies them through environment
variables backed by the host's secret store. This module never writes a
credential to a file, and no credential is accepted as an MCP argument.
"""

from __future__ import annotations

import os
import secrets
import stat
import sys
from contextlib import contextmanager
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Iterator

import keyring
from keyring.backend import KeyringBackend
from keyring.errors import KeyringError, NoKeyringError


SERVICE_NAME = "io.github.mhl42.tickertape-mcp"
# Names used by earlier versions. Credentials found there are copied over.
LEGACY_SERVICE_NAMES = (
    "io.github.stbeyer.tickertape-mcp",
    "io.github.stbeyer.telegram-mcp",
    "com.openai.codex.telegram-mcp",
)
ENV_NAMES = {
    "api_id": "TELEGRAM_API_ID",
    "api_hash": "TELEGRAM_API_HASH",
    "session": "TELEGRAM_SESSION",
}
STORE_NAMES = {
    "darwin": "macOS Keychain",
    "win32": "Windows Credential Manager",
}
STORE_NAME = STORE_NAMES.get(sys.platform, "the Secret Service keyring")
# Only the systems' own stores are picked automatically, never a plaintext or
# file-based backend that happens to be installed. `fail` reports that none of
# them is available. A backend the user configured for `keyring` still wins.
SYSTEM_BACKENDS = {
    "keyring.backends.macOS",
    "keyring.backends.Windows",
    "keyring.backends.SecretService",
    "keyring.backends.fail",
}


class CredentialError(RuntimeError):
    """Raised when the local Telegram authorization has not been completed."""


@dataclass(frozen=True)
class TelegramCredentials:
    api_id: int
    api_hash: str
    session: str


@contextmanager
def _as_keyring_errors() -> Iterator[None]:
    """Report every store failure as KeyringError.

    The Windows and Secret Service backends let their own exception types
    through.
    """
    try:
        yield
    except KeyringError:
        raise
    except Exception as exc:
        raise KeyringError(str(exc) or type(exc).__name__) from exc


def _find_session_bus() -> None:
    """Point D-Bus at the login session's bus if the environment does not.

    MCP clients commonly start servers with a minimal environment that lacks
    DBUS_SESSION_BUS_ADDRESS, without which the Secret Service is unreachable.
    """
    if not sys.platform.startswith("linux") or os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
        return
    bus = Path(f"/run/user/{os.getuid()}/bus")
    try:
        info = bus.stat()
    except OSError:
        return
    if stat.S_ISSOCK(info.st_mode) and info.st_uid == os.getuid():
        os.environ["DBUS_SESSION_BUS_ADDRESS"] = f"unix:path={bus}"


@lru_cache(maxsize=1)
def _store() -> KeyringBackend:
    _find_session_bus()
    keyring.core.init_backend(limit=lambda backend: type(backend).__module__ in SYSTEM_BACKENDS)
    store = keyring.get_keyring()
    if type(store).__module__ == "keyring.backends.Windows":
        # The default lets the credential roam to other computers of a Windows
        # domain, but a Telegram session must stay on one machine.
        store.persist = "local machine"
    return store


def check_store() -> None:
    """Raise KeyringError unless the store keeps what is written to it."""
    probe = f"probe-{secrets.token_hex(4)}"
    with _as_keyring_errors():
        store = _store()
        store.set_password(SERVICE_NAME, probe, probe)
        if store.get_password(SERVICE_NAME, probe) != probe:
            raise KeyringError("the store did not return a test value")
        store.delete_password(SERVICE_NAME, probe)


def store_unavailable_message(exc: KeyringError) -> str:
    # keyring's own text for a missing backend recommends plaintext storage.
    reason = "" if isinstance(exc, NoKeyringError) else f" ({exc})"
    hint = (
        " Install and unlock a Secret Service provider such as GNOME Keyring or KWallet."
        if sys.platform.startswith("linux")
        else ""
    )
    return f"Cannot use {STORE_NAME}{reason}.{hint}"


def get_secret(name: str) -> str | None:
    with _as_keyring_errors():
        return _get_secret(_store(), name)


def _get_secret(store: KeyringBackend, name: str) -> str | None:
    value = store.get_password(SERVICE_NAME, name)
    if value:
        return value

    for legacy_service in LEGACY_SERVICE_NAMES:
        value = store.get_password(legacy_service, name)
        if not value:
            continue
        try:
            set_secret(name, value)
        except KeyringError:
            # The legacy entry is still usable even if migration is denied.
            pass
        return value
    return None


def set_secret(name: str, value: str) -> None:
    if not value:
        raise ValueError(f"Refusing to store an empty value for {name}")
    with _as_keyring_errors():
        _store().set_password(SERVICE_NAME, name, value)


def _parse(api_id: str, api_hash: str, session: str, *, source: str) -> TelegramCredentials:
    try:
        parsed_api_id = int(api_id)
    except (TypeError, ValueError) as exc:
        raise CredentialError(f"The Telegram API ID in {source} is invalid.") from exc
    return TelegramCredentials(parsed_api_id, api_hash, session)


def _load_from_environment() -> TelegramCredentials | None:
    values = {name: os.environ.get(env, "").strip() for name, env in ENV_NAMES.items()}
    if not any(values.values()):
        return None
    missing = [ENV_NAMES[name] for name, value in values.items() if not value]
    if missing:
        raise CredentialError(
            "Telegram environment credentials are incomplete "
            f"(missing: {', '.join(missing)})."
        )
    return _parse(values["api_id"], values["api_hash"], values["session"], source="the environment")


def load_credentials() -> TelegramCredentials:
    from_environment = _load_from_environment()
    if from_environment is not None:
        return from_environment

    try:
        values = {name: get_secret(name) for name in ENV_NAMES}
    except KeyringError as exc:
        raise CredentialError(
            f"{store_unavailable_message(exc)} Alternatively, set "
            f"{', '.join(ENV_NAMES.values())}."
        ) from exc
    missing = [name for name, value in values.items() if not value]
    if missing:
        names = ", ".join(missing)
        raise CredentialError(
            "Telegram setup is incomplete. Run `tickertape-mcp setup` locally "
            f"(missing from {STORE_NAME}: {names})."
        )
    return _parse(values["api_id"], values["api_hash"], values["session"], source=STORE_NAME)


def store_credentials(*, api_id: int, api_hash: str, session: str) -> None:
    set_secret("api_id", str(api_id))
    set_secret("api_hash", api_hash)
    set_secret("session", session)
