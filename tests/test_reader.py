from __future__ import annotations

from types import SimpleNamespace

import pytest

from telegram_codex_mcp.reader import (
    _display_name,
    _media_metadata,
    _reaction_metadata,
    bounded_limit,
    serialize_message,
)


def test_bounded_limit_accepts_valid_values() -> None:
    assert bounded_limit(None) == 50
    assert bounded_limit(1) == 1
    assert bounded_limit(100) == 100


@pytest.mark.parametrize("value", [0, -1, 101, True, "10"])
def test_bounded_limit_rejects_invalid_values(value) -> None:
    with pytest.raises(ValueError):
        bounded_limit(value)


def test_display_name_prefers_title_then_person_name() -> None:
    assert _display_name(SimpleNamespace(title="A Group")) == "A Group"
    person = SimpleNamespace(title=None, first_name="Ada", last_name="Lovelace", username="ada")
    assert _display_name(person) == "Ada Lovelace"


def test_media_metadata_does_not_include_content() -> None:
    message = SimpleNamespace(
        media=SimpleNamespace(),
        file=SimpleNamespace(
            name="report.pdf",
            mime_type="application/pdf",
            size=1234,
            ext=".pdf",
            width=None,
            height=None,
            duration=None,
        ),
        photo=None,
        document=SimpleNamespace(id=42),
        poll=None,
        contact=None,
        geo=None,
    )
    metadata = _media_metadata(message)
    assert metadata["name"] == "report.pdf"
    assert metadata["telegram_file_id"] == "42"
    assert "content" not in metadata


def test_reaction_metadata_is_summarized() -> None:
    message = SimpleNamespace(
        reactions=SimpleNamespace(
            results=[
                SimpleNamespace(
                    reaction=SimpleNamespace(emoticon="👍", document_id=None),
                    count=3,
                    chosen=True,
                )
            ]
        )
    )
    assert _reaction_metadata(message) == [
        {"reaction": "👍", "count": 3, "chosen": True}
    ]


@pytest.mark.asyncio
async def test_serialize_message_keeps_missing_group_id_null() -> None:
    class Message(SimpleNamespace):
        async def get_sender(self):
            return None

    message = Message(
        id=7,
        date=None,
        edit_date=None,
        sender_id=None,
        chat_id=12,
        reply_to=None,
        grouped_id=None,
        raw_text="hello",
        out=False,
        views=None,
        forwards=None,
        pinned=False,
        mentioned=False,
        reactions=None,
        media=None,
    )
    result = await serialize_message(message)
    assert result["grouped_id"] is None
