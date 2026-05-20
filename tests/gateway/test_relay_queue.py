import importlib
import json
from pathlib import Path

import pytest

from gateway.config import Platform
from gateway.platforms.base import MessageEvent
from gateway.session import SessionSource


@pytest.fixture()
def relay_queue_module(tmp_path, monkeypatch):
    hermes_home = tmp_path / ".hermes"
    hermes_home.mkdir(parents=True)
    monkeypatch.setenv("HERMES_HOME", str(hermes_home))

    import gateway.relay_queue as relay_queue

    relay_queue = importlib.reload(relay_queue)
    return relay_queue


def _make_event(text="hello", chat_id="5580604799", user_id="5580604799"):
    return MessageEvent(
        text=text,
        source=SessionSource(
            platform=Platform.TELEGRAM,
            chat_id=chat_id,
            chat_type="dm",
            user_id=user_id,
            user_name="Jason",
        ),
        message_id="m1",
    )


def test_enqueue_event_writes_jsonl_record(relay_queue_module):
    relay_queue = relay_queue_module
    event = _make_event("relay me")

    queue_path = relay_queue.enqueue_event(
        session_key="agent:main:telegram:user:5580604799",
        event=event,
        relay_id="relay_abc",
    )

    lines = queue_path.read_text(encoding="utf-8").splitlines()
    payload = json.loads(lines[-1])
    assert payload["session_key"] == "agent:main:telegram:user:5580604799"
    assert payload["content"] == "relay me"
    assert payload["source_platform"] == "telegram"
    assert payload["relay_id"] == "relay_abc"


def test_enqueue_event_preserves_media_only_messages_as_placeholder(relay_queue_module):
    from gateway.platforms.base import MessageType

    relay_queue = relay_queue_module
    event = _make_event("")
    event.message_type = MessageType.PHOTO
    event.media_urls = ["/tmp/photo.png"]
    event.media_types = ["image/png"]

    queue_path = relay_queue.enqueue_event(
        session_key="agent:main:telegram:user:5580604799",
        event=event,
        relay_id="relay_abc",
    )

    payload = json.loads(queue_path.read_text(encoding="utf-8").splitlines()[-1])
    assert payload["content"]
    assert "image" in payload["content"].lower()


def test_enqueue_event_uses_generic_placeholder_when_media_path_missing(relay_queue_module):
    from gateway.platforms.base import MessageType

    relay_queue = relay_queue_module
    event = _make_event("")
    event.message_type = MessageType.PHOTO

    queue_path = relay_queue.enqueue_event(
        session_key="agent:main:telegram:user:5580604799",
        event=event,
        relay_id="relay_abc",
    )

    payload = json.loads(queue_path.read_text(encoding="utf-8").splitlines()[-1])
    assert payload["content"] == "[User sent an image]"


def test_enqueue_event_can_mark_observe_only(relay_queue_module):
    relay_queue = relay_queue_module
    event = _make_event("group chatter", chat_id="-100123", user_id="42")

    queue_path = relay_queue.enqueue_event(
        session_key="agent:main:telegram:group:-100123:5580604799",
        event=event,
        relay_id="relay_live",
        observe_only=True,
        reason="telegram_trigger_filter",
    )

    payload = json.loads(queue_path.read_text(encoding="utf-8").splitlines()[-1])
    assert payload["observe_only"] is True
    assert payload["reason"] == "telegram_trigger_filter"
    assert payload["source_user_id"] == "42"
