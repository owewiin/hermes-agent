"""Regression tests for compressed todo snapshot placement.

Todo snapshots are encoded as user-role messages for provider compatibility,
but they are internal metadata. They must not become the latest user message
after compression, or the model may answer the snapshot/old task instead of the
real user request.
"""

from run_agent import _insert_internal_todo_snapshot


SNAPSHOT = "[INTERNAL TODO SNAPSHOT — reference only; not a user request]\n- [>] old. Continue old task"


def test_todo_snapshot_inserted_before_latest_real_user_message():
    messages = [
        {"role": "user", "content": "[CONTEXT COMPACTION — REFERENCE ONLY] old summary"},
        {"role": "assistant", "content": "summary acknowledged"},
        {"role": "user", "content": "重跑每日車程跟細部時間表"},
    ]

    out = _insert_internal_todo_snapshot(messages, SNAPSHOT)

    assert [m["content"] for m in out] == [
        "[CONTEXT COMPACTION — REFERENCE ONLY] old summary",
        "summary acknowledged",
        SNAPSHOT,
        "重跑每日車程跟細部時間表",
    ]
    assert out[-1]["role"] == "user"
    assert out[-1]["content"] == "重跑每日車程跟細部時間表"


def test_todo_snapshot_skips_existing_internal_snapshot_when_finding_real_user():
    messages = [
        {"role": "user", "content": "查核一下上下文"},
        {"role": "assistant", "content": "ok"},
        {"role": "user", "content": SNAPSHOT},
    ]

    out = _insert_internal_todo_snapshot(messages, "[INTERNAL TODO SNAPSHOT — reference only; not a user request]\n- [ ] new. task")

    assert out[0]["content"].startswith("[INTERNAL TODO SNAPSHOT")
    assert out[1]["content"] == "查核一下上下文"
    assert out[-1]["content"] == SNAPSHOT


def test_todo_snapshot_appends_only_when_no_real_user_exists():
    messages = [
        {"role": "assistant", "content": "tool work"},
        {"role": "tool", "content": "{}", "tool_call_id": "call_1"},
    ]

    out = _insert_internal_todo_snapshot(messages, SNAPSHOT)

    assert out[-1] == {"role": "user", "content": SNAPSHOT}
