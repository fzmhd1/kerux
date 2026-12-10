"""Kerux plugin — the control surface inside Slack.

`/kerux status`            the status card (everyone allow-listed)
`/kerux blueprints`        the ready-made automations catalog and how to add one
`/kerux allow <@user|U…>`  operators only: approve a pending newcomer
`/kerux help`
Plus the Allow / Ignore buttons operators receive when someone new messages the bot (see knock.py).
"""
from __future__ import annotations

import re
from typing import Any

from . import blueprints, knock, status
from .common import kerux_home, operators

HELP = (
    "*Kerux* — `/kerux status` · `/kerux blueprints` · `/kerux allow <@user>` (operators) · `/kerux help`\n"
    "Everything else (connect a system, add a duty, back up, upgrade) runs on the host: `kerux help`."
)


def _mention_to_id(token: str) -> str:
    m = re.match(r"^<@(\w+)(\|[^>]*)?>$", token.strip())
    return m.group(1) if m else token.strip()


def handle(raw_args: str, source: Any = None, **_: Any) -> str:
    args = (raw_args or "").strip().split()
    sub = args[0].lower() if args else "status"
    caller = getattr(source, "user_id", "") or ""
    if sub in ("status", "st"):
        return status.render(status.collect())
    if sub in ("blueprints", "blueprint", "bp"):
        return blueprints.render(blueprints.load(kerux_home()))
    if sub == "allow":
        if caller not in operators():
            return "Only a Kerux operator can allow new people (KERUX_OPERATORS, or the installer)."
        if len(args) < 2:
            return "Usage: `/kerux allow <@user>`"
        user_id = _mention_to_id(args[1])
        request_id = knock._pending_request_id(user_id)
        if not request_id:
            return (f"No pending request for <@{user_id}>. Ask them to DM me once (that records a request), "
                    f"or run `kerux allow {user_id}` on the host.")
        try:
            result = knock._store().approve_request("slack", request_id)
        except Exception as exc:  # noqa: BLE001
            return f"Could not approve: {exc}"
        if not result:
            return f"The request for <@{user_id}> has expired — ask them to message me again."
        knock.dm(user_id, "You're in — a Kerux operator just allowed you. Say hi, or ask me what I can do.")
        return f"✅ <@{user_id}> allowed."
    return HELP


STATUS_TOOL_SCHEMA = {
    "name": "kerux_status",
    "description": ("Read-only health card of this Kerux deployment: gateway uptime, configured connectors, "
                    "duties and signals with their next run, allow-list size and people waiting to be allowed, "
                    "last backup, data-disk/watchdog state, privacy pins. Use it when someone asks how the bot "
                    "is doing, what is connected, what automations exist, or whether backups run."),
    "parameters": {"type": "object", "properties": {}, "required": []},
}


def _status_tool(args: Any = None, **_: Any) -> str:
    return status.render(status.collect())


def register(ctx) -> None:  # noqa: ANN001 - PluginContext
    # Slash form. Slack caps native slashes at 50 and the engine ranks plugin commands last, so on a full
    # manifest this is reached as `/hermes kerux …`; the tool below covers the natural-language path.
    ctx.register_command("kerux", handler=handle,
                         description="Kerux: status card, allow teammates, blueprint catalog",
                         args_hint="[status|blueprints|allow <@user>|help]")
    ctx.register_tool(name="kerux_status", toolset="kerux", schema=STATUS_TOOL_SCHEMA, handler=_status_tool,
                      description=STATUS_TOOL_SCHEMA["description"], emoji="🩺")
    ctx.register_hook("pre_gateway_dispatch", knock.on_inbound)
    ctx.register_slack_action_handler(knock.ALLOW_ACTION, knock.on_allow)
    ctx.register_slack_action_handler(knock.IGNORE_ACTION, knock.on_ignore)
