#!/usr/bin/env python3
"""Post-process the Slack app manifest that ``hermes slack manifest`` writes so everything a Slack user or
admin reads names Kerux (stdlib only; runs in place).

What changes
  * slash-command descriptions and the Agent/Assistant blurb: the brand noun "Hermes" -> the bot name;
  * the ``/hermes`` umbrella command keeps its *name* (the Slack adapter registers exactly that command;
    renaming it would break it — upstream request: make it configurable) but gets a neutral description;
  * placeholder request URLs (Socket Mode never calls them) use the bot name's domain;
  * the ``/plan`` description drops the host path it mentions.
Nothing else is touched: scopes, events, socket mode, names of the other commands.

usage: brand_manifest.py <slack-manifest.json> [--name Kerux]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

BRAND_RE = re.compile(r"\bHermes\b")


def brand_text(text: str, name: str) -> str:
    text = re.sub(r"\s+to \.hermes/plans/", "", text)
    text = text.replace("https://hermes-agent.local/", f"https://{name.lower()}.local/")
    return BRAND_RE.sub(name, text)


def brand_manifest(manifest: dict, name: str) -> tuple[dict, int]:
    changed = 0

    def put(obj: dict, key: str, value: str) -> None:
        nonlocal changed
        if obj.get(key) != value:
            obj[key] = value
            changed += 1

    features = manifest.setdefault("features", {})
    for cmd in features.get("slash_commands", []) or []:
        if cmd.get("command") == "/hermes":
            put(cmd, "description", f"{name}: run any slash command as a subcommand (e.g. /hermes help)")
        else:
            for field in ("description", "usage_hint"):
                if isinstance(cmd.get(field), str):
                    put(cmd, field, brand_text(cmd[field], name))
        if isinstance(cmd.get("url"), str):
            put(cmd, "url", brand_text(cmd["url"], name))
    for view in ("agent_view", "assistant_view"):
        block = features.get(view)
        if isinstance(block, dict):
            for field, value in list(block.items()):
                if isinstance(value, str):
                    put(block, field, brand_text(value, name))
    info = manifest.get("display_information") or {}
    for field in ("description", "long_description"):
        if isinstance(info.get(field), str):
            put(info, field, brand_text(info[field], name))
    for key in ("request_url", "message_menu_options_url"):
        settings = manifest.get("settings") or {}
        for section in ("event_subscriptions", "interactivity"):
            block = settings.get(section)
            if isinstance(block, dict) and isinstance(block.get(key), str):
                put(block, key, brand_text(block[key], name))
    return manifest, changed


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("manifest")
    ap.add_argument("--name", default="Kerux")
    args = ap.parse_args(argv)
    path = Path(args.manifest).expanduser()
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest, changed = brand_manifest(manifest, args.name)
    path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    leftovers = [m.start() for m in BRAND_RE.finditer(path.read_text(encoding="utf-8"))]
    print(f"brand_manifest: {changed} field(s) updated; brand leftovers: {len(leftovers)}")
    return 0 if not leftovers else 1


if __name__ == "__main__":
    sys.exit(main())
