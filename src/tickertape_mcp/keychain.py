"""Telegram credential storage.

Locally the credentials live in macOS Keychain. A hosted deployment has no
Keychain, so it supplies them through environment variables backed by the
host's secret store. No Telegram credential is written to a file or accepted
as an MCP argument.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

import keyring
from keyring.errors import KeyringError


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


class CredentialError(RuntimeError):
    """Raised when the local Telegram authorization has not been completed."""


@dataclass(frozen=True)
class TelegramCredentials:
    api_id: int
    api_hash: str
    session: str


def get_secret(name: str) -> str | None:
    value = keyring.get_password(SERVICE_NAME, name)
    if value:
        return value

    for legacy_service in LEGACY_SERVICE_NAMES:
        value = keyring.get_password(legacy_service, name)
        if not value:
            continue
        try:
            keyring.set_password(SERVICE_NAME, name, value)
        except KeyringError:
            # The legacy entry is still usable even if migration is denied.
            pass
        return value
    return None


def set_secret(name: str, value: str) -> None:
    if not value:
        raise ValueError(f"Refusing to store an empty Keychain value for {name}")
    keyring.set_password(SERVICE_NAME, name, value)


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
            "No system keychain is available. Set "
            f"{', '.join(ENV_NAMES.values())} instead."
        ) from exc
    missing = [name for name, value in values.items() if not value]
    if missing:
        names = ", ".join(missing)
        raise CredentialError(
            "Telegram setup is incomplete. Run `tickertape-mcp setup` locally "
            f"(missing Keychain items: {names})."
        )
    return _parse(values["api_id"], values["api_hash"], values["session"], source="Keychain")


def store_credentials(*, api_id: int, api_hash: str, session: str) -> None:
    set_secret("api_id", str(api_id))
    set_secret("api_hash", api_hash)
    set_secret("session", session)
