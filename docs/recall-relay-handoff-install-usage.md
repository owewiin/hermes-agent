# Recall / Relay Handoff Build — Installation and Usage

This document is for agents or reviewers receiving the handoff package for the `feat/recall-relay-handoff` branch.

The branch contains work-in-progress plumbing for:

- local recall memory indexing and automatic recall injection;
- a built-in `recall` memory provider;
- local relay queue/registry helpers;
- Telegram cross-profile relay support;
- relay CLI/runtime helpers and tests.

> Status: this branch is intended for review and continuation. It is not a release build.

## Recommended path: clone the GitHub branch

The cleanest way to inspect or continue the work is to clone the pushed branch:

```bash
git clone -b feat/recall-relay-handoff https://github.com/owewiin/hermes-agent.git
cd hermes-agent
```

Create a virtual environment and install the project in editable mode:

```bash
python3.11 -m venv venv
source venv/bin/activate
python -m pip install -U pip
python -m pip install -e ".[dev,messaging]"
```

Smoke check:

```bash
python -m hermes_cli.main --help
python -m pytest tests/gateway/test_relay_queue.py -q
```

## Installing from the full source archive

If you received a full source archive instead of cloning from GitHub, use one of these files:

- `hermes-agent-review-20260520-082003.zip`
- `hermes-agent-review-20260520-082003-src.tar.xz`

### Extract the zip package

```bash
mkdir -p ~/review-hermes
cd ~/review-hermes
python3 -m zipfile -e /path/to/hermes-agent-review-20260520-082003.zip .
cd hermes-agent
```

### Extract the tar.xz package

```bash
mkdir -p ~/review-hermes
cd ~/review-hermes
tar -xJf /path/to/hermes-agent-review-20260520-082003-src.tar.xz
cd hermes-agent
```

Then install the project:

```bash
python3.11 -m venv venv
source venv/bin/activate
python -m pip install -U pip
python -m pip install -e ".[dev,messaging]"
```

## Applying the small Discord changes package

The Discord-safe package is intentionally smaller and only contains modified/untracked files from the worktree:

- `hermes-agent-review-20260520-082003-changes.zip`

It is **not** a standalone install. Apply it on top of a clean Hermes checkout:

```bash
git clone https://github.com/NousResearch/hermes-agent.git
cd hermes-agent
git checkout -b review/recall-relay-handoff

mkdir -p /tmp/hermes-changes
python3 -m zipfile -e /path/to/hermes-agent-review-20260520-082003-changes.zip /tmp/hermes-changes
cp -a /tmp/hermes-changes/. .
```

Then install:

```bash
python3.11 -m venv venv
source venv/bin/activate
python -m pip install -U pip
python -m pip install -e ".[dev,messaging]"
```

## Running Hermes from this checkout

After activating the virtual environment:

```bash
source venv/bin/activate
python -m hermes_cli.main
```

For a temporary shell alias:

```bash
alias hermes='python -m hermes_cli.main'
hermes --help
```

## Relay CLI usage

The relay helpers are exposed through the Hermes CLI relay command path in this branch.

Basic flow:

1. Start or identify a live gateway session for the messaging target.
2. Attach a local relay to the target.
3. Poll or process queued messages.
4. Detach when done.

Example target format:

```text
telegram:<chat_id>
telegram:<chat_id>:<thread_id>
```

Typical commands while running from this checkout:

```bash
python -m hermes_cli.main relay status
python -m hermes_cli.main relay attach telegram:-1001234567890
python -m hermes_cli.main relay poll telegram:-1001234567890
python -m hermes_cli.main relay run telegram:-1001234567890
python -m hermes_cli.main relay detach telegram:-1001234567890
```

If your installed entry point points at this checkout, the same commands can be run as:

```bash
hermes relay status
hermes relay attach telegram:-1001234567890
hermes relay poll telegram:-1001234567890
hermes relay run telegram:-1001234567890
hermes relay detach telegram:-1001234567890
```

## Local recall memory provider

The branch adds a local `recall` memory provider under:

```text
plugins/memory/recall/
```

It is designed to participate in the memory-provider lifecycle and expose recall snippets for automatic turn-start context injection.

For review, start with these files:

```text
agent/memory_extractor.py
agent/recall_index.py
plugins/memory/recall/__init__.py
run_agent.py
tools/session_search_tool.py
```

Useful targeted tests:

```bash
python -m pytest tests/agent/test_memory_extractor.py -q
python -m pytest tests/agent/test_recall_index.py -q
python -m pytest tests/agent/test_recall_memory_provider.py -q
python -m pytest tests/run_agent/test_auto_recall_injection.py -q
python -m pytest tests/tools/test_session_search_recall.py -q
```

## Relay implementation files

For relay review, start with:

```text
gateway/relay_queue.py
gateway/relay_registry.py
gateway/telegram_cross_profile.py
gateway/platforms/telegram.py
gateway/run.py
gateway/session.py
hermes_cli/relay.py
hermes_cli/relay_ui.py
```

Useful targeted tests:

```bash
python -m pytest tests/gateway/test_relay_queue.py -q
python -m pytest tests/gateway/test_relay_registry.py -q
python -m pytest tests/gateway/test_telegram_cross_profile_relay.py -q
python -m pytest tests/gateway/test_auto_relay_attach.py -q
python -m pytest tests/hermes_cli/test_relay_cli.py -q
python -m pytest tests/hermes_cli/test_relay_command.py -q
python -m pytest tests/hermes_cli/test_relay_runtime.py -q
python -m pytest tests/hermes_cli/test_relay_ui.py -q
```

## Known verification status

At handoff time, the targeted test batch was run with:

```bash
./scripts/run_tests.sh \
  tests/agent/test_context_compressor.py \
  tests/agent/test_memory_extractor.py \
  tests/agent/test_recall_index.py \
  tests/agent/test_recall_memory_provider.py \
  tests/gateway/test_auto_relay_attach.py \
  tests/gateway/test_relay_queue.py \
  tests/gateway/test_relay_registry.py \
  tests/gateway/test_session.py \
  tests/gateway/test_telegram_cross_profile_relay.py \
  tests/hermes_cli/test_relay_cli.py \
  tests/hermes_cli/test_relay_command.py \
  tests/hermes_cli/test_relay_runtime.py \
  tests/hermes_cli/test_relay_ui.py \
  tests/run_agent/test_auto_recall_injection.py \
  tests/run_agent/test_internal_todo_snapshot_placement.py \
  tests/run_agent/test_tool_message_integrity.py \
  tests/tools/test_session_search_recall.py \
  tests/tools/test_todo_tool.py \
  -q
```

Observed result:

```text
234 passed, 9 failed, 1 import error
```

Known failing areas from that run:

- `tools.session_search_tool` does not yet export `_search_recall_index` expected by `tests/tools/test_session_search_recall.py`.
- relay auto-attach / Telegram relay tests expect symbols or methods that are not fully wired yet.
- auto recall provider initialization tests expect the `recall` provider to load before external providers.
- tool-call message integrity tests still expect stricter sanitizer behavior.

## Safety notes

- Do not install this WIP checkout over a production Hermes install unless you intentionally want to test this branch.
- Prefer an isolated clone and virtual environment.
- Keep `.env`, profile config, and gateway tokens outside the archive. Configure credentials locally after install.
- If testing gateway behavior, use a test profile or test bot token first.

## Cleanup

To remove the review install:

```bash
deactivate 2>/dev/null || true
rm -rf ~/review-hermes
```

If you added a temporary alias, remove it from your shell config or start a new shell.
