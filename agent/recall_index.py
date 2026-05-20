from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from hermes_constants import get_hermes_home


class RecallIndex:
    """Normalized SQLite-backed recall store for cross-session retrieval."""

    def __init__(self, db_path: str | Path | None = None):
        self.db_path = Path(db_path) if db_path else get_hermes_home() / "state" / "recall_index.db"
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS recall_items (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    kind TEXT NOT NULL,
                    title TEXT NOT NULL DEFAULT '',
                    content TEXT NOT NULL,
                    session_id TEXT,
                    confidence REAL NOT NULL DEFAULT 0.5,
                    open_thread INTEGER NOT NULL DEFAULT 0,
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    superseded_by INTEGER,
                    created_at REAL NOT NULL,
                    last_used_at REAL,
                    FOREIGN KEY (superseded_by) REFERENCES recall_items(id)
                );

                CREATE VIRTUAL TABLE IF NOT EXISTS recall_items_fts USING fts5(
                    title,
                    content,
                    content='recall_items',
                    content_rowid='id'
                );

                CREATE TABLE IF NOT EXISTS recall_entities (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL UNIQUE
                );

                CREATE TABLE IF NOT EXISTS recall_item_entities (
                    item_id INTEGER NOT NULL,
                    entity_id INTEGER NOT NULL,
                    PRIMARY KEY (item_id, entity_id),
                    FOREIGN KEY (item_id) REFERENCES recall_items(id) ON DELETE CASCADE,
                    FOREIGN KEY (entity_id) REFERENCES recall_entities(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS recall_edges (
                    src_item_id INTEGER NOT NULL,
                    dst_item_id INTEGER NOT NULL,
                    edge_type TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    PRIMARY KEY (src_item_id, dst_item_id, edge_type),
                    FOREIGN KEY (src_item_id) REFERENCES recall_items(id) ON DELETE CASCADE,
                    FOREIGN KEY (dst_item_id) REFERENCES recall_items(id) ON DELETE CASCADE
                );

                CREATE TRIGGER IF NOT EXISTS recall_items_ai AFTER INSERT ON recall_items BEGIN
                    INSERT INTO recall_items_fts(rowid, title, content)
                    VALUES (new.id, new.title, new.content);
                END;

                CREATE TRIGGER IF NOT EXISTS recall_items_au AFTER UPDATE ON recall_items BEGIN
                    INSERT INTO recall_items_fts(recall_items_fts, rowid, title, content)
                    VALUES('delete', old.id, old.title, old.content);
                    INSERT INTO recall_items_fts(rowid, title, content)
                    VALUES (new.id, new.title, new.content);
                END;

                CREATE TRIGGER IF NOT EXISTS recall_items_ad AFTER DELETE ON recall_items BEGIN
                    INSERT INTO recall_items_fts(recall_items_fts, rowid, title, content)
                    VALUES('delete', old.id, old.title, old.content);
                END;
                """
            )

    def add_item(
        self,
        *,
        kind: str,
        content: str,
        title: str = "",
        session_id: str | None = None,
        confidence: float = 0.5,
        open_thread: bool = False,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> int:
        now = time.time()
        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO recall_items
                    (kind, title, content, session_id, confidence, open_thread, metadata_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    kind,
                    title,
                    content,
                    session_id,
                    float(confidence),
                    1 if open_thread else 0,
                    json.dumps(metadata or {}, ensure_ascii=False),
                    now,
                ),
            )
            return int(cursor.lastrowid)

    def get_item(self, item_id: int) -> Optional[Dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM recall_items WHERE id = ?", (item_id,)).fetchone()
        return self._row_to_dict(row) if row else None

    def search_items(self, query: str, limit: int = 5) -> List[Dict[str, Any]]:
        query = (query or "").strip()
        if not query:
            return []
        fts_query = self._normalize_query(query)
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT i.*, bm25(recall_items_fts) AS rank
                FROM recall_items_fts
                JOIN recall_items i ON i.id = recall_items_fts.rowid
                WHERE recall_items_fts MATCH ?
                  AND i.superseded_by IS NULL
                ORDER BY i.open_thread DESC, rank, i.confidence DESC, i.created_at DESC
                LIMIT ?
                """,
                (fts_query, int(limit)),
            ).fetchall()
        return [self._row_to_dict(row) for row in rows]

    def mark_used(self, item_id: int) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE recall_items SET last_used_at = ? WHERE id = ?",
                (time.time(), item_id),
            )

    def supersede_item(self, old_id: int, new_id: int) -> None:
        now = time.time()
        with self._connect() as conn:
            conn.execute(
                "UPDATE recall_items SET superseded_by = ? WHERE id = ?",
                (new_id, old_id),
            )
            conn.execute(
                "INSERT OR REPLACE INTO recall_edges(src_item_id, dst_item_id, edge_type, created_at) VALUES (?, ?, 'supersedes', ?)",
                (old_id, new_id, now),
            )

    def link_entities(self, item_id: int, entities: Iterable[str]) -> None:
        cleaned = [entity.strip() for entity in entities if entity and entity.strip()]
        if not cleaned:
            return
        with self._connect() as conn:
            for entity in cleaned:
                conn.execute("INSERT OR IGNORE INTO recall_entities(name) VALUES (?)", (entity,))
                entity_id = conn.execute(
                    "SELECT id FROM recall_entities WHERE name = ?",
                    (entity,),
                ).fetchone()[0]
                conn.execute(
                    "INSERT OR IGNORE INTO recall_item_entities(item_id, entity_id) VALUES (?, ?)",
                    (item_id, entity_id),
                )

    def get_linked_entities(self, item_id: int) -> List[str]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT e.name
                FROM recall_entities e
                JOIN recall_item_entities ie ON ie.entity_id = e.id
                WHERE ie.item_id = ?
                ORDER BY e.name COLLATE NOCASE
                """,
                (item_id,),
            ).fetchall()
        return [row[0] for row in rows]

    @staticmethod
    def _normalize_query(query: str) -> str:
        terms = [term.strip() for term in query.replace("\n", " ").split() if term.strip()]
        if not terms:
            return '""'
        if len(terms) == 1:
            return f'"{terms[0]}" OR {terms[0]}*'
        return " OR ".join([f'"{term}"' for term in terms] + [f"{term}*" for term in terms])

    @staticmethod
    def _row_to_dict(row: sqlite3.Row) -> Dict[str, Any]:
        data = dict(row)
        data["open_thread"] = bool(data.get("open_thread"))
        data["metadata"] = json.loads(data.pop("metadata_json") or "{}")
        return data
