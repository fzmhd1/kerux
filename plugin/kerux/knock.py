"""Someone new is knocking: a teammate DMs the bot before being allow-listed → operators get Allow / Ignore.

Flow (all on existing engine behaviour, `unauthorized_dm_behavior: pair`):
  1. `pre_gateway_dispatch` sees every inbound message before auth. For a Slack DM from a user who is neither
     allow-listed nor pairing-approved we schedule a notice and return None (the engine's own pairing reply to
     the newcomer is untouched).
  2. A few seconds later the engine has recorded a pending pairing request; we look it up and DM each operator a
     Block Kit message with *Allow* and *Ignore* buttons (once per newcomer per hour).
  3. *Allow* → `PairingStore.approve_request` (the engine then also appends the id to SLACK_ALLOWED_USERS in
     .env, and authorisation is the union, so it is live immediately); the newcomer gets a welcome DM.
     *Ignore* → the engine's decline record, so they are not re-offered for a while.
Only operators (KERUX_OPERATORS, else the installer = first SLACK_ALLOWED_USERS entry) may press the buttons.
"""
from __future__ import annotations

import json
import threading
import time
from typing import Any

from .common import allowed_users, dm, logger, operators, respond

ALLOW_ACTION = "kerux_allow"
IGNORE_ACTION = "kerux_ignore"
_NOTICE_DELAY_S = 4.0
_REPEAT_AFTER_S = 3600.0
_notified: dict[str, float] = {}
_lock = threading.Lock()


def _store():
    from gateway.pairing import PairingStore

    return PairingStore()


def _is_known(user_id: str) -> bool:
    if user_id in allowed_users():
        return True
    try:
        return _store().is_approved("slack", user_id)
    except Exception:  # noqa: BLE001
        return False


def _pending_request_id(user_id: str) -> str:
    try:
        for entry in _store().list_pending("slack"):
            if entry.get("user_id") == user_id:
                return entry.get("request_id") or ""
    except Exception as exc:  # noqa: BLE001
        logger.debug("pairing store unavailable: %s", exc)
    return ""


def knock_blocks(user_id: str, user_name: str, request_id: str) -> list[dict]:
    who = f"<@{user_id}>" + (f" ({user_name})" if user_name else "")
    value = json.dumps({"user_id": user_id, "request_id": request_id})
    blocks: list[dict] = [
        {"type": "section", "text": {"type": "mrkdwn", "text": f"👋 {who} messaged me but is not on the allow-list."}},
    ]
    if request_id:
        blocks.append({"type": "context", "elements": [{"type": "mrkdwn", "text":
            "*Allow* adds them to `SLACK_ALLOWED_USERS` and takes effect immediately. *Ignore* keeps them out."}]})
        blocks.append({"type": "actions", "elements": [
            {"type": "button", "action_id": ALLOW_ACTION, "style": "primary", "value": value,
             "text": {"type": "plain_text", "text": "Allow"}},
            {"type": "button", "action_id": IGNORE_ACTION, "value": value,
             "text": {"type": "plain_text", "text": "Ignore"}},
        ]})
    else:
        blocks.append({"type": "context", "elements": [{"type": "mrkdwn", "text":
            f"No pairing request was recorded (pairing off or rate-limited). To let them in anyway run "
            f"`kerux allow {user_id}` on the host."}]})
    return blocks


def _notify(user_id: str, user_name: str) -> None:
    request_id = _pending_request_id(user_id)
    for op in operators():
        if op == user_id:
            continue
        dm(op, f"{user_name or user_id} is knocking — allow them?", knock_blocks(user_id, user_name, request_id))


def on_inbound(event: Any = None, **_: Any) -> None:
    """`pre_gateway_dispatch` hook: observe only; never changes the engine's decision."""
    try:
        source = getattr(event, "source", None)
        platform = getattr(getattr(source, "platform", None), "value", "") or ""
        if platform != "slack" or getattr(source, "chat_type", "") != "dm":
            return None
        user_id = getattr(source, "user_id", None) or getattr(event, "user_id", None) or ""
        if not user_id or _is_known(user_id):
            return None
        now = time.time()
        with _lock:
            if now - _notified.get(user_id, 0.0) < _REPEAT_AFTER_S:
                return None
            _notified[user_id] = now
        user_name = getattr(source, "user_name", None) or getattr(event, "user_name", None) or ""
        threading.Timer(_NOTICE_DELAY_S, _notify, args=(user_id, user_name)).start()
    except Exception as exc:  # noqa: BLE001 - a hook must never break dispatch
        logger.warning("knock hook: %s", exc)
    return None


def _parse(action: dict) -> dict:
    try:
        return json.loads(action.get("value") or "{}")
    except ValueError:
        return {}


async def on_allow(ack, body, action) -> None:  # noqa: ANN001 - slack_bolt signature
    await ack()
    clicker = (body.get("user") or {}).get("id", "")
    data = _parse(action)
    user_id, request_id = data.get("user_id", ""), data.get("request_id", "")
    url = body.get("response_url", "")
    if clicker not in operators():
        if url:
            respond(url, replace_original=False, response_type="ephemeral",
                    text="Only a Kerux operator can allow new people.")
        return
    result = None
    try:
        result = _store().approve_request("slack", request_id) if request_id else None
    except Exception as exc:  # noqa: BLE001
        logger.warning("approve_request failed: %s", exc)
    if result:
        if url:
            respond(url, replace_original=True, text=f"✅ <@{user_id}> allowed by <@{clicker}>.")
        dm(user_id, "You're in — a Kerux operator just allowed you. Say hi, or ask me what I can do.")
        logger.info("kerux: %s allowed %s", clicker, user_id)
    elif url:
        respond(url, replace_original=True,
                text=f"⚠️ The request for <@{user_id}> has expired. Ask them to message me once more, "
                     f"or run `kerux allow {user_id}` on the host.")


async def on_ignore(ack, body, action) -> None:  # noqa: ANN001 - slack_bolt signature
    await ack()
    clicker = (body.get("user") or {}).get("id", "")
    data = _parse(action)
    user_id = data.get("user_id", "")
    url = body.get("response_url", "")
    if clicker not in operators():
        if url:
            respond(url, replace_original=False, response_type="ephemeral",
                    text="Only a Kerux operator can decide this.")
        return
    try:
        _store().record_decline("slack", user_id)
    except Exception as exc:  # noqa: BLE001
        logger.debug("record_decline: %s", exc)
    if url:
        respond(url, replace_original=True, text=f"🚪 <@{user_id}> ignored by <@{clicker}>.")
