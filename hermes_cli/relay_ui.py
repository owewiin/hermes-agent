"""Rich/prompt_toolkit UI helpers for Hermes terminal relay commands."""

from __future__ import annotations

import re
import shutil
from io import StringIO
from pathlib import Path
from typing import Any

from hermes_constants import get_hermes_home

from prompt_toolkit.formatted_text import ANSI as _PT_ANSI
from prompt_toolkit.shortcuts import print_formatted_text as _pt_print
from prompt_toolkit.styles import Style as PromptStyle
from rich import box
from rich.console import Console
from rich.markup import escape as rich_escape
from rich.panel import Panel
from rich.table import Table


_FALLBACK_COLORS = {
    "banner_border": "#CD7F32",
    "banner_title": "#FFD700",
    "banner_accent": "#FFBF00",
    "banner_dim": "#B8860B",
    "banner_text": "#FFF8DC",
    "ui_accent": "#FFBF00",
    "ui_label": "#4dd0e1",
    "ui_ok": "#4caf50",
    "ui_error": "#ef5350",
    "ui_warn": "#ffa726",
    "prompt": "#FFF8DC",
    "input_rule": "#CD7F32",
    "response_border": "#FFD700",
}


def init_relay_skin_from_config() -> None:
    """Initialize the active skin for standalone ``hermes relay`` commands.

    The interactive ``cli.py`` initializes the skin engine during startup, but
    ``hermes_cli.main`` subcommands bypass that path. Relay live mode uses the
    same skin config explicitly so its colors/prompt stay aligned with the main
    Hermes Agent UI.
    """

    try:
        from hermes_cli.config import load_config
        from hermes_cli.skin_engine import init_skin_from_config

        init_skin_from_config(load_config() or {})
    except Exception:
        # Skin support is best-effort. The skin engine itself defaults to the
        # classic Hermes gold palette if it cannot load config.
        pass


def _skin_color(key: str) -> str:
    try:
        from hermes_cli.skin_engine import get_active_skin

        skin = get_active_skin()
        return skin.get_color(key, _FALLBACK_COLORS.get(key, "")) or _FALLBACK_COLORS.get(key, "")
    except Exception:
        return _FALLBACK_COLORS.get(key, "")


def _skin_branding(key: str, fallback: str) -> str:
    try:
        from hermes_cli.skin_engine import get_active_skin

        return get_active_skin().get_branding(key, fallback) or fallback
    except Exception:
        return fallback


def _tool_prefix() -> str:
    try:
        from hermes_cli.skin_engine import get_active_skin

        return get_active_skin().tool_prefix or "┊"
    except Exception:
        return "┊"


def relay_prompt_fragments(relay_id: str | None = None):
    """Return prompt_toolkit fragments using the active Hermes prompt color."""

    try:
        from hermes_cli.skin_engine import get_active_prompt_symbol

        symbol = (get_active_prompt_symbol("❯ ") or "❯ ").rstrip() + " "
    except Exception:
        symbol = "❯ "
    label = f"relay:{relay_id} " if relay_id else "relay "
    return [("class:prompt", label), ("class:prompt", symbol)]


def relay_prompt_style() -> PromptStyle:
    """Build prompt_toolkit style aligned with the active Hermes skin."""

    style_dict: dict[str, str] = {
        "prompt": _skin_color("prompt"),
        "completion-menu": f"bg:#1a1a2e {_skin_color('banner_text')}",
    }
    try:
        from hermes_cli.skin_engine import get_prompt_toolkit_style_overrides

        style_dict.update(get_prompt_toolkit_style_overrides())
    except Exception:
        pass
    return PromptStyle.from_dict(style_dict)


def relay_history_file(target: str) -> Path:
    """Return the per-target prompt history file, migrating old file paths.

    A previous relay live implementation accidentally passed
    ``$HERMES_HOME/relay_history`` directly to ``FileHistory``. That created a
    regular file where the new implementation expects a directory. Preserve the
    old history as ``relay_history.legacy`` and then create the directory.
    """

    history_dir = get_hermes_home() / "relay_history"
    if history_dir.exists() and not history_dir.is_dir():
        legacy_path = history_dir.with_name("relay_history.legacy")
        counter = 1
        while legacy_path.exists():
            legacy_path = history_dir.with_name(f"relay_history.legacy.{counter}")
            counter += 1
        history_dir.replace(legacy_path)
    history_dir.mkdir(parents=True, exist_ok=True)
    history_name = re.sub(r"[^A-Za-z0-9_.-]+", "_", target).strip("_") or "relay"
    return history_dir / f"{history_name}.history"


class PromptToolkitRichConsole:
    """Rich Console adapter safe for prompt_toolkit.patch_stdout().

    Rich normally writes ANSI escape sequences directly to stdout. Inside an
    active prompt_toolkit prompt, that can surface as literal ``?[...m`` bytes
    instead of colors. This adapter lets Rich render to an in-memory buffer,
    then sends each ANSI line back through prompt_toolkit's renderer so colors
    are interpreted instead of leaked as text.
    """

    def __init__(self) -> None:
        self._buffer = StringIO()
        self._inner = Console(
            file=self._buffer,
            force_terminal=True,
            color_system="truecolor",
            highlight=False,
        )

    def print(self, *args: Any, **kwargs: Any) -> None:
        self._buffer.seek(0)
        self._buffer.truncate()
        self._inner.width = shutil.get_terminal_size((80, 24)).columns
        self._inner.print(*args, **kwargs)
        output = self._buffer.getvalue()
        for line in output.rstrip("\n").split("\n"):
            _pt_print(_PT_ANSI(line))


class RelayLiveUI:
    """Small Rich renderer for relay live mode.

    It intentionally mirrors the normal Hermes terminal vocabulary: gold skin
    colors, panel header, ``●`` user marker, ``⚕`` assistant marker, and the
    skin's tool-prefix glyph for status/progress lines.
    """

    def __init__(self, *, target: str, transcript_path: Path, relay_id: str, console: Console | None = None) -> None:
        self.target = target
        self.transcript_path = transcript_path
        self.relay_id = relay_id
        self.console = console or PromptToolkitRichConsole()

    @property
    def accent(self) -> str:
        return _skin_color("ui_accent")

    @property
    def border(self) -> str:
        return _skin_color("banner_border")

    @property
    def title(self) -> str:
        return _skin_color("banner_title")

    @property
    def dim(self) -> str:
        return _skin_color("banner_dim")

    @property
    def text(self) -> str:
        return _skin_color("banner_text")

    @property
    def ok(self) -> str:
        return _skin_color("ui_ok")

    @property
    def warn(self) -> str:
        return _skin_color("ui_warn")

    @property
    def error_color(self) -> str:
        return _skin_color("ui_error")

    def header(self, *, attachment: dict[str, Any] | None, observe_only: bool) -> None:
        mode = "observe" if observe_only else "attached"
        session_key = (attachment or {}).get("session_key") or "not attached"
        owner = (attachment or {}).get("relay_id") or self.relay_id
        agent_name = _skin_branding("agent_name", "Hermes Agent")

        table = Table.grid(padding=(0, 2))
        table.add_column(style=self.text, no_wrap=True)
        table.add_column(style=self.text)
        table.add_row("Target", rich_escape(self.target))
        table.add_row("Mode", f"[{self.ok if mode == 'attached' else self.warn}]{mode}[/]")
        table.add_row("Relay", rich_escape(str(owner)))
        table.add_row("Session", rich_escape(str(session_key)))
        table.add_row("Transcript", rich_escape(str(self.transcript_path)))
        table.add_row("Commands", "/attach  /detach  /status  /jobs on|off|status  /reply <msg>  /quit")
        table.add_row("Input", "arrow keys / history / editing enabled")

        self.console.print(
            Panel(
                table,
                title=f"[bold {self.title}] ⚕ {rich_escape(agent_name)} Relay Live [/bold {self.title}]",
                border_style=self.border,
                box=box.ROUNDED,
                expand=False,
            )
        )

    def rule(self) -> None:
        self.console.print(f"[{self.accent}]{'─' * 40}[/]")

    def status(self, message: str) -> None:
        self.console.print(f"[{self.dim}]{_tool_prefix()}[/] [{self.text}]{rich_escape(message)}[/]")

    def success(self, message: str) -> None:
        self.console.print(f"[{self.ok}]{_tool_prefix()} {rich_escape(message)}[/]")

    def warning(self, message: str) -> None:
        self.console.print(f"[{self.warn}]{_tool_prefix()} {rich_escape(message)}[/]")

    def error(self, message: str) -> None:
        self.console.print(f"[bold {self.error_color}]{_tool_prefix()} {rich_escape(message)}[/]")

    def user(self, message: str, *, source: str = "You") -> None:
        label = "TG" if source.lower().startswith("tg") else source
        self.console.print(f"[bold {self.accent}]●[/] [bold]{rich_escape(label)}[/] {rich_escape(message)}")

    def assistant(self, message: str) -> None:
        if not message:
            message = "(No response generated)"
        self.console.print(f"[bold {self.title}]⚕[/] [bold]{rich_escape(_skin_branding('response_label', 'Hermes').strip())}[/]")
        self.console.print(rich_escape(message))

    def raw_json(self, payload: Any) -> None:
        import json

        self.console.print(f"[{self.warn}]{rich_escape(json.dumps(payload, ensure_ascii=False))}[/]")

    def jobs_dashboard(self, snapshot: dict[str, Any]) -> None:
        relay = snapshot.get("relay") or {}
        gateway = snapshot.get("gateway") or {}
        telegram = snapshot.get("telegram") or {}
        cron = snapshot.get("cron") or {}
        sessions = snapshot.get("sessions") or {}

        services = gateway.get("services") or []
        services_text = ", ".join(str(item) for item in services) if services else "unknown"
        pending = relay.get("target_pending_count")
        pending_text = "unknown" if pending is None else str(pending)
        if relay.get("target_error"):
            pending_text = f"error: {relay.get('target_error')}"

        table = Table.grid(padding=(0, 2))
        table.add_column(style=self.text, no_wrap=True)
        table.add_column(style=self.text)
        table.add_row("Gateway", f"services={rich_escape(services_text)}  processes={gateway.get('process_count', 0)}")
        table.add_row("Relay", f"attachments={relay.get('attachment_count', 0)}  Pending={rich_escape(pending_text)}")
        table.add_row(
            "Telegram",
            f"ESTAB={telegram.get('established_count', 0)}  other={telegram.get('other_connection_count', 0)}",
        )
        table.add_row("Cron", rich_escape(str(cron.get("summary") or "unknown")))
        table.add_row("Sessions", f"active={sessions.get('active_count', 0)}")

        self.console.print(
            Panel(
                table,
                title=f"[bold {self.title}]Relay Jobs[/bold {self.title}]",
                border_style=self.border,
                box=box.ROUNDED,
                expand=False,
            )
        )
