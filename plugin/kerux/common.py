"""Shared helpers for the Kerux plugin: paths, secrets, Slack Web API (stdlib only), operators."""
from __future__ import annotations

import json
import logging
import os
import urllib.request
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger("kerux.plugin")

SLACK_API = "https://slack.com/api/"


def hermes_home() -> Path:
    return Path(os.environ.get("HERMES_HOME") or Path.home() / ".hermes").expanduser()


def kerux_meta() -> dict:
    """`<HERMES_HOME>/kerux.json`, written by `kerux apply-profile`: where the Kerux checkout and state live."""
    try:
        return json.loads((hermes_home() / "kerux.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def kerux_home() -> Optional[Path]:
    value = kerux_meta().get("kerux_home")
    return Path(value) if value else None


def state_dir() -> Path:
    value = kerux_meta().get("state_dir")
    return Path(value) if value else Path.home() / ".kerux"


def secret(key: str) -> str:
    """A value from the profile's .env: Hermes' resolver when available, else the environment, else the file."""
    try:
        from hermes_cli.config import get_env_value  # public helper

        value = get_env_value(key)
        if value:
            return str(value)
    except Exception:  # noqa: BLE001 - optional path
        pass
    value = os.environ.get(key, "")
    if value:
        return value
    try:
        for line in (hermes_home() / ".env").read_text(encoding="utf-8").splitlines():
            if line.startswith(f"{key}="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    except OSError:
        pass
    return ""


def allowed_users() -> list[str]:
    return [u.strip() for u in secret("SLACK_ALLOWED_USERS").split(",") if u.strip()]


def operators() -> list[str]:
    """Who may approve newcomers: KERUX_OPERATORS, else the first allow-listed user (the installer)."""
    ops = [u.strip() for u in secret("KERUX_OPERATORS").split(",") if u.strip()]
    if ops:
        return ops
    users = allowed_users()
    return users[:1]


def slack_call(method: str, **payload: Any) -> dict:
    """Minimal Slack Web API call with the bot token (stdlib urllib; no SDK dependency)."""
    token = secret("SLACK_BOT_TOKEN")
    if not token:
        return {"ok": False, "error": "no_bot_token"}
    req = urllib.request.Request(
        SLACK_API + method,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:  # noqa: S310 - fixed https host
            data = json.loads(resp.read().decode("utf-8") or "{}")
    except Exception as exc:  # noqa: BLE001
        logger.warning("Slack %s failed: %s", method, exc)
        return {"ok": False, "error": str(exc)}
    if not data.get("ok"):
        logger.warning("Slack %s: %s", method, data.get("error"))
    return data


def respond(response_url: str, **payload: Any) -> None:
    """Replace or append to the message a button lives on (Slack's response_url, no token needed)."""
    req = urllib.request.Request(
        response_url, data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json; charset=utf-8"}, method="POST",
    )
    try:
        urllib.request.urlopen(req, timeout=15).read()  # noqa: S310 - Slack-provided https URL
    except Exception as exc:  # noqa: BLE001
        logger.warning("response_url post failed: %s", exc)


def dm(user_id: str, text: str, blocks: Optional[list] = None) -> dict:
    opened = slack_call("conversations.open", users=user_id)
    channel = (opened.get("channel") or {}).get("id")
    if not channel:
        return opened
    payload: dict[str, Any] = {"channel": channel, "text": text}
    if blocks:
        payload["blocks"] = blocks
    return slack_call("chat.postMessage", **payload)
