"""Local cross-profile Telegram bot relay helpers.

Telegram bots do not reliably receive messages sent by other bots in groups.
This module implements a local relay for Hermes-managed Telegram bots: when one
local bot emits a leading direct mention to another local bot, we invoke the
mentioned profile locally and send the reply with the target bot's own token.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Optional

import httpx

from hermes_constants import get_default_hermes_root

logger = logging.getLogger(__name__)

_MENTION_RE = re.compile(r"^\s*@(?P<username>[A-Za-z0-9_]{4,})\b[\s,:\-–—]*(?P<rest>[\s\S]*)$")
_CACHE_TTL_SECONDS = 600
_API_TIMEOUT_SECONDS = 20
_SUBPROCESS_TIMEOUT_SECONDS = 180
_BOT_API_BASE = "https://api.telegram.org"
_GENERAL_TOPIC_THREAD_ID = "1"


@dataclass(frozen=True)
class LocalTelegramBot:
    username: str
    profile_name: str
    hermes_home: Path
    token: str
    bot_id: Optional[int] = None


_catalog_cache: dict[str, tuple[float, Dict[str, LocalTelegramBot]]] = {}


def extract_leading_telegram_mention(text: str) -> tuple[str, str] | None:
    """Return ``(username, remainder)`` when *text* starts with ``@username``."""
    if not text:
        return None
    match = _MENTION_RE.match(text)
    if not match:
        return None
    username = (match.group("username") or "").lstrip("@").strip().lower()
    if not username:
        return None
    remainder = (match.group("rest") or "").strip()
    return username, remainder


def is_probably_group_chat_id(chat_id: str | int | None) -> bool:
    """Telegram groups/supergroups use negative chat IDs."""
    try:
        return int(str(chat_id)) < 0
    except Exception:
        return False


def _normalize_message_thread_id_for_send(message_thread_id: str | None) -> str | None:
    """Match TelegramAdapter send semantics for forum General topic."""
    if message_thread_id is None:
        return None
    if str(message_thread_id) == _GENERAL_TOPIC_THREAD_ID:
        return None
    return str(message_thread_id)


def _read_dotenv_value(path: Path, key: str) -> str:
    if not path.exists():
        return ""
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        text = path.read_text(encoding="latin-1")
    prefix = f"{key}="
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or not line.startswith(prefix):
            continue
        value = line[len(prefix):].strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {'"', "'"}:
            value = value[1:-1]
        return value.strip()
    return ""


async def _telegram_get_me(token: str) -> dict:
    url = f"{_BOT_API_BASE}/bot{token}/getMe"
    async with httpx.AsyncClient(timeout=_API_TIMEOUT_SECONDS) as client:
        response = await client.get(url)
        response.raise_for_status()
        payload = response.json()
    if not payload.get("ok"):
        raise RuntimeError(f"Telegram getMe failed: {payload}")
    return payload.get("result") or {}


async def discover_local_telegram_bots(*, force_refresh: bool = False) -> Dict[str, LocalTelegramBot]:
    """Return ``username -> LocalTelegramBot`` for Hermes-managed local profiles."""
    root = get_default_hermes_root().resolve()
    cache_key = str(root)
    now = time.time()
    cached = _catalog_cache.get(cache_key)
    if cached and not force_refresh and cached[0] > now:
        return cached[1]

    candidates: list[tuple[str, Path, str]] = []
    default_env = root / ".env"
    default_token = _read_dotenv_value(default_env, "TELEGRAM_BOT_TOKEN")
    if default_token:
        candidates.append(("default", root, default_token))

    profiles_dir = root / "profiles"
    if profiles_dir.is_dir():
        for entry in sorted(profiles_dir.iterdir()):
            if not entry.is_dir():
                continue
            token = _read_dotenv_value(entry / ".env", "TELEGRAM_BOT_TOKEN")
            if token:
                candidates.append((entry.name, entry, token))

    catalog: Dict[str, LocalTelegramBot] = {}
    token_seen: set[str] = set()
    for profile_name, hermes_home, token in candidates:
        if token in token_seen:
            continue
        token_seen.add(token)
        try:
            info = await _telegram_get_me(token)
        except Exception as exc:
            logger.warning("Telegram relay catalog getMe failed for profile %s: %s", profile_name, exc)
            continue
        username = str(info.get("username") or "").lstrip("@").strip().lower()
        if not username:
            continue
        catalog[username] = LocalTelegramBot(
            username=username,
            profile_name=profile_name,
            hermes_home=hermes_home,
            token=token,
            bot_id=info.get("id"),
        )

    _catalog_cache[cache_key] = (now + _CACHE_TTL_SECONDS, catalog)
    return catalog


def _relay_prompt(*, target_username: str, source_username: str, addressed_text: str, chat_id: str) -> str:
    addressed = addressed_text.strip() or "(no additional text after the mention)"
    return (
        f"You are @{target_username}, being invoked via local Telegram relay inside Hermes. "
        f"Another local bot @{source_username} directly addressed you in a Telegram group (chat_id={chat_id}). "
        "Write a short natural reply that you would send into the group. "
        "Return ONLY the reply text. No markdown fences. No explanations.\n\n"
        f"Addressed content:\n{addressed}\n"
    )


async def _run_profile_reply(profile_name: str, prompt: str) -> str:
    cmd = [
        sys.executable,
        "-m",
        "hermes_cli.main",
        "--profile",
        profile_name,
        "chat",
        "-Q",
        "--source",
        "tool",
        "--max-turns",
        "1",
        "-q",
        prompt,
    ]
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
        cwd=str(Path(__file__).resolve().parents[1]),
        env=os.environ.copy(),
    )
    try:
        raw_out, _ = await asyncio.wait_for(proc.communicate(), timeout=_SUBPROCESS_TIMEOUT_SECONDS)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.communicate()
        raise TimeoutError(f"Relay subprocess timed out for profile {profile_name}")
    if proc.returncode != 0:
        raise RuntimeError(f"Relay subprocess failed for profile {profile_name} with code {proc.returncode}: {raw_out.decode(errors='replace')[:500]}" )
    lines = [line.strip() for line in raw_out.decode(errors="replace").splitlines() if line.strip()]
    if not lines:
        return ""
    return lines[-1].strip()


async def _send_via_token(
    token: str,
    *,
    chat_id: str,
    text: str,
    reply_to_message_id: str | None = None,
    message_thread_id: str | None = None,
) -> None:
    url = f"{_BOT_API_BASE}/bot{token}/sendMessage"
    payload: dict[str, object] = {
        "chat_id": int(str(chat_id)),
        "text": text,
        "disable_web_page_preview": True,
    }
    if reply_to_message_id:
        payload["reply_to_message_id"] = int(str(reply_to_message_id))
    if message_thread_id is not None:
        payload["message_thread_id"] = int(str(message_thread_id))
    async with httpx.AsyncClient(timeout=_API_TIMEOUT_SECONDS) as client:
        response = await client.post(url, json=payload)
        try:
            body = response.json()
        except Exception:
            body = None
    if response.status_code >= 400:
        detail = body if body is not None else response.text
        raise RuntimeError(f"Telegram sendMessage failed ({response.status_code}): {detail}")
    if not body or not body.get("ok"):
        raise RuntimeError(f"Telegram sendMessage failed: {body}")


async def maybe_relay_from_outgoing_message(
    *,
    source_bot_username: str,
    chat_id: str,
    content: str,
    sent_message_id: str | None,
    message_thread_id: str | None = None,
) -> bool:
    """Relay a leading direct bot mention to another local Telegram bot.

    Returns True when a local relay was triggered and delivered.
    """
    if not is_probably_group_chat_id(chat_id):
        return False
    mention = extract_leading_telegram_mention(content)
    if not mention:
        return False
    target_username, addressed_text = mention
    source_username = (source_bot_username or "").lstrip("@").strip().lower()
    if not target_username or target_username == source_username:
        return False

    catalog = await discover_local_telegram_bots()
    target = catalog.get(target_username)
    if not target:
        return False

    prompt = _relay_prompt(
        target_username=target.username,
        source_username=source_username or "unknown_bot",
        addressed_text=addressed_text,
        chat_id=str(chat_id),
    )
    reply_text = (await _run_profile_reply(target.profile_name, prompt)).strip()
    if not reply_text:
        logger.info("Local bot relay generated empty reply via @%s", target.username)
        return False

    if sent_message_id:
        logger.info(
            "Local bot relay via @%s skips reply_to_message_id=%s because Telegram does not allow one bot to reply to another bot's message in groups",
            target.username,
            sent_message_id,
        )
    await _send_via_token(
        target.token,
        chat_id=str(chat_id),
        text=reply_text,
        reply_to_message_id=None,
        message_thread_id=_normalize_message_thread_id_for_send(message_thread_id),
    )
    preview = reply_text if len(reply_text) <= 160 else f"{reply_text[:157]}..."
    logger.info(
        "Local bot relay delivered via @%s to chat %s thread=%s preview=%r",
        target.username,
        chat_id,
        message_thread_id,
        preview,
    )
    return True
