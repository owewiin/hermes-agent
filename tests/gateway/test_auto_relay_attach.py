from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from gateway.config import GatewayConfig, Platform, PlatformConfig
from gateway.platforms.base import MessageEvent, MessageType
from gateway.session import SessionSource


@pytest.mark.asyncio
async def test_handle_message_prefers_forced_session_key(monkeypatch):
    from gateway.platforms.base import BasePlatformAdapter, SendResult

    class DummyAdapter(BasePlatformAdapter):
        def __init__(self):
            cfg = PlatformConfig(enabled=True, token="fake-token", extra={"group_sessions_per_user": True})
            super().__init__(cfg, Platform.TELEGRAM)

        async def connect(self):
            return True

        async def disconnect(self):
            return None

        async def send(self, chat_id, content, reply_to=None, metadata=None):
            return SendResult(success=True, message_id="1")

        async def send_typing(self, chat_id: str, metadata=None):
            return None

        async def get_chat_info(self, chat_id: str):
            return {"id": chat_id}

    adapter = DummyAdapter()
    adapter.set_message_handler(lambda event: AsyncMock(return_value=None)())

    scheduled = []

    def fake_create_task(coro):
        scheduled.append(coro)
        coro.close()
        return SimpleNamespace(add_done_callback=lambda *_a, **_k: None)

    monkeypatch.setattr("gateway.platforms.base.asyncio.create_task", fake_create_task)

    event = MessageEvent(
        text="[Local bot relay from chanidev] hi",
        message_type=MessageType.TEXT,
        source=SessionSource(
            platform=Platform.TELEGRAM,
            chat_id="-100123",
            chat_type="group",
            user_id="relay:chanidev",
            user_name="chanidev",
        ),
        internal=True,
    )
    event.forced_session_key = "agent:main:telegram:group:-100123:original-user"

    await adapter.handle_message(event)

    assert "agent:main:telegram:group:-100123:original-user" in adapter._active_sessions
    assert "agent:main:telegram:group:-100123:relay:chanidev" not in adapter._active_sessions
    assert len(scheduled) == 1


def test_gateway_runner_auto_attaches_new_group_session(monkeypatch):
    from gateway.run import GatewayRunner

    runner = GatewayRunner.__new__(GatewayRunner)
    runner.config = GatewayConfig(
        platforms={Platform.TELEGRAM: PlatformConfig(enabled=True, token="fake-token")},
    )

    session_entry = SimpleNamespace(
        session_key="agent:main:telegram:group:-100123:user-1",
        session_id="sess-1",
    )

    source = SessionSource(
        platform=Platform.TELEGRAM,
        chat_id="-100123",
        chat_name="Test Group",
        chat_type="group",
        user_id="user-1",
        user_name="Alice",
        thread_id="17585",
    )

    attached = {}

    def fake_attach_session(**kwargs):
        attached.update(kwargs)
        return kwargs

    import gateway.relay_registry as relay_registry

    monkeypatch.setattr(relay_registry, "attach_session", fake_attach_session)

    runner._maybe_auto_attach_local_relay(source, session_entry)

    assert attached == {
        "session_key": "agent:main:telegram:group:-100123:user-1",
        "session_id": "sess-1",
        "platform": "telegram",
        "chat_id": "-100123",
        "relay_id": "",
        "thread_id": "17585",
        "chat_type": "group",
        "chat_name": "Test Group",
    }
