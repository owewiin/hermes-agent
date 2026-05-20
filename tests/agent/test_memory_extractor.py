from agent.memory_extractor import (
    extract_precompression_memories,
    extract_session_memories,
    memory_write_to_item,
)


def test_memory_write_to_item_maps_user_memory():
    item = memory_write_to_item(action="add", target="user", content="User prefers concise updates")
    assert item["kind"] == "profile_memory"
    assert item["target"] == "user"
    assert item["confidence"] == 1.0
    assert "concise updates" in item["content"]


def test_extract_session_memories_creates_episode_and_open_thread():
    messages = [
        {"role": "user", "content": "Please build the recall feature."},
        {"role": "assistant", "content": "I implemented the storage layer and will finish the integration tests next."},
    ]

    items = extract_session_memories(messages, {"session_id": "sess-1"})

    kinds = [item["kind"] for item in items]
    assert "episode" in kinds
    assert "open_thread" in kinds
    open_thread = next(item for item in items if item["kind"] == "open_thread")
    assert open_thread["open_thread"] is True
    assert "integration tests" in open_thread["content"]


def test_extract_precompression_memories_creates_context_snapshot():
    messages = [
        {"role": "user", "content": "We were debugging the auto recall injection path."},
        {"role": "assistant", "content": "The next step is wiring the provider into run_agent init."},
    ]

    items = extract_precompression_memories(messages, {"session_id": "sess-2"})
    assert len(items) == 1
    assert items[0]["kind"] == "context_snapshot"
    assert items[0]["confidence"] < 0.6
    assert "auto recall injection" in items[0]["content"]
