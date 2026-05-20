from unittest.mock import MagicMock, patch


def test_source_mentions_recall_provider_auto_load_when_memory_enabled():
    import inspect
    from run_agent import AIAgent

    src = inspect.getsource(AIAgent.__init__)
    assert '_load_mem("recall")' in src or '_load_mem(\'recall\')' in src or 'load_memory_provider("recall")' in src or "load_memory_provider('recall')" in src


def test_memory_provider_init_loads_recall_before_external():
    cfg = {"memory": {"provider": "mem0"}, "agent": {}}

    recall_provider = MagicMock()
    recall_provider.name = "recall"
    recall_provider.is_available.return_value = True
    recall_provider.builtin = True
    external_provider = MagicMock()
    external_provider.name = "mem0"
    external_provider.is_available.return_value = True

    loaded = []

    def fake_load_memory_provider(name):
        loaded.append(name)
        if name == "recall":
            return recall_provider
        if name == "mem0":
            return external_provider
        return None

    with (
        patch("hermes_cli.config.load_config", return_value=cfg),
        patch("agent.model_metadata.get_model_context_length", return_value=204_800),
        patch("run_agent.get_tool_definitions", return_value=[]),
        patch("run_agent.check_toolset_requirements", return_value={}),
        patch("run_agent.OpenAI"),
        patch("plugins.memory.load_memory_provider", side_effect=fake_load_memory_provider),
    ):
        from run_agent import AIAgent

        agent = AIAgent(
            api_key="test-key-1234567890",
            base_url="https://openrouter.ai/api/v1",
            quiet_mode=True,
            skip_context_files=True,
            skip_memory=False,
        )

    assert loaded[:2] == ["recall", "mem0"]
    assert [p.name for p in agent._memory_manager.providers] == ["recall", "mem0"]
