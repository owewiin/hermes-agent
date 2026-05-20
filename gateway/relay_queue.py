"""File-backed relay queue for attached terminal sessions."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from hermes_cli.config import get_hermes_home
from gateway.platforms.base import MessageEvent, MessageType


def _build_event_content(event: MessageEvent) -> str:
    text = (event.text or "").strip()
    if text:
        return text
    if getattr(event, "media_urls", None):
        first_url = event.media_urls[0]
        media_type = (event.media_types[0] if getattr(event, "media_types", None) else "") or ""
        if media_type.startswith("image/") or getattr(event, "message_type", None) == MessageType.PHOTO:
            return f"[User sent an image: {first_url}]"
        if media_type.startswith("audio/"):
            return f"[User sent audio: {first_url}]"
        return f"[User sent a file: {first_url}]"
    message_type = getattr(event, "message_type", None)
    if message_type == MessageType.PHOTO:
        return "[User sent an image]"
    if message_type == MessageType.AUDIO:
        return "[User sent audio]"
    if message_type == MessageType.DOCUMENT:
        return "[User sent a file]"
    return ""


def _queue_dir() -> Path:
    path = get_hermes_home() / "relay_queue"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _queue_path(session_key: str) -> Path:
    digest = hashlib.sha256(session_key.encode("utf-8")).hexdigest()[:16]
    return _queue_dir() / f"{digest}.jsonl"


def enqueue_event(
    *,
    session_key: str,
    event: MessageEvent,
    relay_id: str,
    observe_only: bool = False,
    reason: str | None = None,
) -> Path:
    payload = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "session_key": session_key,
        "relay_id": relay_id,
        "source_platform": event.source.platform.value if hasattr(event.source.platform, "value") else str(event.source.platform),
        "source_chat_id": str(event.source.chat_id),
        "source_thread_id": getattr(event.source, "thread_id", None),
        "source_user_id": getattr(event.source, "user_id", None),
        "source_user_name": getattr(event.source, "user_name", None),
        "message_id": event.message_id,
        "role": "user",
        "content": _build_event_content(event),
        "observe_only": bool(observe_only),
        "reason": reason,
    }
    path = _queue_path(session_key)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(payload, ensure_ascii=False) + "\n")
    return path


def read_events(session_key: str) -> list[dict]:
    path = _queue_path(session_key)
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def replace_events(session_key: str, events: list[dict]) -> None:
    path = _queue_path(session_key)
    if not events:
        path.write_text("", encoding="utf-8")
        return
    with path.open("w", encoding="utf-8") as f:
        for event in events:
            f.write(json.dumps(event, ensure_ascii=False) + "\n")


def drain_events(session_key: str) -> list[dict]:
    path = _queue_path(session_key)
    items = read_events(session_key)
    if path.exists():
        path.write_text("", encoding="utf-8")
    return items
