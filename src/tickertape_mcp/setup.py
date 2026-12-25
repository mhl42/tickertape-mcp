"""Interactive, local Telegram authorization flow."""

from __future__ import annotations

import asyncio
import getpass
import sys

from telethon import TelegramClient
from telethon.errors import SessionPasswordNeededError
from telethon.sessions import StringSession

from keyring.errors import KeyringError

from .keychain import (
    ENV_NAMES,
    STORE_NAME,
    check_store,
    get_secret,
    store_credentials,
    store_unavailable_message,
)


def _stored(name: str) -> str | None:
    """Read a stored credential, treating a missing credential store as empty."""
    try:
        return get_secret(name)
    except KeyringError:
        return None


def _prompt_api_credentials() -> tuple[int, str]:
    existing_id = _stored("api_id")
    existing_hash = _stored("api_hash")
    if existing_id and existing_hash:
        reuse = input(f"Reuse Telegram API credentials already in {STORE_NAME}? [Y/n]: ").strip()
        if reuse.lower() not in {"n", "no"}:
            try:
                return int(existing_id), existing_hash
            except ValueError:
                print("The stored API ID is invalid; enter it again.", file=sys.stderr)

    while True:
        raw_api_id = input("Telegram API ID: ").strip()
        try:
            api_id = int(raw_api_id)
            if api_id <= 0:
                raise ValueError
            break
        except ValueError:
            print("API ID must be a positive integer.", file=sys.stderr)

    api_hash = getpass.getpass("Telegram API hash (hidden): ").strip()
    if not api_hash:
        raise SystemExit("API hash cannot be empty.")
    return api_id, api_hash


def _print_environment(*, api_id: int, api_hash: str, session: str) -> None:
    print("\nStore these as secrets on the host that runs `tickertape-mcp serve --http`.")
    print("The session grants full access to this Telegram account: do not paste")
    print("it into an AI chat, a repository, or a shared document.\n")
    print(f"{ENV_NAMES['api_id']}={api_id}")
    print(f"{ENV_NAMES['api_hash']}={api_hash}")
    print(f"{ENV_NAMES['session']}={session}")
    print("\nRevoke it at any time in Telegram under Settings > Devices.")


async def _authorize(*, export_env: bool = False) -> None:
    print("Tickertape setup")
    if export_env:
        print("This creates a separate Telegram session for a hosted server.")
        print(f"Any session already stored in {STORE_NAME} is left unchanged.")
    else:
        print(f"Credentials stay in this local prompt and {STORE_NAME}.")
        # Find out before the login, which would leave an unused session behind.
        try:
            check_store()
        except KeyringError as exc:
            raise SystemExit(store_unavailable_message(exc)) from None
    print("Create an API application first at https://my.telegram.org\n")

    api_id, api_hash = _prompt_api_credentials()
    # A hosted server needs its own session: Telegram can invalidate one that
    # is used from two machines at the same time.
    existing_session = "" if export_env else (_stored("session") or "")
    client = TelegramClient(StringSession(existing_session), api_id, api_hash)

    await client.connect()
    try:
        if not await client.is_user_authorized():
            phone = input("Telegram phone number, including country code: ").strip()
            if not phone:
                raise SystemExit("Phone number cannot be empty.")
            sent = await client.send_code_request(phone)
            code = getpass.getpass("Telegram login code (hidden): ").strip()
            try:
                await client.sign_in(
                    phone=phone,
                    code=code,
                    phone_code_hash=sent.phone_code_hash,
                )
            except SessionPasswordNeededError:
                password = getpass.getpass("Telegram 2FA password (hidden): ")
                await client.sign_in(password=password)

        me = await client.get_me()
        session = client.session.save()
        if not session:
            raise RuntimeError("Telegram did not produce a reusable session.")
        if not export_env:
            store_credentials(api_id=api_id, api_hash=api_hash, session=session)
        display_name = " ".join(
            part for part in (getattr(me, "first_name", None), getattr(me, "last_name", None)) if part
        )
        username = getattr(me, "username", None)
        identity = display_name or (f"@{username}" if username else str(me.id))
        print(f"\nAuthorized Telegram account: {identity} (ID {me.id})")
        if export_env:
            _print_environment(api_id=api_id, api_hash=api_hash, session=session)
        else:
            print(f"API credentials and the session are stored in {STORE_NAME}.")
        print("No messages were copied or archived.")
    finally:
        await client.disconnect()


def main(*, export_env: bool = False) -> None:
    try:
        asyncio.run(_authorize(export_env=export_env))
    except KeyboardInterrupt:
        raise SystemExit("\nSetup cancelled.") from None


if __name__ == "__main__":
    main()
