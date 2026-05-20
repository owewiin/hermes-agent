from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List

from agent.memory_extractor import (
    extract_precompression_memories,
    extract_session_memories,
    memory_write_to_item,
)
from agent.memory_provider import MemoryProvider
from agent.recall_index import RecallIndex


class RecallMemoryProvider(MemoryProvider):
    builtin = True

    def __init__(self):
        self._index: RecallIndex | None = None
        self._session_id = ""
        self._agent_context = "primary"

    @property
    def name(self) -> str:
        return "recall"

    def is_available(self) -> bool:
        return True

    def initialize(self, session_id: str, **kwargs) -> None:
        hermes_home = Path(kwargs.get("hermes_home") or Path.home() / ".hermes")
        self._index = RecallIndex(db_path=hermes_home / "state" / "recall_index.db")
        self._session_id = session_id
        self._agent_context = kwargs.get("agent_context", "primary")

    def get_tool_schemas(self) -> List[Dict[str, Any]]:
        return []

    def on_memory_write(self, action: str, target: str, content: str) -> None:
        if self._should_skip_writes():
            return
        self._store_items([memory_write_to_item(action=action, target=target, content=content)])

    def on_session_end(self, messages: List[Dict[str, Any]]) -> None:
        if self._should_skip_writes():
            return
        self._store_items(extract_session_memories(messages, {"session_id": self._session_id}))

    def on_pre_compress(self, messages: List[Dict[str, Any]]) -> str:
        if self._should_skip_writes():
            return ""
        items = extract_precompression_memories(messages, {"session_id": self._session_id})
        self._store_items(items)
        if not items:
            return ""
        return "Preserve these pre-compression recall notes if relevant: " + items[0]["content"]

    def prefetch(self, query: str, *, session_id: str = "") -> str:
        if not self._index:
            return ""
        rows = self._index.search_items(query, limit=6)
        if not rows:
            return ""

        sections = {
            "## Known User / Environment Facts": [],
            "## Relevant Prior Work": [],
            "## Reusable Patterns": [],
        }
        for row in rows:
            self._index.mark_used(row["id"])
            line = f"- {row['content']}"
            if row["kind"] == "profile_memory":
                sections["## Known User / Environment Facts"].append(line)
            elif row["kind"] in {"episode", "open_thread", "context_snapshot"}:
                sections["## Relevant Prior Work"].append(line)
            else:
                sections["## Reusable Patterns"].append(line)

        parts = []
        for header, values in sections.items():
            if values:
                parts.append(header + "\n" + "\n".join(values))
        return "\n\n".join(parts)

    def shutdown(self) -> None:
        self._index = None

    def _store_items(self, items: List[Dict[str, Any]]) -> None:
        if not self._index:
            return
        for item in items:
            item_id = self._index.add_item(
                kind=item["kind"],
                title=item.get("title", ""),
                content=item.get("content", ""),
                session_id=item.get("session_id") or self._session_id,
                confidence=item.get("confidence", 0.5),
                open_thread=item.get("open_thread", False),
                metadata=item.get("metadata", {}),
            )
            entities = item.get("entities") or []
            if entities:
                self._index.link_entities(item_id, entities)

    def _should_skip_writes(self) -> bool:
        return self._agent_context not in {"primary", "flush"}
