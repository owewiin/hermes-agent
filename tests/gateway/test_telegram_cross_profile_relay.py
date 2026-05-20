import asyncio
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest


def _ensure_telegram_mock():
    if "telegram" in sys.modules and hasattr(sys.modules["telegram"], "__file__"):
        return
    mod = MagicMock()
    mod.ext.ContextTypes.DEFAULT_TYPE = type(None)
    mod.constants.ParseMode.MARKDOWN_V2 = "MarkdownV2"
    mod.constants.ChatType.GROUP = "group"
    mod.constants.ChatType.SUPERGROUP = "supergroup"
    mod.constants.ChatType.CHANNEL = "channel"
    mod.constants.ChatType.PRIVATE = "private"
    for name in ("telegram", "telegram.ext", "telegram.constants", "telegram.request"):
        sys.modules.setdefault(name, mod)


_ensure_telegram_mock()

from gateway.config import PlatformConfig
from gateway.platforms.telegram import TelegramAdapter
from gateway.telegram_cross_profile import (
    LocalTelegramBot,
    extract_leading_telegram_mention,
    is_probably_group_chat_id,
    maybe_relay_from_outgoing_message,
)


class TestTelegramCrossProfileHelpers:
    def test_extract_leading_telegram_mention(self):
        assert extract_leading_telegram_mention("@Chanidev_bot hi there") == ("chanidev_bot", "hi there")
        assert extract_leading_telegram_mention("  @Chanidev_bot: hi there") == ("chanidev_bot", "hi there")
        assert extract_leading_telegram_mention("hello @Chanidev_bot") is None

    def test_group_chat_id_detection(self):
        assert is_probably_group_chat_id("-100123") is True
        assert is_probably_group_chat_id(-42) is True
        assert is_probably_group_chat_id("5580604799") is False


@pytest.mark.asyncio
async def test_maybe_relay_from_outgoing_message_triggers_for_local_bot(monkeypatch):
    async def fake_discover(*, force_refresh=False):
        return {
            "chanidev_bot": LocalTelegramBot(
                username="chanidev_bot",
                profile_name="chanidev",
                hermes_home=SimpleNamespace(),
                token="TOKEN2",
                bot_id=2,
            )
        }

    sent = {}

    async def fake_reply(profile_name, prompt):
        assert profile_name == "chanidev"
        assert "@sourcebot" in prompt
        assert "please handle this" in prompt
        return "relay reply"

    async def fake_send(token, *, chat_id, text, reply_to_message_id=None, message_thread_id=None):
        sent.update(
            token=token,
            chat_id=chat_id,
            text=text,
            reply_to_message_id=reply_to_message_id,
            message_thread_id=message_thread_id,
        )

    monkeypatch.setattr("gateway.telegram_cross_profile.discover_local_telegram_bots", fake_discover)
    monkeypatch.setattr("gateway.telegram_cross_profile._run_profile_reply", fake_reply)
    monkeypatch.setattr("gateway.telegram_cross_profile._send_via_token", fake_send)

    result = await maybe_relay_from_outgoing_message(
        source_bot_username="sourcebot",
        chat_id="-100123",
        content="@chanidev_bot please handle this",
        sent_message_id="321",
        message_thread_id="88",
    )

    assert result is True
    assert sent == {
        "token": "TOKEN2",
        "chat_id": "-100123",
        "text": "relay reply",
        "reply_to_message_id": None,
        "message_thread_id": "88",
    }


@pytest.mark.asyncio
async def test_maybe_relay_from_outgoing_message_ignores_unknown_or_dm(monkeypatch):
    async def fake_discover(*, force_refresh=False):
        return {}

    monkeypatch.setattr("gateway.telegram_cross_profile.discover_local_telegram_bots", fake_discover)

    assert await maybe_relay_from_outgoing_message(
        source_bot_username="sourcebot",
        chat_id="5580604799",
        content="@chanidev_bot hi",
        sent_message_id="1",
    ) is False
    assert await maybe_relay_from_outgoing_message(
        source_bot_username="sourcebot",
        chat_id="-100123",
        content="hello there",
        sent_message_id="1",
    ) is False
    assert await maybe_relay_from_outgoing_message(
        source_bot_username="sourcebot",
        chat_id="-100123",
        content="@unknownbot hi",
        sent_message_id="1",
    ) is False


@pytest.mark.asyncio
async def test_maybe_relay_from_outgoing_message_skips_reply_to_for_cross_bot_relay(monkeypatch):
    async def fake_discover(*, force_refresh=False):
        return {
            "chanidev_bot": LocalTelegramBot(
                username="chanidev_bot",
                profile_name="chanidev",
                hermes_home=SimpleNamespace(),
                token="TOKEN2",
                bot_id=2,
            )
        }

    calls = []

    async def fake_reply(profile_name, prompt):
        return "relay reply"

    async def fake_send(token, *, chat_id, text, reply_to_message_id=None, message_thread_id=None):
        calls.append(
            {
                "token": token,
                "chat_id": chat_id,
                "text": text,
                "reply_to_message_id": reply_to_message_id,
                "message_thread_id": message_thread_id,
            }
        )

    monkeypatch.setattr("gateway.telegram_cross_profile.discover_local_telegram_bots", fake_discover)
    monkeypatch.setattr("gateway.telegram_cross_profile._run_profile_reply", fake_reply)
    monkeypatch.setattr("gateway.telegram_cross_profile._send_via_token", fake_send)

    result = await maybe_relay_from_outgoing_message(
        source_bot_username="sourcebot",
        chat_id="-100123",
        content="@chanidev_bot please handle this",
        sent_message_id="321",
        message_thread_id="88",
    )

    assert result is True
    assert calls == [
        {
            "token": "TOKEN2",
            "chat_id": "-100123",
            "text": "relay reply",
            "reply_to_message_id": None,
            "message_thread_id": "88",
        }
    ]


@pytest.mark.asyncio
async def test_maybe_relay_from_outgoing_message_omits_general_topic_thread_id(monkeypatch):
    async def fake_discover(*, force_refresh=False):
        return {
            "chanidev_bot": LocalTelegramBot(
                username="chanidev_bot",
                profile_name="chanidev",
                hermes_home=SimpleNamespace(),
                token="TOKEN2",
                bot_id=2,
            )
        }

    calls = []

    async def fake_reply(profile_name, prompt):
        return "relay reply"

    async def fake_send(token, *, chat_id, text, reply_to_message_id=None, message_thread_id=None):
        calls.append(
            {
                "token": token,
                "chat_id": chat_id,
                "text": text,
                "reply_to_message_id": reply_to_message_id,
                "message_thread_id": message_thread_id,
            }
        )

    monkeypatch.setattr("gateway.telegram_cross_profile.discover_local_telegram_bots", fake_discover)
    monkeypatch.setattr("gateway.telegram_cross_profile._run_profile_reply", fake_reply)
    monkeypatch.setattr("gateway.telegram_cross_profile._send_via_token", fake_send)

    result = await maybe_relay_from_outgoing_message(
        source_bot_username="sourcebot",
        chat_id="-100123",
        content="@chanidev_bot please handle this",
        sent_message_id="321",
        message_thread_id="1",
    )

    assert result is True
    assert calls == [
        {
            "token": "TOKEN2",
            "chat_id": "-100123",
            "text": "relay reply",
            "reply_to_message_id": None,
            "message_thread_id": None,
        }
    ]


@pytest.mark.asyncio
async def test_telegram_adapter_send_schedules_local_relay(monkeypatch):
    adapter = TelegramAdapter(PlatformConfig(enabled=True, token="test-token"))
    adapter._bot = MagicMock(username="sourcebot")
    adapter._bot.send_message = AsyncMock(return_value=MagicMock(message_id=42))
    adapter.truncate_message = lambda content, max_len, **kw: ["single chunk"]

    relay_calls = []

    async def fake_relay(**kwargs):
        relay_calls.append(kwargs)
        return True

    monkeypatch.setattr("gateway.platforms.telegram.maybe_relay_from_outgoing_message", fake_relay)

    created = []
    real_create_task = asyncio.create_task

    def fake_create_task(coro):
        task = real_create_task(coro)
        created.append(task)
        return task

    monkeypatch.setattr(asyncio, "create_task", fake_create_task)

    await adapter.send("-100123", "@chanidev_bot hello")
    if created:
        await asyncio.gather(*created)

    assert relay_calls == [{
        "source_bot_username": "sourcebot",
        "chat_id": "-100123",
        "content": "@chanidev_bot hello",
        "sent_message_id": "42",
        "message_thread_id": None,
    }]
