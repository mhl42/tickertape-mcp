"""Small macOS Keychain wrapper.

No Telegram credential is written to a file or accepted as an MCP argument.
"""

from __future__ import annotations

from dataclasses import dataclass

import keyring
from keyring.errors import KeyringError


SERVICE_NAME = "io.github.stbeyer.telegram-mcp"
LEGACY_SERVICE_NAMES = ("com.openai.codex.telegram-mcp",)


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


def load_credentials() -> TelegramCredentials:
    api_id = get_secret("api_id")
    api_hash = get_secret("api_hash")
    session = get_secret("session")
    missing = [
        name
        for name, value in (
            ("api_id", api_id),
            ("api_hash", api_hash),
            ("session", session),
        )
        if not value
    ]
    if missing:
        names = ", ".join(missing)
        raise CredentialError(
            "Telegram setup is incomplete. Run `telegram-mcp setup` locally "
            f"(missing Keychain items: {names})."
        )
    try:
        parsed_api_id = int(api_id)
    except (TypeError, ValueError) as exc:
        raise CredentialError("The Telegram API ID in Keychain is invalid.") from exc
    return TelegramCredentials(parsed_api_id, api_hash, session)


def store_credentials(*, api_id: int, api_hash: str, session: str) -> None:
    set_secret("api_id", str(api_id))
    set_secret("api_hash", api_hash)
    set_secret("session", session)
