"""CLI helpers for Telegram terminal relay attachment management."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

from hermes_cli.config import get_hermes_home, load_config
from gateway import relay_registry
from gateway.platforms.base import Platform
from gateway.run import _resolve_runtime_agent_kwargs
from gateway.session import SessionSource, build_session_key
from hermes_state import SessionDB
from run_agent import AIAgent


def _sessions_index_path() -> Path:
    return get_hermes_home() / "sessions" / "sessions.json"


def _load_sessions_index() -> dict[str, dict[str, Any]]:
    path = _sessions_index_path()
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except Exception:
        return {}


def _resolve_live_session_key(platform: str, chat_id: str, entry: dict[str, Any]) -> str:
    existing_session_key = str(entry.get("session_key") or "")
    origin = entry.get("origin") or {}
    source = SessionSource(
        platform=Platform(platform),
        chat_id=str(chat_id),
        chat_type=str(origin.get("chat_type") or entry.get("chat_type") or "dm"),
        user_id=str(origin.get("user_id") or chat_id),
        user_name=origin.get("user_name") or entry.get("display_name"),
        thread_id=origin.get("thread_id"),
        user_id_alt=origin.get("user_id_alt"),
    )
    if source.chat_type == "dm":
        return build_session_key(source)
    if existing_session_key:
        return existing_session_key
    return build_session_key(source)


def resolve_target(target: str) -> dict[str, Any]:
    if ":" not in target:
        raise ValueError("Expected target format platform:chat_id")
    platform, chat_id = target.split(":", 1)
    platform = platform.strip().lower()
    chat_id = chat_id.strip()

    matches = []
    for entry in _load_sessions_index().values():
        origin = entry.get("origin") or {}
        if str(origin.get("platform", "")).lower() != platform:
            continue
        if str(origin.get("chat_id", "")) != chat_id:
            continue
        matches.append(entry)

    if not matches:
        raise ValueError(f"No active session found for {target}")

    matches.sort(key=lambda item: item.get("updated_at", ""), reverse=True)
    resolved = dict(matches[0])
    resolved["session_key"] = _resolve_live_session_key(platform, chat_id, resolved)
    return resolved


def attach_target(target: str, *, relay_id: str) -> dict[str, Any]:
    entry = resolve_target(target)
    origin = entry.get("origin") or {}
    return relay_registry.attach_session(
        session_key=entry["session_key"],
        session_id=entry["session_id"],
        platform=str(origin.get("platform") or entry.get("platform") or ""),
        chat_id=str(origin.get("chat_id") or ""),
        thread_id=origin.get("thread_id"),
        relay_id=relay_id,
    )


def detach_target(target: str) -> bool:
    entry = resolve_target(target)
    return relay_registry.detach_session(entry["session_key"])


def get_status() -> list[dict[str, Any]]:
    data = relay_registry._load()
    return [data[key] for key in sorted(data.keys())]


def _run_command(command: list[str], *, timeout: int = 3) -> dict[str, Any]:
    """Run a small read-only status command for relay jobs dashboards."""

    try:
        completed = subprocess.run(
            command,
            check=False,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except Exception as exc:
        return {"ok": False, "stdout": "", "stderr": str(exc)}
    return {
        "ok": completed.returncode == 0,
        "stdout": completed.stdout or "",
        "stderr": completed.stderr or "",
        "returncode": completed.returncode,
    }


def _non_empty_lines(text: str) -> list[str]:
    return [line.strip() for line in str(text or "").splitlines() if line.strip()]


def collect_jobs_status(target: str | None = None) -> dict[str, Any]:
    """Collect a read-only operator dashboard for relay live mode.

    This intentionally avoids starting/stopping/restarting services. It only
    reads file-backed relay/session state and shells out to status commands.
    """

    attachments = get_status()
    pending_count: int | None = None
    target_error: str | None = None
    if target:
        try:
            pending_count = len(poll_target(target))
        except Exception as exc:
            target_error = str(exc)

    services_result = _run_command([
        "bash",
        "-lc",
        "systemctl --user is-active hermes-gateway.service hermes-gateway-chanidev.service || true",
    ])
    service_lines = _non_empty_lines(services_result.get("stdout", ""))

    process_result = _run_command(["bash", "-lc", "pgrep -af 'hermes_cli.main .*gateway run' || true"])
    process_lines = [
        line for line in _non_empty_lines(process_result.get("stdout", ""))
        if "pgrep -af" not in line and "source /tmp/hermes-snap" not in line
    ]

    telegram_result = _run_command(["bash", "-lc", "ss -tpn | grep 149.154 || true"])
    telegram_lines = _non_empty_lines(telegram_result.get("stdout", ""))
    established_count = sum(1 for line in telegram_lines if "ESTAB" in line)

    cron_result = _run_command(["bash", "-lc", "hermes cron list 2>/dev/null || true"], timeout=5)
    cron_lines = _non_empty_lines(cron_result.get("stdout", ""))
    cron_summary = cron_lines[0] if cron_lines else "Unavailable"

    sessions_index = _load_sessions_index()

    return {
        "relay": {
            "attachment_count": len(attachments),
            "attachments": attachments,
            "target": target,
            "target_pending_count": pending_count,
            "target_error": target_error,
        },
        "gateway": {
            "services": service_lines,
            "process_count": len(process_lines),
            "processes": process_lines,
        },
        "telegram": {
            "established_count": established_count,
            "other_connection_count": max(0, len(telegram_lines) - established_count),
            "connections": telegram_lines,
        },
        "cron": {
            "summary": cron_summary,
            "lines": cron_lines,
        },
        "sessions": {
            "active_count": len(sessions_index),
        },
    }


def get_attachment_target(target: str, *, stale_after_seconds: int = 30) -> dict[str, Any] | None:
    entry = resolve_target(target)
    return relay_registry.get_attachment(entry["session_key"], stale_after_seconds=stale_after_seconds)


def ensure_attached_target(target: str, *, relay_id: str) -> dict[str, Any]:
    attachment = get_attachment_target(target)
    if attachment is not None:
        return attachment
    return attach_target(target, relay_id=relay_id)


def attachment_owned_by(attachment: dict[str, Any] | None, relay_id: str | None) -> bool:
    if not attachment:
        return False
    expected = str(relay_id or "").strip()
    actual = str(attachment.get("relay_id") or "").strip()
    return actual == expected


def heartbeat_target(target: str, *, iso_timestamp: str | None = None) -> dict[str, Any] | None:
    entry = resolve_target(target)
    return relay_registry.update_heartbeat(entry["session_key"], iso_timestamp=iso_timestamp)


def poll_target(target: str) -> list[dict[str, Any]]:
    from gateway.relay_queue import read_events

    entry = resolve_target(target)
    return read_events(entry["session_key"])


def drain_target(target: str) -> list[dict[str, Any]]:
    from gateway.relay_queue import drain_events

    entry = resolve_target(target)
    return drain_events(entry["session_key"])


def transcript_path_for_target(target: str) -> Path:
    entry = resolve_target(target)
    session_id = str(entry.get("session_id") or "").strip()
    if not session_id:
        raise ValueError(f"No session_id found for {target}")
    return get_hermes_home() / "sessions" / f"{session_id}.jsonl"


def _resolve_relay_model(runtime_kwargs: dict[str, Any]) -> str:
    config = load_config()
    model_cfg = config.get("model")
    if isinstance(model_cfg, dict):
        model = str(model_cfg.get("default") or "").strip()
    else:
        model = str(model_cfg or "").strip()
    if model:
        return model
    provider = str(runtime_kwargs.get("provider") or "").strip()
    if provider:
        try:
            from hermes_cli.models import get_default_model_for_provider

            fallback = get_default_model_for_provider(provider)
            if fallback:
                return fallback
        except Exception:
            pass
    raise ValueError("No model configured for relay agent handoff")


def _cleanup_agent_resources(agent: Any) -> None:
    if agent is None:
        return
    try:
        if hasattr(agent, "shutdown_memory_provider"):
            agent.shutdown_memory_provider()
    except Exception:
        pass
    try:
        if hasattr(agent, "close"):
            agent.close()
    except Exception:
        pass


def run_agent_turn_for_target(target: str, message: str) -> str:
    entry = resolve_target(target)
    origin = entry.get("origin") or {}
    session_id = str(entry.get("session_id") or "").strip()
    if not session_id:
        raise ValueError(f"No session_id found for {target}")

    session_db = SessionDB()
    history = session_db.get_messages_as_conversation(session_id)
    history = [msg for msg in history if msg.get("role") != "session_meta"]
    runtime_kwargs = _resolve_runtime_agent_kwargs()
    model = _resolve_relay_model(runtime_kwargs)
    agent_config = load_config().get("agent", {})

    agent = AIAgent(
        model=model,
        **runtime_kwargs,
        max_iterations=int(agent_config.get("max_turns", 90) or 90),
        quiet_mode=True,
        verbose_logging=False,
        session_id=session_id,
        platform=str(origin.get("platform") or entry.get("platform") or "telegram"),
        user_id=str(origin.get("user_id") or origin.get("chat_id") or "") or None,
        gateway_session_key=entry["session_key"],
        session_db=session_db,
    )
    try:
        result = agent.run_conversation(
            user_message=message,
            conversation_history=history,
            task_id=session_id,
        )
    finally:
        _cleanup_agent_resources(agent)

    response = (result or {}).get("final_response", "")
    if result and result.get("error"):
        raise RuntimeError(str(result["error"]))
    if result and result.get("failed"):
        raise RuntimeError(str(result.get("error") or "relay agent turn failed"))
    return response


def process_queued_messages_for_target(target: str) -> list[dict[str, Any]]:
    from gateway.relay_queue import read_events, replace_events

    entry = resolve_target(target)
    session_key = entry["session_key"]
    pending = read_events(session_key)
    results: list[dict[str, Any]] = []
    for idx, event in enumerate(pending):
        message = str(event.get("content") or "").strip()
        if event.get("observe_only"):
            if message:
                results.append({
                    "event": event,
                    "response": None,
                    "send_result": None,
                    "observed": True,
                })
            continue
        if not message:
            continue
        try:
            response = run_agent_turn_for_target(target, message)
            if not response:
                raise RuntimeError("empty relay agent response")
            send_result = reply_target(target, response)
            if not send_result.get("success"):
                raise RuntimeError(str(send_result.get("error") or send_result))
        except Exception:
            replace_events(session_key, pending[idx:])
            raise
        results.append({
            "event": event,
            "response": response,
            "send_result": send_result,
        })
    replace_events(session_key, [])
    return results


def reply_target(target: str, message: str) -> dict[str, Any]:
    from tools.send_message_tool import _handle_send

    _ = resolve_target(target)
    payload = {
        "target": target,
        "message": message,
    }
    result = _handle_send(payload)
    if isinstance(result, str):
        return json.loads(result)
    return result
