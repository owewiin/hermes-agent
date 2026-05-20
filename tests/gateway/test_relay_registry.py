import importlib
import json
from pathlib import Path

import pytest


@pytest.fixture()
def relay_registry_module(tmp_path, monkeypatch):
    hermes_home = tmp_path / ".hermes"
    hermes_home.mkdir(parents=True)
    monkeypatch.setenv("HERMES_HOME", str(hermes_home))

    import gateway.relay_registry as relay_registry

    relay_registry = importlib.reload(relay_registry)
    return relay_registry


def test_attach_persists_attachment_record(relay_registry_module):
    registry = relay_registry_module

    record = registry.attach_session(
        session_key="agent:main:telegram:user:5580604799",
        session_id="sess_123",
        platform="telegram",
        chat_id="5580604799",
        relay_id="relay_abc",
    )

    saved = json.loads(Path(registry.get_registry_path()).read_text())
    assert saved["agent:main:telegram:user:5580604799"]["relay_id"] == "relay_abc"
    assert record["session_id"] == "sess_123"
    assert record["state"] == "attached"


def test_detach_removes_attachment_record(relay_registry_module):
    registry = relay_registry_module
    session_key = "agent:main:telegram:user:5580604799"
    registry.attach_session(
        session_key=session_key,
        session_id="sess_123",
        platform="telegram",
        chat_id="5580604799",
        relay_id="relay_abc",
    )

    assert registry.detach_session(session_key) is True
    assert registry.get_attachment(session_key) is None


def test_stale_attachment_ignored_when_heartbeat_too_old(relay_registry_module):
    registry = relay_registry_module
    session_key = "agent:main:telegram:user:5580604799"
    registry.attach_session(
        session_key=session_key,
        session_id="sess_123",
        platform="telegram",
        chat_id="5580604799",
        relay_id="relay_abc",
    )
    registry.update_heartbeat(session_key, iso_timestamp="2000-01-01T00:00:00+00:00")

    assert registry.get_attachment(session_key, stale_after_seconds=30) is None


def test_get_attachment_for_chat_ignores_per_user_session_key(relay_registry_module):
    registry = relay_registry_module
    record = registry.attach_session(
        session_key="agent:main:telegram:group:-100123:5580604799",
        session_id="sess_group",
        platform="telegram",
        chat_id="-100123",
        relay_id="relay_live",
    )

    found = registry.get_attachment_for_chat(platform="telegram", chat_id="-100123")

    assert found == record


def test_get_attachment_for_chat_respects_thread_id(relay_registry_module):
    registry = relay_registry_module
    registry.attach_session(
        session_key="agent:main:telegram:group:-100123:topic-a",
        session_id="sess_a",
        platform="telegram",
        chat_id="-100123",
        thread_id="10",
        relay_id="relay_a",
    )
    registry.attach_session(
        session_key="agent:main:telegram:group:-100123:topic-b",
        session_id="sess_b",
        platform="telegram",
        chat_id="-100123",
        thread_id="20",
        relay_id="relay_b",
    )

    found = registry.get_attachment_for_chat(platform="telegram", chat_id="-100123", thread_id="20")

    assert found["relay_id"] == "relay_b"
