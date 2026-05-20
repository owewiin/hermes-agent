"""Regression tests for tool_call/tool message sequence integrity."""

from run_agent import AIAgent
from agent.context_compressor import ContextCompressor


def _tc(call_id, name="read_file"):
    return {
        "id": call_id,
        "type": "function",
        "function": {"name": name, "arguments": "{}"},
    }


def _assistant(*tool_calls, content="calling"):
    return {"role": "assistant", "content": content, "tool_calls": list(tool_calls)}


def _tool(call_id, content="ok"):
    return {"role": "tool", "tool_call_id": call_id, "content": content}


def test_preflight_inserts_missing_tool_messages_immediately_after_call_block():
    messages = [
        {"role": "user", "content": "go"},
        _assistant(_tc("call_1"), _tc("call_2")),
        _tool("call_1", "first done"),
        {"role": "user", "content": "next"},
        _tool("call_2", "late orphan"),
    ]

    sanitized = AIAgent._sanitize_api_messages(messages)

    assert sanitized[1]["role"] == "assistant"
    assert sanitized[2] == _tool("call_1", "first done")
    assert sanitized[3]["role"] == "tool"
    assert sanitized[3]["tool_call_id"] == "call_2"
    assert "Execution failed" in sanitized[3]["content"]
    assert sanitized[4] == {"role": "user", "content": "next"}
    assert all(m.get("content") != "late orphan" for m in sanitized)


def test_preflight_strips_tool_calls_when_no_call_id_is_available():
    messages = [
        _assistant({"type": "function", "function": {"name": "read_file", "arguments": "{}"}}),
        {"role": "user", "content": "after"},
    ]

    sanitized = AIAgent._sanitize_api_messages(messages)

    assert sanitized == [
        {"role": "assistant", "content": "calling"},
        {"role": "user", "content": "after"},
    ]


def test_compression_sanitizer_drops_incomplete_assistant_tool_block_atomically():
    compressor = ContextCompressor("test-model", quiet_mode=True, config_context_length=200000)
    messages = [
        {"role": "user", "content": "before"},
        _assistant(_tc("call_1"), _tc("call_2")),
        _tool("call_1"),
        {"role": "user", "content": "after"},
    ]

    sanitized = compressor._sanitize_tool_pairs(messages)

    assert sanitized == [
        {"role": "user", "content": "before"},
        {"role": "user", "content": "after"},
    ]


def test_compression_sanitizer_keeps_complete_tool_block():
    compressor = ContextCompressor("test-model", quiet_mode=True, config_context_length=200000)
    messages = [
        {"role": "user", "content": "before"},
        _assistant(_tc("call_1"), _tc("call_2")),
        _tool("call_1"),
        _tool("call_2"),
        {"role": "user", "content": "after"},
    ]

    assert compressor._sanitize_tool_pairs(messages) == messages
