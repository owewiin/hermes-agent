import time

from agent.recall_index import RecallIndex


def test_recall_index_add_get_search_and_mark_used(tmp_path):
    index = RecallIndex(db_path=tmp_path / "recall.db")

    item_id = index.add_item(
        kind="episode",
        title="Implemented recall index",
        content="Added SQLite FTS-backed recall storage for Hermes memory.",
        session_id="sess-1",
        confidence=0.8,
        metadata={"source": "session_end"},
    )

    item = index.get_item(item_id)
    assert item["title"] == "Implemented recall index"
    assert item["kind"] == "episode"
    assert item["metadata"]["source"] == "session_end"

    results = index.search_items("SQLite recall storage")
    assert [row["id"] for row in results] == [item_id]

    assert item["last_used_at"] is None
    index.mark_used(item_id)
    assert index.get_item(item_id)["last_used_at"] is not None


def test_recall_index_open_thread_priority_and_entity_links(tmp_path):
    index = RecallIndex(db_path=tmp_path / "recall.db")

    episode_id = index.add_item(
        kind="episode",
        title="Done work",
        content="Finished the implementation cleanly.",
        session_id="sess-1",
    )
    thread_id = index.add_item(
        kind="open_thread",
        title="Still need to finish tests",
        content="Need to add integration coverage for auto recall injection.",
        session_id="sess-2",
        open_thread=True,
    )

    index.link_entities(thread_id, ["Hermes", "recall"])

    results = index.search_items("finish integration recall", limit=5)
    assert results[0]["id"] == thread_id
    assert results[1]["id"] == episode_id

    linked = index.get_linked_entities(thread_id)
    assert linked == ["Hermes", "recall"]


def test_recall_index_supersede_hides_old_item(tmp_path):
    index = RecallIndex(db_path=tmp_path / "recall.db")

    old_id = index.add_item(kind="profile_memory", title="Old", content="Old fact")
    new_id = index.add_item(kind="profile_memory", title="New", content="New fact")

    index.supersede_item(old_id, new_id)

    assert index.get_item(old_id)["superseded_by"] == new_id
    results = index.search_items("fact")
    assert [row["id"] for row in results] == [new_id]
