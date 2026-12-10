#!/usr/bin/env python3
"""Deep-merge an overlay YAML/JSON file into a Hermes config.yaml, or delete/list keys.

Usage:
  merge_config.py <config.yaml> <overlay.(yaml|json)>
  merge_config.py <config.yaml> --delete <dotted.key>
  merge_config.py <config.yaml> --list   <dotted.key>      # prints child keys, space-separated

Semantics: mappings merge recursively, overlay scalars and lists replace. A timestamped backup
(config.yaml.bak-<UTC>) is written before any change. PyYAML drops comments; Hermes rewrites this
file itself, so that is acceptable — the backup preserves the previous text.
Requires only the standard library plus PyYAML (present in the Hermes venv).
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import yaml


def load(path: Path) -> dict:
    if not path.exists() or path.stat().st_size == 0:
        return {}
    text = path.read_text(encoding="utf-8")
    data = json.loads(text) if path.suffix == ".json" else yaml.safe_load(text)
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise SystemExit(f"{path}: top level must be a mapping")
    return data


def deep_merge(base: dict, overlay: dict) -> dict:
    out = dict(base)
    for key, value in overlay.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = deep_merge(out[key], value)
        else:
            out[key] = value
    return out


def write_atomic(path: Path, data: dict) -> None:
    if path.exists() and path.stat().st_size > 0:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        backup = path.with_name(f"{path.name}.bak-{stamp}")
        backup.write_bytes(path.read_bytes())
        os.chmod(backup, 0o600)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".config.", dir=str(path.parent))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        yaml.safe_dump(data, fh, sort_keys=False, default_flow_style=False, allow_unicode=True)
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def walk(data: dict, dotted: str, create: bool = False):
    parts = dotted.split(".")
    node = data
    for part in parts[:-1]:
        if part not in node or not isinstance(node[part], dict):
            if not create:
                return None, parts[-1]
            node[part] = {}
        node = node[part]
    return node, parts[-1]


def main(argv: list[str]) -> int:
    if len(argv) < 3:
        print(__doc__, file=sys.stderr)
        return 2
    config_path = Path(argv[1]).expanduser()
    config = load(config_path)

    if argv[2] == "--delete":
        parent, leaf = walk(config, argv[3])
        if parent is not None and leaf in parent:
            del parent[leaf]
            write_atomic(config_path, config)
        return 0

    if argv[2] == "--list":
        parent, leaf = walk(config, argv[3])
        node = parent.get(leaf) if parent is not None else None
        if isinstance(node, dict):
            print(" ".join(sorted(node.keys())))
        return 0

    overlay = load(Path(argv[2]).expanduser())
    merged = deep_merge(config, overlay)
    if merged != config:
        write_atomic(config_path, merged)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
