"""Telegram operations used by the MCP tools.

Nothing here sends, edits, or deletes. Three rules keep the server inside
Telegram's API terms: messages handed out are marked read, as they would be in
any Telegram app; broadcast channels are left out, because a client that shows
channel content must also show Telegram's sponsored messages; and messages set
to self-destruct are never returned, so no copy outlives them.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any, AsyncIterator

from telethon import TelegramClient
from telethon.sessions import StringSession

from .keychain import load_credentials


DEFAULT_LIMIT = 50
MAX_LIMIT = 100
MAX_CONTEXT_SIDE = 50
PREVIEW_LENGTH = 240
# Global search drops channel posts and self-destructing messages, so it looks
# at up to this many times `limit` results to fill a page.
SEARCH_SCAN_FACTOR = 3


def bounded_limit(value: int | None, *, default: int = DEFAULT_LIMIT, maximum: int = MAX_LIMIT) -> int:
    if value is None:
        return default
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("limit must be an integer")
    if value < 1 or value > maximum:
        raise ValueError(f"limit must be between 1 and {maximum}")
    return value


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat()


def _text(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return str(value)


def _display_name(entity: Any) -> str | None:
    if entity is None:
        return None
    title = getattr(entity, "title", None)
    if title:
        return str(title)
    parts = [getattr(entity, "first_name", None), getattr(entity, "last_name", None)]
    name = " ".join(str(part) for part in parts if part)
    if name:
        return name
    username = getattr(entity, "username", None)
    return f"@{username}" if username else None


def _reaction_value(reaction: Any) -> str:
    emoticon = getattr(reaction, "emoticon", None)
    if emoticon:
        return str(emoticon)
    document_id = getattr(reaction, "document_id", None)
    if document_id:
        return f"custom:{document_id}"
    return type(reaction).__name__


def _reaction_metadata(message: Any) -> list[dict[str, Any]]:
    results = getattr(getattr(message, "reactions", None), "results", None) or []
    return [
        {
            "reaction": _reaction_value(getattr(item, "reaction", None)),
            "count": getattr(item, "count", 0),
            "chosen": bool(getattr(item, "chosen", False)),
        }
        for item in results
    ]


def _media_metadata(message: Any) -> dict[str, Any] | None:
    media = getattr(message, "media", None)
    if media is None:
        return None

    result: dict[str, Any] = {"type": type(media).__name__}
    file = getattr(message, "file", None)
    if file is not None:
        for key in ("name", "mime_type", "size", "ext", "width", "height", "duration"):
            value = getattr(file, key, None)
            if value is not None:
                result[key] = value

    photo = getattr(message, "photo", None)
    document = getattr(message, "document", None)
    if photo is not None:
        result["telegram_file_id"] = str(photo.id)
    elif document is not None:
        result["telegram_file_id"] = str(document.id)

    poll = getattr(message, "poll", None)
    if poll is not None:
        result["poll"] = {
            "question": _text(getattr(poll, "question", None)),
            "answers": [
                _text(getattr(answer, "text", None))
                for answer in (getattr(poll, "answers", None) or [])
            ],
            "closed": bool(getattr(poll, "closed", False)),
        }

    contact = getattr(message, "contact", None)
    if contact is not None:
        result["contact"] = {
            "first_name": getattr(contact, "first_name", None),
            "last_name": getattr(contact, "last_name", None),
            "phone_number": getattr(contact, "phone_number", None),
        }

    geo = getattr(message, "geo", None)
    if geo is not None:
        result["geo"] = {
            "latitude": getattr(geo, "lat", None),
            "longitude": getattr(geo, "long", None),
        }
    return result


def _is_broadcast_channel(entity: Any) -> bool:
    """True for one-to-many channels; groups and supergroups are not included."""
    return bool(getattr(entity, "broadcast", False))


def _self_destructs(message: Any) -> bool:
    """True for messages with an auto-delete timer or self-destructing media."""
    if getattr(message, "ttl_period", None):
        return True
    return bool(getattr(getattr(message, "media", None), "ttl_seconds", None))


async def _mark_read(client: Any, entity: Any, dialog: Any, max_id: int | None) -> bool | None:
    """Mark the chat read up to `max_id`. None means there was nothing to mark."""
    if max_id is None:
        return None
    already_read = getattr(getattr(dialog, "dialog", None), "read_inbox_max_id", None)
    if isinstance(already_read, int) and max_id <= already_read:
        return True
    try:
        return bool(await client.send_read_acknowledge(entity, max_id=max_id))
    except Exception:
        return False


@asynccontextmanager
async def telegram_client() -> AsyncIterator[TelegramClient]:
    credentials = load_credentials()
    client = TelegramClient(
        StringSession(credentials.session),
        credentials.api_id,
        credentials.api_hash,
    )
    await client.connect()
    try:
        if not await client.is_user_authorized():
            raise RuntimeError(
                "The Telegram session is missing or was revoked. Run `tickertape-mcp setup` locally."
            )
        yield client
    finally:
        await client.disconnect()


async def _resolve_chat(client: TelegramClient, chat_id: str) -> tuple[Any, Any]:
    entity, dialog = await _find_chat(client, chat_id)
    if _is_broadcast_channel(entity):
        raise ValueError(
            f"{dialog.name!r} is a broadcast channel. Channels are not available "
            "through this server."
        )
    return entity, dialog


async def _find_chat(client: TelegramClient, chat_id: str) -> tuple[Any, Any]:
    value = str(chat_id).strip()
    if not value:
        raise ValueError("chat_id cannot be empty")

    numeric_id: int | None
    try:
        numeric_id = int(value)
    except ValueError:
        numeric_id = None

    normalized = value.removeprefix("@").casefold()
    title_matches: list[Any] = []
    async for dialog in client.iter_dialogs(limit=None):
        if numeric_id is not None and dialog.id == numeric_id:
            return dialog.entity, dialog
        username = getattr(dialog.entity, "username", None)
        if username and str(username).casefold() == normalized:
            return dialog.entity, dialog
        if str(dialog.name).casefold() == normalized:
            title_matches.append(dialog)

    if len(title_matches) == 1:
        match = title_matches[0]
        return match.entity, match
    if len(title_matches) > 1:
        ids = ", ".join(str(dialog.id) for dialog in title_matches[:10])
        raise ValueError(f"Multiple chats match {chat_id!r}; use one of these chat IDs: {ids}")
    raise ValueError(f"No Telegram chat matched {chat_id!r}")


async def serialize_message(message: Any, *, chat_id: int | None = None, chat_name: str | None = None) -> dict[str, Any]:
    sender = await message.get_sender()
    reply = getattr(message, "reply_to", None)
    sender_id = getattr(message, "sender_id", None)
    peer_id = chat_id if chat_id is not None else getattr(message, "chat_id", None)
    grouped_id = getattr(message, "grouped_id", None)
    return {
        "chat_id": str(peer_id) if peer_id is not None else None,
        "chat_name": chat_name,
        "message_id": message.id,
        "date": _iso(getattr(message, "date", None)),
        "edited_at": _iso(getattr(message, "edit_date", None)),
        "sender": {
            "id": str(sender_id) if sender_id is not None else None,
            "name": _display_name(sender),
            "username": getattr(sender, "username", None) if sender is not None else None,
        },
        "text": getattr(message, "raw_text", None) or "",
        "outgoing": bool(getattr(message, "out", False)),
        "reply_to_message_id": getattr(reply, "reply_to_msg_id", None),
        "topic_root_message_id": getattr(reply, "reply_to_top_id", None),
        "grouped_id": str(grouped_id) if grouped_id is not None else None,
        "views": getattr(message, "views", None),
        "forwards": getattr(message, "forwards", None),
        "pinned": bool(getattr(message, "pinned", False)),
        "mentioned": bool(getattr(message, "mentioned", False)),
        "reactions": _reaction_metadata(message),
        "attachment": _media_metadata(message),
    }


async def account_status() -> dict[str, Any]:
    async with telegram_client() as client:
        me = await client.get_me()
        return {
            "authorized": True,
            "account": {
                "id": str(me.id),
                "name": _display_name(me),
                "username": getattr(me, "username", None),
            },
            "scope": (
                "cloud chats visible to this Telegram account, except broadcast "
                "channels and self-destructing messages"
            ),
            "writes_exposed": False,
            "marks_messages_read": True,
            "attachment_downloads_exposed": False,
        }


async def list_chats(*, limit: int = DEFAULT_LIMIT, query: str | None = None) -> dict[str, Any]:
    limit = bounded_limit(limit)
    needle = query.casefold().strip() if query else None
    items: list[dict[str, Any]] = []
    async with telegram_client() as client:
        async for dialog in client.iter_dialogs(limit=None):
            if _is_broadcast_channel(dialog.entity):
                continue
            username = getattr(dialog.entity, "username", None)
            haystack = f"{dialog.name} {username or ''}".casefold()
            if needle and needle not in haystack:
                continue
            last_message = getattr(dialog, "message", None)
            preview = ""
            if last_message is not None and not _self_destructs(last_message):
                preview = (getattr(last_message, "raw_text", None) or "")[:PREVIEW_LENGTH]
            items.append(
                {
                    "chat_id": str(dialog.id),
                    "name": dialog.name,
                    "username": username,
                    "kind": type(dialog.entity).__name__,
                    "is_user": bool(dialog.is_user),
                    "is_group": bool(dialog.is_group),
                    "is_channel": bool(dialog.is_channel),
                    "archived": getattr(dialog, "folder_id", None) == 1,
                    "pinned": bool(getattr(dialog, "pinned", False)),
                    "unread_count": getattr(dialog, "unread_count", 0),
                    "unread_mentions_count": getattr(dialog, "unread_mentions_count", 0),
                    "last_message_id": getattr(last_message, "id", None),
                    "last_message_date": _iso(getattr(last_message, "date", None)),
                    "last_message_preview": preview,
                }
            )
            if len(items) >= limit:
                break
    return {
        "chats": items,
        "count": len(items),
        "limit": limit,
        "query": query,
        "excluded": "broadcast channels",
    }


async def get_chat(chat_id: str) -> dict[str, Any]:
    async with telegram_client() as client:
        entity, dialog = await _resolve_chat(client, chat_id)
        return {
            "chat_id": str(dialog.id),
            "name": dialog.name,
            "username": getattr(entity, "username", None),
            "kind": type(entity).__name__,
            "is_user": bool(dialog.is_user),
            "is_group": bool(dialog.is_group),
            "is_channel": bool(dialog.is_channel),
            "archived": getattr(dialog, "folder_id", None) == 1,
            "unread_count": getattr(dialog, "unread_count", 0),
            "participants_count": getattr(entity, "participants_count", None),
            "created_at": _iso(getattr(entity, "date", None)),
            "about": getattr(entity, "about", None),
        }


async def read_messages(
    *, chat_id: str, limit: int = DEFAULT_LIMIT, before_message_id: int | None = None
) -> dict[str, Any]:
    limit = bounded_limit(limit)
    if before_message_id is not None and before_message_id < 1:
        raise ValueError("before_message_id must be a positive integer")
    messages: list[dict[str, Any]] = []
    next_before: int | None = None
    omitted = 0
    async with telegram_client() as client:
        entity, dialog = await _resolve_chat(client, chat_id)
        async for message in client.iter_messages(
            entity,
            limit=limit,
            offset_id=before_message_id or 0,
        ):
            next_before = message.id
            if _self_destructs(message):
                omitted += 1
                continue
            messages.append(
                await serialize_message(message, chat_id=dialog.id, chat_name=dialog.name)
            )
        newest = max((item["message_id"] for item in messages), default=None)
        marked_read = await _mark_read(client, entity, dialog, newest)
    return {
        "chat": {"chat_id": str(dialog.id), "name": dialog.name},
        "messages": messages,
        "order": "newest_first",
        "next_before_message_id": next_before,
        "omitted_self_destructing": omitted,
        "marked_read": marked_read,
    }


async def search_messages(
    *, query: str, chat_id: str | None = None, limit: int = DEFAULT_LIMIT
) -> dict[str, Any]:
    limit = bounded_limit(limit)
    query = query.strip()
    if not query:
        raise ValueError("query cannot be empty")
    messages: list[dict[str, Any]] = []
    omitted = 0
    async with telegram_client() as client:
        entity = None
        dialog = None
        if chat_id is not None:
            entity, dialog = await _resolve_chat(client, chat_id)
        async for message in client.iter_messages(
            entity, search=query, limit=limit * SEARCH_SCAN_FACTOR
        ):
            if len(messages) >= limit:
                break
            if _self_destructs(message):
                omitted += 1
                continue
            current_chat_id = dialog.id if dialog is not None else getattr(message, "chat_id", None)
            current_chat_name = dialog.name if dialog is not None else None
            if dialog is None:
                try:
                    current_chat = await message.get_chat()
                except Exception:
                    current_chat = None
                # A channel post whose channel cannot be identified is treated
                # as a broadcast, so that channel content never slips through.
                unidentified = current_chat is None and getattr(message, "is_channel", False)
                if unidentified or _is_broadcast_channel(current_chat):
                    omitted += 1
                    continue
                current_chat_name = _display_name(current_chat)
            messages.append(
                await serialize_message(
                    message,
                    chat_id=current_chat_id,
                    chat_name=current_chat_name,
                )
            )
    return {
        "query": query,
        "chat_id": chat_id,
        "messages": messages,
        "count": len(messages),
        "order": "newest_first",
        "omitted": omitted,
    }


async def get_message_context(
    *, chat_id: str, message_id: int, before: int = 10, after: int = 10
) -> dict[str, Any]:
    before = bounded_limit(before, default=10, maximum=MAX_CONTEXT_SIDE)
    after = bounded_limit(after, default=10, maximum=MAX_CONTEXT_SIDE)
    if message_id < 1:
        raise ValueError("message_id must be a positive integer")

    async with telegram_client() as client:
        entity, dialog = await _resolve_chat(client, chat_id)
        target = await client.get_messages(entity, ids=message_id)
        if target is None:
            raise ValueError(f"Message {message_id} was not found in chat {dialog.name!r}")
        if _self_destructs(target):
            raise ValueError(
                f"Message {message_id} is set to self-destruct and is not available "
                "through this server."
            )

        older_raw = [
            message
            async for message in client.iter_messages(entity, limit=before, offset_id=message_id)
        ]
        newer_raw = [
            message
            async for message in client.iter_messages(
                entity,
                limit=after,
                min_id=message_id,
                reverse=True,
            )
        ]
        ordered = list(reversed(older_raw)) + [target] + newer_raw
        visible = [message for message in ordered if not _self_destructs(message)]
        messages = [
            await serialize_message(message, chat_id=dialog.id, chat_name=dialog.name)
            for message in visible
        ]
        newest = max(message.id for message in visible)
        marked_read = await _mark_read(client, entity, dialog, newest)
    return {
        "chat": {"chat_id": str(dialog.id), "name": dialog.name},
        "target_message_id": message_id,
        "messages": messages,
        "order": "oldest_first",
        "omitted_self_destructing": len(ordered) - len(visible),
        "marked_read": marked_read,
    }
