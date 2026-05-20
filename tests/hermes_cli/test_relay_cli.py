import importlib
import json
from pathlib import Path

import pytest


@pytest.fixture()
def relay_cli_module(tmp_path, monkeypatch):
    hermes_home = tmp_path / ".hermes"
    sessions_dir = hermes_home / "sessions"
    sessions_dir.mkdir(parents=True)
    monkeypatch.setenv("HERMES_HOME", str(hermes_home))

    sessions_index = {
        "agent:main:telegram:dm:5580604799": {
            "session_key": "agent:main:telegram:user:5580604799",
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

    import hermes_cli.relay as relay

    relay = importlib.reload(relay)
    return relay


def test_resolve_target_finds_active_telegram_session(relay_cli_module):
    relay = relay_cli_module

    record = relay.resolve_target("telegram:5580604799")

    assert record["session_key"] == "agent:main:telegram:dm:5580604799"
    assert record["session_id"] == "sess_123"


def test_attach_target_creates_registry_record(relay_cli_module):
    relay = relay_cli_module

    record = relay.attach_target("telegram:5580604799", relay_id="relay_test")

    assert record["relay_id"] == "relay_test"
    assert record["chat_id"] == "5580604799"
    assert relay.get_status()[0]["session_key"] == "agent:main:telegram:dm:5580604799"


def test_detach_target_removes_registry_record(relay_cli_module):
    relay = relay_cli_module
    relay.attach_target("telegram:5580604799", relay_id="relay_test")

    assert relay.detach_target("telegram:5580604799") is True
    assert relay.get_status() == []


def test_resolve_target_falls_back_to_gateway_build_session_key(tmp_path, monkeypatch):
    hermes_home = tmp_path / ".hermes"
    sessions_dir = hermes_home / "sessions"
    sessions_dir.mkdir(parents=True)
    monkeypatch.setenv("HERMES_HOME", str(hermes_home))

    sessions_index = {
        "agent:main:telegram:dm:5580604799": {
            "session_key": "",
            "session_id": "sess_dm",
            "updated_at": "2026-04-20T10:00:00+00:00",
            "chat_type": "dm",
            "display_name": "Jason",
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

    import hermes_cli.relay as relay

    relay = importlib.reload(relay)
    record = relay.resolve_target("telegram:5580604799")

    assert record["session_id"] == "sess_dm"
    assert record["session_key"] == "agent:main:telegram:dm:5580604799"


def test_collect_jobs_status_summarizes_relay_gateway_cron_and_sessions(relay_cli_module, monkeypatch):
    relay = relay_cli_module
    relay.attach_target("telegram:5580604799", relay_id="Jason")

    def fake_run_command(command, *, timeout=3):
        joined = " ".join(command)
        if "systemctl --user is-active" in joined:
            return {"ok": True, "stdout": "active\nactive\n", "stderr": ""}
        if "pgrep -af" in joined:
            return {"ok": True, "stdout": "111 python -m hermes_cli.main gateway run\n222 python -m hermes_cli.main --profile chanidev gateway run\n", "stderr": ""}
        if "ss -tpn" in joined:
            return {"ok": True, "stdout": "ESTAB users:((\"python\",pid=111))\nCLOSE-WAIT users:((\"python\",pid=222))\n", "stderr": ""}
        if "hermes cron list" in joined:
            return {"ok": True, "stdout": "No scheduled jobs.\n", "stderr": ""}
        raise AssertionError(joined)

    monkeypatch.setattr(relay, "_run_command", fake_run_command)

    status = relay.collect_jobs_status(target="telegram:5580604799")

    assert status["relay"]["attachment_count"] == 1
    assert status["relay"]["target_pending_count"] == 0
    assert status["gateway"]["services"] == ["active", "active"]
    assert status["gateway"]["process_count"] == 2
    assert status["telegram"]["established_count"] == 1
    assert status["telegram"]["other_connection_count"] == 1
    assert status["cron"]["summary"] == "No scheduled jobs."
    assert status["sessions"]["active_count"] == 1
