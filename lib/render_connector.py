#!/usr/bin/env python3
"""Render a Kerux connector recipe (connector.yaml) into a Hermes `mcp_servers` entry.

Usage:
  render_connector.py <connector.yaml> --list-secrets            # TSV: KEY<TAB>prompt
  render_connector.py <connector.yaml> --allow-writes=false|true  # JSON {"mcp_servers": {name: {...}}}

Read-only mode (the default) adds `policy.read_only.{env,headers,args}` to the server definition and sets
`tools.include` to `policy.read_only_tools` when that list is non-empty. Write mode omits the read-only
extras and, when `policy.write_tools` is given, includes read_only_tools + write_tools. `policy.trust`
is passed through (Kerux recipes default to `untrusted`, which makes Hermes ask for approval per call).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import yaml


def load(path: Path) -> dict:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or "name" not in data or "server" not in data:
        raise SystemExit(f"{path}: not a connector recipe (needs name + server)")
    return data


def list_secrets(recipe: dict) -> str:
    rows = []
    for item in recipe.get("secrets", []):
        rows.append(f"{item['key']}\t{item.get('prompt', item['key'])}")
    return "\n".join(rows)


def render(recipe: dict, allow_writes: bool) -> dict:
    server = dict(recipe["server"])
    policy = recipe.get("policy", {})
    ro = policy.get("read_only", {}) or {}
    entry: dict = {"enabled": True}

    if server.get("type", "stdio") == "stdio":
        entry["command"] = server["command"]
        args = list(server.get("args", []))
        env = dict(server.get("env", {}))
        if not allow_writes:
            args += list(ro.get("args", []))
            env.update(ro.get("env", {}))
        if args:
            entry["args"] = args
        if env:
            entry["env"] = env
        for key in ("idle_timeout_seconds", "max_lifetime_seconds", "single_instance"):
            if key in server:
                entry[key] = server[key]
    else:
        entry["url"] = server["url"]
        headers = dict(server.get("headers", {}))
        if not allow_writes:
            headers.update(ro.get("headers", {}))
        if headers:
            entry["headers"] = headers
        for key in ("transport", "auth", "ssl_verify", "skip_preflight", "keepalive_interval"):
            if key in server:
                entry[key] = server[key]

    entry["timeout"] = int(recipe.get("timeout", 120))
    entry["trust"] = policy.get("trust", "untrusted")
    if "lazy" in server:
        entry["lazy"] = bool(server["lazy"])

    read_only_tools = list(policy.get("read_only_tools", []) or [])
    write_tools = list(policy.get("write_tools", []) or [])
    include = read_only_tools + (write_tools if allow_writes else [])
    if include:
        entry["tools"] = {"include": include}

    return {"mcp_servers": {recipe["name"]: entry}}


def main(argv: list[str]) -> int:
    if len(argv) < 3:
        print(__doc__, file=sys.stderr)
        return 2
    recipe = load(Path(argv[1]).expanduser())
    mode = argv[2]
    if mode == "--list-secrets":
        print(list_secrets(recipe))
        return 0
    if mode.startswith("--allow-writes="):
        allow = mode.split("=", 1)[1].lower() in ("1", "true", "yes")
        print(json.dumps(render(recipe, allow), indent=2))
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
