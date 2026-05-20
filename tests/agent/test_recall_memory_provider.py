from plugins.memory.recall import RecallMemoryProvider


def test_recall_provider_mirrors_memory_writes_and_prefetches(tmp_path):
    provider = RecallMemoryProvider()
    provider.initialize(
        session_id="sess-1",
        hermes_home=str(tmp_path),
        platform="cli",
        agent_context="primary",
    )

    provider.on_memory_write("add", "user", "User prefers crisp summaries")

    text = provider.prefetch("crisp summaries")
    assert "Known User / Environment Facts" in text
    assert "crisp summaries" in text


def test_recall_provider_extracts_open_thread_from_session_end(tmp_path):
    provider = RecallMemoryProvider()
    provider.initialize(
        session_id="sess-2",
        hermes_home=str(tmp_path),
        platform="cli",
        agent_context="primary",
    )

    provider.on_session_end([
        {"role": "user", "content": "Can you finish the recall integration work?"},
        {"role": "assistant", "content": "I finished the storage, but I still need to wire session_search tomorrow."},
    ])

    text = provider.prefetch("session_search integration")
    assert "Relevant Prior Work" in text
    assert "still need to wire session_search" in text


def test_recall_provider_on_pre_compress_returns_summary_hint_and_stores_snapshot(tmp_path):
    provider = RecallMemoryProvider()
    provider.initialize(
        session_id="sess-3",
        hermes_home=str(tmp_path),
        platform="cli",
        agent_context="primary",
    )

    hint = provider.on_pre_compress([
        {"role": "user", "content": "We debugged the recall provider loading."},
        {"role": "assistant", "content": "Next we should keep the unresolved task in memory."},
    ])

    assert "pre-compression recall notes" in hint.lower()
    assert "unresolved task" in provider.prefetch("unresolved task")
