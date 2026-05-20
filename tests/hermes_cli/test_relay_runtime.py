import importlib
import json
from pathlib import Path

import pytest


@pytest.fixture()
def relay_runtime_modules(tmp_path, monkeypatch):
    hermes_home = tmp_path / ".hermes"
    sessions_dir = hermes_home / "sessions"
    sessions_dir.mkdir(parents=True)
    monkeypatch.setenv("HERMES_HOME", str(hermes_home))

    sessions_index = {
        "agent:main:telegram:dm:5580604799": {
            "session_key": "agent:main:telegram:dm:5580604799",
            "session_id": "sess_123",
            "updated_at": "2026-04-20T10:00:00+00:00",
            "origin": {
                "platform": "telegram",
                "chat_id": "5580604799",
                "chat_type": "dm",
                "user_id": "5580604799",
                "user_name": "Jason",
                "thread_id": None,
            },
        }
    }
    (sessions_dir / "sessions.json").write_text(json.dumps(sessions_index), encoding="utf-8")

    import gateway.relay_queue as relay_queue
    import gateway.relay_registry as relay_registry
    import hermes_cli.relay as relay

    relay_queue = importlib.reload(relay_queue)
    relay_registry = importlib.reload(relay_registry)
    relay = importlib.reload(relay)
    return relay, relay_queue, relay_registry


def test_poll_target_reads_enqueued_messages(relay_runtime_modules):
    relay, relay_queue, _relay_registry = relay_runtime_modules
    relay.attach_target("telegram:5580604799", relay_id="relay_test")
    queue_path = relay_queue._queue_path("agent:main:telegram:dm:5580604799")
    payload = {
        "timestamp": "2026-04-20T10:00:00+00:00",
        "session_key": "agent:main:telegram:dm:5580604799",
        "relay_id": "relay_test",
        "source_platform": "telegram",
        "source_chat_id": "5580604799",
        "role": "user",
        "content": "Hello from Telegram",
    }
    queue_path.write_text(json.dumps(payload) + "\n", encoding="utf-8")

    items = relay.poll_target("telegram:5580604799")

    assert len(items) == 1
    assert items[0]["content"] == "Hello from Telegram"


def test_drain_target_consumes_enqueued_messages(relay_runtime_modules):
    relay, relay_queue, _relay_registry = relay_runtime_modules
    relay.attach_target("telegram:5580604799", relay_id="relay_test")
    queue_path = relay_queue._queue_path("agent:main:telegram:dm:5580604799")
    queue_path.write_text(
        json.dumps({
            "timestamp": "2026-04-20T10:00:00+00:00",
            "session_key": "agent:main:telegram:dm:5580604799",
            "relay_id": "relay_test",
            "source_platform": "telegram",
            "source_chat_id": "5580604799",
            "role": "user",
            "content": "Hello once",
        }) + "\n",
        encoding="utf-8",
    )

    items = relay.drain_target("telegram:5580604799")

    assert len(items) == 1
    assert items[0]["content"] == "Hello once"
    assert relay.poll_target("telegram:5580604799") == []


def test_reply_target_uses_send_message_tool(relay_runtime_modules, monkeypatch):
    relay, _relay_queue, _relay_registry = relay_runtime_modules
    relay.attach_target("telegram:5580604799", relay_id="relay_test")

    calls = []

    def fake_handle_send(args):
        calls.append(args)
        return json.dumps({"success": True, "platform": "telegram", "chat_id": "5580604799"})

    monkeypatch.setattr("tools.send_message_tool._handle_send", fake_handle_send)

    result = relay.reply_target("telegram:5580604799", "Reply from terminal")

    assert result["success"] is True
    assert calls[0]["target"] == "telegram:5580604799"
    assert calls[0]["message"] == "Reply from terminal"


def test_heartbeat_target_updates_attachment(relay_runtime_modules):
    relay, _relay_queue, relay_registry = relay_runtime_modules
    relay.attach_target("telegram:5580604799", relay_id="relay_test")

    before = relay_registry.get_attachment("agent:main:telegram:dm:5580604799")
    relay.heartbeat_target("telegram:5580604799", iso_timestamp="2030-01-01T00:00:00+00:00")
    after = relay_registry.get_attachment("agent:main:telegram:dm:5580604799")

    assert before is not None
    assert after is not None
    assert after["last_heartbeat"] == "2030-01-01T00:00:00+00:00"


def test_get_attachment_target_reads_active_attachment(relay_runtime_modules):
    relay, _relay_queue, _relay_registry = relay_runtime_modules
    relay.attach_target("telegram:5580604799", relay_id="relay_test")

    record = relay.get_attachment_target("telegram:5580604799")

    assert record is not None
    assert record["relay_id"] == "relay_test"


def test_ensure_attached_target_attaches_when_missing(relay_runtime_modules):
    relay, _relay_queue, _relay_registry = relay_runtime_modules

    record = relay.ensure_attached_target("telegram:5580604799", relay_id="relay_test")

    assert record is not None
    assert record["relay_id"] == "relay_test"
    assert relay.get_attachment_target("telegram:5580604799")["relay_id"] == "relay_test"


def test_ensure_attached_target_preserves_existing_other_owner(relay_runtime_modules):
    relay, _relay_queue, _relay_registry = relay_runtime_modules
    relay.attach_target("telegram:5580604799", relay_id="other_relay")

    record = relay.ensure_attached_target("telegram:5580604799", relay_id="relay_test")

    assert record is not None
    assert record["relay_id"] == "other_relay"
    assert relay.get_attachment_target("telegram:5580604799")["relay_id"] == "other_relay"


def test_attachment_owned_by_matches_only_exact_relay_id(relay_runtime_modules):
    relay, _relay_queue, _relay_registry = relay_runtime_modules
    relay.attach_target("telegram:5580604799", relay_id="relay_test")
    record = relay.get_attachment_target("telegram:5580604799")

    assert relay.attachment_owned_by(record, "relay_test") is True
    assert relay.attachment_owned_by(record, "other_relay") is False
    assert relay.attachment_owned_by(None, "relay_test") is False


def test_run_agent_turn_for_target_uses_existing_session_history(relay_runtime_modules, monkeypatch):
    relay, _relay_queue, _relay_registry = relay_runtime_modules

    captured = {}

    class FakeSessionDB:
        def get_messages_as_conversation(self, session_id):
            captured["history_session_id"] = session_id
            return [{"role": "user", "content": "previous message"}]

    class FakeAgent:
        def __init__(self, **kwargs):
            captured["agent_kwargs"] = kwargs

        def run_conversation(self, user_message, conversation_history=None, task_id=None):
            captured["user_message"] = user_message
            captured["conversation_history"] = conversation_history
            captured["task_id"] = task_id
            return {"final_response": "AI says hi"}

        def shutdown_memory_provider(self):
            captured["shutdown"] = True

        def close(self):
            captured["closed"] = True

    monkeypatch.setattr(relay, "SessionDB", FakeSessionDB)
    monkeypatch.setattr(relay, "AIAgent", FakeAgent)
    monkeypatch.setattr(relay, "_resolve_runtime_agent_kwargs", lambda: {"provider": "openai-codex"})
    monkeypatch.setattr(relay, "_resolve_relay_model", lambda runtime_kwargs: "gpt-5.4")

    response = relay.run_agent_turn_for_target("telegram:5580604799", "hello from terminal")

    assert response == "AI says hi"
    assert captured["history_session_id"] == "sess_123"
    assert captured["agent_kwargs"]["session_id"] == "sess_123"
    assert captured["agent_kwargs"]["gateway_session_key"] == "agent:main:telegram:dm:5580604799"
    assert captured["user_message"] == "hello from terminal"
    assert captured["conversation_history"] == [{"role": "user", "content": "previous message"}]
    assert captured["task_id"] == "sess_123"
    assert captured["shutdown"] is True
    assert captured["closed"] is True


def test_run_agent_turn_for_target_raises_when_agent_returns_error(relay_runtime_modules, monkeypatch):
    relay, _relay_queue, _relay_registry = relay_runtime_modules

    class FakeSessionDB:
        def get_messages_as_conversation(self, session_id):
            return []

    class FakeAgent:
        def __init__(self, **kwargs):
            pass

        def run_conversation(self, user_message, conversation_history=None, task_id=None):
            return {"error": "model failed"}

        def shutdown_memory_provider(self):
            pass

        def close(self):
            pass

    monkeypatch.setattr(relay, "SessionDB", FakeSessionDB)
    monkeypatch.setattr(relay, "AIAgent", FakeAgent)
    monkeypatch.setattr(relay, "_resolve_runtime_agent_kwargs", lambda: {"provider": "openai-codex"})
    monkeypatch.setattr(relay, "_resolve_relay_model", lambda runtime_kwargs: "gpt-5.4")

    with pytest.raises(RuntimeError, match="model failed"):
        relay.run_agent_turn_for_target("telegram:5580604799", "hello from terminal")


def test_process_queued_messages_for_target_runs_agent_and_replies(relay_runtime_modules, monkeypatch):
    relay, relay_queue, _relay_registry = relay_runtime_modules

    queue_path = relay_queue._queue_path("agent:main:telegram:dm:5580604799")
    queue_path.write_text(
        json.dumps({"content": "telegram says hi", "message_id": "m1"}) + "\n",
        encoding="utf-8",
    )

    seen = {}

    def fake_run_agent_turn_for_target(target, message):
        seen["target"] = target
        seen["message"] = message
        return "AI reply"

    def fake_reply_target(target, message):
        seen["reply_target"] = target
        seen["reply_message"] = message
        return {"success": True}

    monkeypatch.setattr(relay, "run_agent_turn_for_target", fake_run_agent_turn_for_target)
    monkeypatch.setattr(relay, "reply_target", fake_reply_target)

    results = relay.process_queued_messages_for_target("telegram:5580604799")

    assert seen == {
        "target": "telegram:5580604799",
        "message": "telegram says hi",
        "reply_target": "telegram:5580604799",
        "reply_message": "AI reply",
    }
    assert results == [{
        "event": {"content": "telegram says hi", "message_id": "m1"},
        "response": "AI reply",
        "send_result": {"success": True},
    }]


def test_process_queued_messages_for_target_renders_observe_only_without_agent(relay_runtime_modules, monkeypatch):
    relay, relay_queue, _relay_registry = relay_runtime_modules
    queue_path = relay_queue._queue_path("agent:main:telegram:dm:5580604799")
    queue_path.write_text(
        json.dumps({
            "content": "someone else says hi",
            "message_id": "m2",
            "observe_only": True,
            "source_user_name": "Other User",
        }) + "\n",
        encoding="utf-8",
    )

    def fail_agent(*args, **kwargs):
        raise AssertionError("observe-only message must not run the agent")

    monkeypatch.setattr(relay, "run_agent_turn_for_target", fail_agent)

    results = relay.process_queued_messages_for_target("telegram:5580604799")

    assert results == [{
        "event": {
            "content": "someone else says hi",
            "message_id": "m2",
            "observe_only": True,
            "source_user_name": "Other User",
        },
        "response": None,
        "send_result": None,
        "observed": True,
    }]
    assert relay.poll_target("telegram:5580604799") == []


def test_process_queued_messages_for_target_keeps_event_when_agent_fails(relay_runtime_modules, monkeypatch):
    relay, relay_queue, _relay_registry = relay_runtime_modules
    queue_path = relay_queue._queue_path("agent:main:telegram:dm:5580604799")
    queue_path.write_text(
        json.dumps({"content": "telegram says hi", "message_id": "m1"}) + "\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(
        relay,
        "run_agent_turn_for_target",
        lambda target, message: (_ for _ in ()).throw(RuntimeError("boom")),
    )

    with pytest.raises(RuntimeError, match="boom"):
        relay.process_queued_messages_for_target("telegram:5580604799")

    assert relay.poll_target("telegram:5580604799") == [{"content": "telegram says hi", "message_id": "m1"}]


def test_process_queued_messages_for_target_keeps_event_when_send_fails(relay_runtime_modules, monkeypatch):
    relay, relay_queue, _relay_registry = relay_runtime_modules
    queue_path = relay_queue._queue_path("agent:main:telegram:dm:5580604799")
    queue_path.write_text(
        json.dumps({"content": "telegram says hi", "message_id": "m1"}) + "\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(relay, "run_agent_turn_for_target", lambda target, message: "AI reply")
    monkeypatch.setattr(relay, "reply_target", lambda target, message: {"success": False, "error": "send failed"})

    with pytest.raises(RuntimeError, match="send failed"):
        relay.process_queued_messages_for_target("telegram:5580604799")

    assert relay.poll_target("telegram:5580604799") == [{"content": "telegram says hi", "message_id": "m1"}]
