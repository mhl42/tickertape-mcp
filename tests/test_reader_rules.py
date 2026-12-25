"""The rules that keep the tools inside Telegram's API terms."""

from __future__ import annotations

from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest

from tickertape_mcp import reader, server


class FakeMessage(SimpleNamespace):
    async def get_sender(self):
        return None

    async def get_chat(self):
        return self.chat


def message(message_id: int, text: str = "hello", **overrides) -> FakeMessage:
    fields = dict(
        id=message_id,
        date=None,
        edit_date=None,
        sender_id=None,
        chat_id=None,
        chat=None,
        reply_to=None,
        grouped_id=None,
        raw_text=text,
        out=False,
        views=None,
        forwards=None,
        pinned=False,
        mentioned=False,
        reactions=None,
        media=None,
        ttl_period=None,
        is_channel=False,
    )
    fields.update(overrides)
    return FakeMessage(**fields)


def dialog(dialog_id: int, name: str, *, broadcast: bool = False, read_up_to: int = 0, last=None):
    return SimpleNamespace(
        id=dialog_id,
        name=name,
        entity=SimpleNamespace(username=None, broadcast=broadcast, title=name),
        dialog=SimpleNamespace(read_inbox_max_id=read_up_to),
        message=last,
        is_user=not broadcast,
        is_group=False,
        is_channel=broadcast,
        folder_id=None,
        pinned=False,
        unread_count=0,
        unread_mentions_count=0,
    )


class FakeClient:
    def __init__(self, dialogs, messages=(), *, acknowledge_fails: bool = False):
        self.dialogs = list(dialogs)
        self.messages = list(messages)  # newest first, as Telegram returns them
        self.acknowledged: list[int] = []
        self.acknowledge_fails = acknowledge_fails
        self.requested_limits: list[int] = []

    async def iter_dialogs(self, limit=None):
        for item in self.dialogs:
            yield item

    async def iter_messages(self, entity, limit=None, offset_id=0, search=None, min_id=0, reverse=False):
        self.requested_limits.append(limit)
        items = self.messages
        if offset_id:
            items = [item for item in items if item.id < offset_id]
        if min_id:
            items = [item for item in items if item.id > min_id]
        if reverse:
            items = list(reversed(items))
        for item in items[:limit]:
            yield item

    async def get_messages(self, entity, ids):
        return next((item for item in self.messages if item.id == ids), None)

    async def send_read_acknowledge(self, entity, max_id):
        if self.acknowledge_fails:
            raise RuntimeError("Telegram refused")
        self.acknowledged.append(max_id)
        return True


@pytest.fixture
def use_client(monkeypatch):
    def install(client: FakeClient) -> FakeClient:
        @asynccontextmanager
        async def fake_client():
            yield client

        monkeypatch.setattr(reader, "telegram_client", fake_client)
        return client

    return install


# Broadcast channels


@pytest.mark.asyncio
async def test_channels_are_not_listed(use_client) -> None:
    use_client(FakeClient([dialog(1, "Friends"), dialog(2, "News", broadcast=True)]))
    result = await reader.list_chats()
    assert [chat["name"] for chat in result["chats"]] == ["Friends"]


@pytest.mark.asyncio
@pytest.mark.parametrize("chat_id", ["2", "News"])
async def test_channels_cannot_be_opened(use_client, chat_id) -> None:
    client = use_client(FakeClient([dialog(2, "News", broadcast=True)], [message(5)]))
    for call in (
        reader.get_chat(chat_id),
        reader.read_messages(chat_id=chat_id),
        reader.search_messages(query="x", chat_id=chat_id),
        reader.get_message_context(chat_id=chat_id, message_id=5),
    ):
        with pytest.raises(ValueError, match="broadcast channel"):
            await call
    assert client.acknowledged == []


@pytest.mark.asyncio
async def test_global_search_leaves_out_channel_posts(use_client) -> None:
    group = SimpleNamespace(title="Friends", broadcast=False)
    channel = SimpleNamespace(title="News", broadcast=True)
    use_client(
        FakeClient(
            [],
            [
                message(9, "from a channel", chat=channel, is_channel=True),
                message(8, "from a group", chat=group),
                message(7, "channel unknown", chat=None, is_channel=True),
            ],
        )
    )
    result = await reader.search_messages(query="from")
    assert [item["text"] for item in result["messages"]] == ["from a group"]
    assert result["omitted"] == 2


@pytest.mark.asyncio
async def test_global_search_fills_the_page_past_omitted_results(use_client) -> None:
    group = SimpleNamespace(title="Friends", broadcast=False)
    channel = SimpleNamespace(title="News", broadcast=True)
    posts = [message(20 - n, chat=channel, is_channel=True) for n in range(3)]
    kept = [message(10 - n, chat=group) for n in range(3)]
    client = use_client(FakeClient([], posts + kept))
    result = await reader.search_messages(query="hello", limit=2)
    assert [item["message_id"] for item in result["messages"]] == [10, 9]
    assert client.requested_limits == [2 * reader.SEARCH_SCAN_FACTOR]


# Read status


@pytest.mark.asyncio
async def test_reading_a_chat_marks_the_returned_messages_read(use_client) -> None:
    client = use_client(FakeClient([dialog(1, "Friends")], [message(12), message(11), message(10)]))
    result = await reader.read_messages(chat_id="1", limit=2)
    assert [item["message_id"] for item in result["messages"]] == [12, 11]
    assert client.acknowledged == [12]
    assert result["marked_read"] is True


@pytest.mark.asyncio
async def test_already_read_messages_are_not_acknowledged_again(use_client) -> None:
    client = use_client(FakeClient([dialog(1, "Friends", read_up_to=12)], [message(12)]))
    result = await reader.read_messages(chat_id="1")
    assert client.acknowledged == []
    assert result["marked_read"] is True


@pytest.mark.asyncio
async def test_a_failed_acknowledgement_is_reported(use_client) -> None:
    use_client(FakeClient([dialog(1, "Friends")], [message(12)], acknowledge_fails=True))
    result = await reader.read_messages(chat_id="1")
    assert len(result["messages"]) == 1
    assert result["marked_read"] is False


@pytest.mark.asyncio
async def test_an_empty_page_marks_nothing(use_client) -> None:
    client = use_client(FakeClient([dialog(1, "Friends")], []))
    result = await reader.read_messages(chat_id="1")
    assert client.acknowledged == []
    assert result["marked_read"] is None


@pytest.mark.asyncio
async def test_message_context_marks_the_shown_messages_read(use_client) -> None:
    client = use_client(
        FakeClient([dialog(1, "Friends")], [message(13), message(12), message(11), message(10)])
    )
    result = await reader.get_message_context(chat_id="1", message_id=11, before=1, after=1)
    assert [item["message_id"] for item in result["messages"]] == [10, 11, 12]
    assert client.acknowledged == [12]


@pytest.mark.asyncio
async def test_listing_and_searching_mark_nothing_read(use_client) -> None:
    client = use_client(FakeClient([dialog(1, "Friends", last=message(12))], [message(12)]))
    await reader.list_chats()
    await reader.get_chat("1")
    await reader.search_messages(query="hello", chat_id="1")
    assert client.acknowledged == []


def test_tools_that_mark_read_are_not_declared_read_only() -> None:
    declared = {tool.__name__: annotations.readOnlyHint for tool, annotations in server.TOOLS}
    assert declared == {
        "telegram_account_status": True,
        "telegram_list_chats": True,
        "telegram_get_chat": True,
        "telegram_read_messages": False,
        "telegram_search_messages": True,
        "telegram_get_message_context": False,
    }
    assert all(annotations.destructiveHint is False for _, annotations in server.TOOLS)


# Self-destructing messages


def self_destructing(message_id: int, *, media: bool = False) -> FakeMessage:
    if media:
        return message(message_id, "secret", media=SimpleNamespace(ttl_seconds=10), file=None)
    return message(message_id, "secret", ttl_period=86400)


@pytest.mark.asyncio
@pytest.mark.parametrize("media", [False, True])
async def test_self_destructing_messages_are_not_returned(use_client, media) -> None:
    client = use_client(
        FakeClient(
            [dialog(1, "Friends")],
            [self_destructing(12, media=media), message(11, "kept"), self_destructing(10, media=media)],
        )
    )
    result = await reader.read_messages(chat_id="1")
    assert [item["text"] for item in result["messages"]] == ["kept"]
    assert result["omitted_self_destructing"] == 2
    # Paging continues past the omitted message, and it is not marked read.
    assert result["next_before_message_id"] == 10
    assert client.acknowledged == [11]


@pytest.mark.asyncio
async def test_self_destructing_messages_are_not_found_by_search(use_client) -> None:
    use_client(FakeClient([dialog(1, "Friends")], [self_destructing(12), message(11, "kept")]))
    result = await reader.search_messages(query="e", chat_id="1")
    assert [item["text"] for item in result["messages"]] == ["kept"]
    assert result["omitted"] == 1


@pytest.mark.asyncio
async def test_self_destructing_messages_are_left_out_of_context(use_client) -> None:
    client = use_client(
        FakeClient([dialog(1, "Friends")], [self_destructing(12), message(11, "kept"), message(10)])
    )
    result = await reader.get_message_context(chat_id="1", message_id=11, before=1, after=1)
    assert [item["message_id"] for item in result["messages"]] == [10, 11]
    assert result["omitted_self_destructing"] == 1
    assert client.acknowledged == [11]
    with pytest.raises(ValueError, match="self-destruct"):
        await reader.get_message_context(chat_id="1", message_id=12)


@pytest.mark.asyncio
async def test_chat_list_does_not_preview_a_self_destructing_message(use_client) -> None:
    use_client(
        FakeClient([dialog(1, "Friends", last=self_destructing(12)), dialog(2, "Family", last=message(3, "hi"))])
    )
    result = await reader.list_chats()
    assert [chat["last_message_preview"] for chat in result["chats"]] == ["", "hi"]
