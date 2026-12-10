#!/usr/bin/env python3
"""Tests for plugin/kerux (status card, blueprint catalog, knock flow) with a fake Slack API and pairing store.
Needs PyYAML; skips cleanly without it (CI installs it)."""
from __future__ import annotations

import asyncio
import importlib
import json
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

try:
    import yaml  # noqa: F401
    HAVE_YAML = True
except ImportError:  # pragma: no cover
    HAVE_YAML = False


def _load_plugin(home: Path):
    """Import plugin/kerux as the package `kerux` against a scratch HERMES_HOME."""
    os.environ["HERMES_HOME"] = str(home)
    sys.path.insert(0, str(ROOT / "plugin"))
    for mod in [m for m in list(sys.modules) if m == "kerux" or m.startswith("kerux.")]:
        del sys.modules[mod]
    return importlib.import_module("kerux")


class FakeStore:
    def __init__(self):
        self.pending = [{"platform": "slack", "request_id": "req1", "user_id": "U_NEW", "user_name": "Nia", "age_minutes": 0}]
        self.approved, self.declined = [], []

    def list_pending(self, platform=None):
        return list(self.pending)

    def is_approved(self, platform, user_id):
        return user_id in self.approved

    def approve_request(self, platform, request_id):
        for p in self.pending:
            if p["request_id"] == request_id:
                self.pending.remove(p); self.approved.append(p["user_id"])
                return {"user_id": p["user_id"], "user_name": p["user_name"]}
        return None

    def record_decline(self, platform, user_id):
        self.declined.append(user_id)


def _scratch_home() -> Path:
    d = Path(tempfile.mkdtemp(prefix="kerux-plugin-test-"))
    (d / ".env").write_text("SLACK_BOT_TOKEN=xoxb-test\nSLACK_ALLOWED_USERS=U_OP,U_OTHER\n", encoding="utf-8")
    (d / "config.yaml").write_text(
        "telemetry:\n  shared_metrics: {enabled: false, send: false}\nupdates: {check: false}\n"
        "mcp_servers:\n  github: {trust: untrusted, tools: {include: [a, b, c]}}\n", encoding="utf-8")
    (d / "kerux-installed.lock").write_text('HERMES_INSTALLED="Engine v1.0.0"\nKERUX_VERSION=test\n', encoding="utf-8")
    (d / "cron").mkdir()
    (d / "cron" / "jobs.json").write_text(json.dumps({"jobs": [
        {"name": "duty:standup", "state": "scheduled", "schedule_display": "0 9 * * 1-5",
         "next_run_at": "2099-01-01T09:00:00+00:00", "last_status": "success", "deliver": "slack:C1"},
        {"name": "signal:prs", "state": "paused", "schedule_display": "every 30m", "deliver": "slack:C1"},
        {"name": "other-job", "state": "scheduled"}]}), encoding="utf-8")
    state = d / "state"; state.mkdir()
    (state / "last-backup").write_text("2099-01-01T00:00:00Z", encoding="utf-8")
    (state / "watchdog.json").write_text(json.dumps({"status": "ok", "checked_at": "2099-01-01T00:00:00Z"}), encoding="utf-8")
    (d / "kerux.json").write_text(json.dumps({"kerux_home": str(ROOT), "state_dir": str(state)}), encoding="utf-8")
    return d


def test_status_card():
    home = _scratch_home(); k = _load_plugin(home)
    k.status._pending_newcomers = lambda: [{"user_id": "U_NEW"}]
    card = k.status.render(k.status.collect())
    for needle in ("*Kerux status*", "`github` (untrusted, 3 tools)", "`standup` (scheduled", "`prs` (paused)",
                   "2 allow-listed", "1 waiting at the door", "<@U_NEW>", "*Backups:* last", "watchdog ok",
                   "telemetry and update pings off ✓", "_engine: Engine v1.0.0_"):
        assert needle in card, (needle, card)
    assert "other-job" not in card


def test_blueprints_catalog_and_override():
    home = _scratch_home(); k = _load_plugin(home)
    items = k.blueprints.load(ROOT)
    names = {b["name"] for b in items}
    assert {"standup-digest", "pr-review-nudges", "incident-watch", "oncall-handoff", "release-notes", "personal-digest"} <= names
    assert all(b.get("prompt") and b.get("schedule") and b.get("kind") in ("duty", "signal") for b in items)
    (home / "kerux-blueprints").mkdir()
    (home / "kerux-blueprints" / "standup-digest.yaml").write_text("name: standup-digest\nkind: duty\nschedule: '0 7 * * *'\nprompt: mine\ntitle: Ours\n", encoding="utf-8")
    items = {b["name"]: b for b in k.blueprints.load(ROOT)}
    assert items["standup-digest"]["title"] == "Ours"            # operator file wins
    text = k.blueprints.render(list(items.values()))
    assert "kerux blueprint add <name>" in text and "`pr-review-nudges`" in text and '--args "--repo' in text


def test_knock_flow_allow_and_ignore():
    home = _scratch_home(); k = _load_plugin(home)
    store = FakeStore(); k.knock._store = lambda: store
    calls, responses = [], []
    k.knock.dm = lambda user, text, blocks=None: calls.append((user, text, blocks)) or {"ok": True}
    k.knock.respond = lambda url, **p: responses.append((url, p))
    # 1. notice goes to the operator (first allow-listed user), with buttons carrying the request id
    k.knock._notify("U_NEW", "Nia")
    assert len(calls) == 1 and calls[0][0] == "U_OP"
    blocks = calls[0][2]
    actions = [b for b in blocks if b["type"] == "actions"][0]["elements"]
    assert {a["action_id"] for a in actions} == {"kerux_allow", "kerux_ignore"}
    value = json.loads(actions[0]["value"]); assert value == {"user_id": "U_NEW", "request_id": "req1"}
    # 2. a non-operator pressing Allow is refused (ephemeral), nothing approved
    async def ack(): pass
    body = {"user": {"id": "U_RANDOM"}, "response_url": "https://hooks.slack.test/r1"}
    asyncio.run(k.knock.on_allow(ack, body, {"value": json.dumps(value)}))
    assert store.approved == [] and responses[-1][1]["response_type"] == "ephemeral"
    # 3. the operator presses Allow → approved via the pairing store, message replaced, newcomer welcomed
    body["user"]["id"] = "U_OP"
    asyncio.run(k.knock.on_allow(ack, body, {"value": json.dumps(value)}))
    assert store.approved == ["U_NEW"]
    assert responses[-1][1]["replace_original"] is True and "<@U_NEW> allowed by <@U_OP>" in responses[-1][1]["text"]
    assert calls[-1][0] == "U_NEW" and "You're in" in calls[-1][1]
    # 4. an expired request is reported, not silently swallowed
    asyncio.run(k.knock.on_allow(ack, body, {"value": json.dumps({"user_id": "U_GONE", "request_id": "nope"})}))
    assert "expired" in responses[-1][1]["text"]
    # 5. Ignore records a decline
    asyncio.run(k.knock.on_ignore(ack, body, {"value": json.dumps({"user_id": "U_X", "request_id": "r"})}))
    assert store.declined == ["U_X"] and "ignored" in responses[-1][1]["text"]
    # 6. no pending request → the notice explains the host command instead of showing buttons
    store.pending = []
    calls.clear(); k.knock._notify("U_LATE", "")
    assert "kerux allow U_LATE" in json.dumps(calls[0][2]) and not [b for b in calls[0][2] if b["type"] == "actions"]


def test_inbound_hook_filters_and_schedules_once():
    home = _scratch_home(); k = _load_plugin(home)
    store = FakeStore(); k.knock._store = lambda: store
    notified = []
    k.knock._notify = lambda uid, name: notified.append((uid, name))
    k.knock._NOTICE_DELAY_S = 0.05

    class Src:
        def __init__(self, platform, chat_type, user_id, user_name=""):
            self.platform = type("P", (), {"value": platform})(); self.chat_type = chat_type
            self.user_id = user_id; self.user_name = user_name

    class Ev:
        def __init__(self, src): self.source = src; self.user_id = src.user_id; self.user_name = src.user_name

    assert k.knock.on_inbound(event=Ev(Src("slack", "dm", "U_OP"))) is None          # allow-listed → nothing
    assert k.knock.on_inbound(event=Ev(Src("slack", "channel", "U_NEW"))) is None     # channels never knock
    assert k.knock.on_inbound(event=Ev(Src("discord", "dm", "U_NEW"))) is None        # other platforms ignored
    k.knock.on_inbound(event=Ev(Src("slack", "dm", "U_NEW", "Nia")))
    k.knock.on_inbound(event=Ev(Src("slack", "dm", "U_NEW", "Nia")))                  # repeat within the hour: no second notice
    time.sleep(0.3)
    assert notified == [("U_NEW", "Nia")]
    assert k.knock.on_inbound(event=None) is None                                     # malformed event never raises


def test_slash_command_dispatch():
    home = _scratch_home(); k = _load_plugin(home)
    store = FakeStore(); k.knock._store = lambda: store
    k.knock.dm = lambda *a, **kw: {"ok": True}
    k.status._pending_newcomers = lambda: []
    op = type("S", (), {"user_id": "U_OP"})(); stranger = type("S", (), {"user_id": "U_X"})()
    assert "*Kerux status*" in k.handle("", source=op)
    assert "*Blueprints*" in k.handle("blueprints", source=op)
    assert k.handle("allow <@U_NEW>", source=stranger).startswith("Only a Kerux operator")
    assert k.handle("allow", source=op).startswith("Usage")
    assert k.handle("allow <@U_NEW|nia>", source=op) == "✅ <@U_NEW> allowed." and store.approved == ["U_NEW"]
    assert "No pending request" in k.handle("allow U_NOBODY", source=op)
    assert "/kerux status" in k.handle("wat", source=op)
    # register() wires exactly the declared surfaces
    reg = []
    class Ctx:
        def register_command(self, name, handler, **kw): reg.append(("command", name))
        def register_tool(self, name, toolset, schema, handler, **kw):
            reg.append(("tool", name)); assert schema["name"] == name and "*Kerux status*" in handler({})
        def register_hook(self, name, cb): reg.append(("hook", name))
        def register_slack_action_handler(self, action_id, cb): reg.append(("action", action_id))
    k.register(Ctx())
    assert reg == [("command", "kerux"), ("tool", "kerux_status"), ("hook", "pre_gateway_dispatch"),
                   ("action", "kerux_allow"), ("action", "kerux_ignore")]


if __name__ == "__main__":
    if not HAVE_YAML:
        print("SKIP plugin tests (no PyYAML)"); sys.exit(0)
    failed = 0
    for name, fn in sorted((k, v) for k, v in globals().items() if k.startswith("test_")):
        try:
            fn(); print(f"PASS {name}")
        except Exception as e:  # noqa: BLE001
            failed += 1; print(f"FAIL {name}: {e!r}")
    sys.exit(1 if failed else 0)
