from __future__ import annotations

from typing import Any, Dict, List


def memory_write_to_item(*, action: str, target: str, content: str) -> Dict[str, Any]:
    return {
        "kind": "profile_memory",
        "title": f"{target} memory ({action})",
        "content": content.strip(),
        "target": target,
        "action": action,
        "confidence": 1.0,
        "open_thread": False,
        "metadata": {"source": "memory_write", "action": action, "target": target},
    }


def extract_session_memories(messages: List[Dict[str, Any]], metadata: Dict[str, Any] | None = None) -> List[Dict[str, Any]]:
    metadata = metadata or {}
    session_id = metadata.get("session_id")
    user_messages = [m.get("content", "").strip() for m in messages if m.get("role") == "user" and m.get("content")]
    assistant_messages = [m.get("content", "").strip() for m in messages if m.get("role") == "assistant" and m.get("content")]
    items: List[Dict[str, Any]] = []

    if user_messages or assistant_messages:
        summary_parts = []
        if user_messages:
            summary_parts.append(f"User request: {user_messages[-1]}")
        if assistant_messages:
            summary_parts.append(f"Assistant outcome: {assistant_messages[-1]}")
        items.append(
            {
                "kind": "episode",
                "title": "Session recap",
                "content": "\n".join(summary_parts),
                "session_id": session_id,
                "confidence": 0.7,
                "open_thread": False,
                "metadata": {"source": "session_end"},
            }
        )

    if assistant_messages:
        last = assistant_messages[-1]
        lowered = last.lower()
        if any(token in lowered for token in ["need to", "still need", "will finish", "tomorrow", "next"]):
            items.append(
                {
                    "kind": "open_thread",
                    "title": "Unfinished follow-up",
                    "content": last,
                    "session_id": session_id,
                    "confidence": 0.85,
                    "open_thread": True,
                    "metadata": {"source": "session_end", "reason": "assistant_follow_up"},
                }
            )

    return items


def extract_precompression_memories(messages: List[Dict[str, Any]], metadata: Dict[str, Any] | None = None) -> List[Dict[str, Any]]:
    metadata = metadata or {}
    session_id = metadata.get("session_id")
    bits = [m.get("content", "").strip() for m in messages if m.get("content")]
    if not bits:
        return []
    text = " ".join(bits)
    return [
        {
            "kind": "context_snapshot",
            "title": "Pre-compression context",
            "content": text,
            "session_id": session_id,
            "confidence": 0.4,
            "open_thread": False,
            "metadata": {"source": "pre_compress"},
        }
    ]
