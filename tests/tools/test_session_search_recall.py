import json

from tools.session_search_tool import _search_recall_index, session_search


class DummyDB:
    def search_messages(self, **kwargs):
        return []


def test_search_recall_index_returns_supplemental_results(tmp_path, monkeypatch):
    from agent.recall_index import RecallIndex

    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    index = RecallIndex()
    index.add_item(
        kind="open_thread",
        title="Continue recall work",
        content="Need to finish session_search integration for recall results.",
        open_thread=True,
        confidence=0.9,
    )

    results = _search_recall_index("session_search integration", limit=3)
    assert len(results) == 1
    assert results[0]["kind"] == "open_thread"
    assert "session_search integration" in results[0]["content"]


def test_session_search_includes_recall_results_when_transcript_search_is_empty(tmp_path, monkeypatch):
    from agent.recall_index import RecallIndex

    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    index = RecallIndex()
    index.add_item(
        kind="profile_memory",
        title="Preference",
        content="Jason wants verified recall behavior.",
        confidence=1.0,
    )

    payload = json.loads(session_search(query="verified recall", db=DummyDB(), limit=3))
    assert payload["success"] is True
    assert payload["results"] == []
    assert payload["count"] == 0
    assert len(payload["recall_results"]) == 1
    assert payload["recall_results"][0]["kind"] == "profile_memory"
