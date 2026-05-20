from pathlib import Path

from rich.console import Console


def test_relay_prompt_uses_active_skin_prompt_symbol(monkeypatch):
    from hermes_cli import relay_ui
    from hermes_cli.skin_engine import set_active_skin

    set_active_skin("ares")

    fragments = relay_ui.relay_prompt_fragments("chani")

    assert fragments == [("class:prompt", "relay:chani "), ("class:prompt", "⚔ ")]


def test_relay_prompt_style_layers_skin_overrides():
    from hermes_cli import relay_ui
    from hermes_cli.skin_engine import set_active_skin

    set_active_skin("mono")

    style = relay_ui.relay_prompt_style()
    styles = style.style_rules

    assert any(rule[0] == "prompt" and "#c9d1d9" in rule[1] for rule in styles)


def test_relay_live_ui_header_uses_hermes_panel_and_keeps_live_features():
    from hermes_cli.relay_ui import RelayLiveUI
    from hermes_cli.skin_engine import set_active_skin

    set_active_skin("default")
    console = Console(record=True, width=120, force_terminal=True, color_system="truecolor")
    ui = RelayLiveUI(
        target="telegram:5580604799",
        transcript_path=Path("/tmp/session.jsonl"),
        relay_id="chani",
        console=console,
    )

    ui.header(
        attachment={"session_key": "agent:main:telegram:dm:5580604799", "relay_id": "chani"},
        observe_only=False,
    )
    output = console.export_text(styles=False)

    assert "Hermes Agent Relay Live" in output
    assert "telegram:5580604799" in output
    assert "/attach" in output
    assert "/detach" in output
    assert "/status" in output
    assert "/jobs" in output
    assert "/reply <msg>" in output
    assert "/quit" in output
    assert "arrow keys / history / editing enabled" in output


def test_relay_history_file_migrates_legacy_file(monkeypatch, tmp_path):
    from hermes_cli import relay_ui

    home = tmp_path / ".hermes"
    home.mkdir()
    legacy = home / "relay_history"
    legacy.write_text("old prompt history\n", encoding="utf-8")
    monkeypatch.setattr(relay_ui, "get_hermes_home", lambda: home)

    history_file = relay_ui.relay_history_file("telegram:5580604799")

    assert history_file == home / "relay_history" / "telegram_5580604799.history"
    assert history_file.parent.is_dir()
    assert (home / "relay_history.legacy").read_text(encoding="utf-8") == "old prompt history\n"


def test_relay_live_ui_renders_user_and_assistant_markers():
    from hermes_cli.relay_ui import RelayLiveUI

    console = Console(record=True, width=100, force_terminal=True, color_system="truecolor")
    ui = RelayLiveUI(
        target="telegram:5580604799",
        transcript_path=Path("/tmp/session.jsonl"),
        relay_id="chani",
        console=console,
    )

    ui.user("hello", source="TG")
    ui.assistant("hi Jason")
    output = console.export_text(styles=False)

    assert "● TG hello" in output
    assert "⚕" in output
    assert "hi Jason" in output


def test_default_relay_live_ui_routes_rich_ansi_through_prompt_toolkit(monkeypatch):
    from prompt_toolkit.formatted_text.ansi import ANSI

    from hermes_cli import relay_ui
    from hermes_cli.relay_ui import RelayLiveUI

    rendered = []

    def fake_pt_print(value):
        rendered.append(value)

    monkeypatch.setattr(relay_ui, "_pt_print", fake_pt_print)
    ui = RelayLiveUI(
        target="telegram:5580604799",
        transcript_path=Path("/tmp/session.jsonl"),
        relay_id="chani",
    )

    ui.user("HI")

    assert rendered
    assert all(isinstance(value, ANSI) for value in rendered)
    assert "\\x1b[" in str(rendered[0])


def test_relay_live_ui_renders_jobs_dashboard():
    from hermes_cli.relay_ui import RelayLiveUI

    console = Console(record=True, width=120, force_terminal=True, color_system="truecolor")
    ui = RelayLiveUI(
        target="telegram:5580604799",
        transcript_path=Path("/tmp/session.jsonl"),
        relay_id="chani",
        console=console,
    )
    ui.jobs_dashboard(
        {
            "relay": {"attachment_count": 1, "target_pending_count": 2},
            "gateway": {"services": ["active", "active"], "process_count": 2},
            "telegram": {"established_count": 1, "other_connection_count": 1},
            "cron": {"summary": "No scheduled jobs."},
            "sessions": {"active_count": 3},
        }
    )

    output = console.export_text(styles=False)

    assert "Relay Jobs" in output
    assert "Gateway" in output
    assert "active, active" in output
    assert "Pending" in output
    assert "2" in output
    assert "Cron" in output
