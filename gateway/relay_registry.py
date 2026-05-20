"""Profile-scoped registry for terminal relay attachments."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, Dict, Any

from hermes_cli.config import get_hermes_home


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_registry_path() -> Path:
    return get_hermes_home() / "relay_attachments.json"


def _load() -> dict[str, dict[str, Any]]:
    path = get_registry_path()
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except Exception:
        return {}


def _save(data: dict[str, dict[str, Any]]) -> None:
    path = get_registry_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def attach_session(
    *,
    session_key: str,
    session_id: str,
    platform: str,
    chat_id: str,
    relay_id: str,
    thread_id: str | None = None,
) -> dict[str, Any]:
    data = _load()
    record = {
        "session_key": session_key,
        "session_id": session_id,
        "platform": platform,
        "chat_id": str(chat_id),
        "thread_id": thread_id,
        "relay_id": relay_id,
        "state": "attached",
        "attached_at": _now_iso(),
        "last_heartbeat": _now_iso(),
    }
    data[session_key] = record
    _save(data)
    return record


def detach_session(session_key: str) -> bool:
    data = _load()
    if session_key not in data:
        return False
    del data[session_key]
    _save(data)
    return True


def update_heartbeat(session_key: str, *, iso_timestamp: str | None = None) -> Optional[dict[str, Any]]:
    data = _load()
    record = data.get(session_key)
    if record is None:
        return None
    record["last_heartbeat"] = iso_timestamp or _now_iso()
    data[session_key] = record
    _save(data)
    return record


def _is_fresh(record: dict[str, Any], stale_after_seconds: int = 30) -> bool:
    try:
        ts = datetime.fromisoformat(record.get("last_heartbeat", ""))
        age = (datetime.now(timezone.utc) - ts).total_seconds()
        return not (stale_after_seconds > 0 and age > stale_after_seconds)
    except Exception:
        return False


def get_attachment(session_key: str, stale_after_seconds: int = 30) -> Optional[dict[str, Any]]:
    data = _load()
    record = data.get(session_key)
    if record is None:
        return None
    if not _is_fresh(record, stale_after_seconds=stale_after_seconds):
        return None
    return record


def get_attachment_for_chat(
    *,
    platform: str,
    chat_id: str,
    thread_id: str | None = None,
    stale_after_seconds: int = 30,
) -> Optional[dict[str, Any]]:
    """Return the freshest active relay attachment for a platform chat.

    Unlike get_attachment(), this intentionally ignores the source user's
    session key. It lets a live relay attached to a Telegram group monitor all
    chat messages in that group, including messages that would normally be
    filtered before agent dispatch or belong to another per-user group bucket.
    """
    platform_norm = str(platform or "").lower()
    chat_id_norm = str(chat_id or "")
    thread_id_norm = None if thread_id is None else str(thread_id)
    matches: list[dict[str, Any]] = []
    for record in _load().values():
        if str(record.get("platform") or "").lower() != platform_norm:
            continue
        if str(record.get("chat_id") or "") != chat_id_norm:
            continue
        record_thread = record.get("thread_id")
        record_thread_norm = None if record_thread is None else str(record_thread)
        if record_thread_norm != thread_id_norm:
            continue
        if not _is_fresh(record, stale_after_seconds=stale_after_seconds):
            continue
        matches.append(record)
    if not matches:
        return None
    matches.sort(key=lambda item: str(item.get("last_heartbeat") or item.get("attached_at") or ""), reverse=True)
    return matches[0]
