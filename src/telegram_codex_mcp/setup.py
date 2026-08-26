"""Interactive, local Telegram authorization flow."""

from __future__ import annotations

import asyncio
import getpass
import sys

from telethon import TelegramClient
from telethon.errors import SessionPasswordNeededError
from telethon.sessions import StringSession

from .keychain import get_secret, store_credentials


def _prompt_api_credentials() -> tuple[int, str]:
    existing_id = get_secret("api_id")
    existing_hash = get_secret("api_hash")
    if existing_id and existing_hash:
        reuse = input("Reuse Telegram API credentials already in Keychain? [Y/n]: ").strip()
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


async def _authorize() -> None:
    print("Telegram → Codex read-only MCP setup")
    print("Credentials stay in this local prompt and macOS Keychain.")
    print("Create an API application first at https://my.telegram.org\n")

    api_id, api_hash = _prompt_api_credentials()
    existing_session = get_secret("session") or ""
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
        store_credentials(api_id=api_id, api_hash=api_hash, session=session)
        display_name = " ".join(
            part for part in (getattr(me, "first_name", None), getattr(me, "last_name", None)) if part
        )
        username = getattr(me, "username", None)
        identity = display_name or (f"@{username}" if username else str(me.id))
        print(f"\nAuthorized Telegram account: {identity} (ID {me.id})")
        print("API credentials and the session are stored in macOS Keychain.")
        print("No messages were copied or archived.")
    finally:
        await client.disconnect()


def main() -> None:
    try:
        asyncio.run(_authorize())
    except KeyboardInterrupt:
        raise SystemExit("\nSetup cancelled.") from None


if __name__ == "__main__":
    main()
