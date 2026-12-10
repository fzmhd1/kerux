#!/usr/bin/env python3
"""Validate every connectors/*/connector.yaml against the JSON schema and exercise the renderer.

Run: python3 tests/test_connectors_schema.py   (needs pyyaml + jsonschema; `scripts/lint.sh` finds them)
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import jsonschema
import yaml

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = json.loads((ROOT / "connectors/schema/connector.schema.json").read_text())
RENDERER = ROOT / "lib/render_connector.py"
MERGER = ROOT / "lib/merge_config.py"


def recipes() -> list[Path]:
    found = sorted(ROOT.glob("connectors/*/connector.yaml"))
    assert found, "no connector recipes found"
    return found


def test_schema() -> None:
    validator = jsonschema.Draft202012Validator(SCHEMA)
    for path in recipes():
        data = yaml.safe_load(path.read_text())
        errors = sorted(validator.iter_errors(data), key=lambda e: list(e.path))
        assert not errors, f"{path}: " + "; ".join(e.message for e in errors)
        assert data["name"] == path.parent.name, f"{path}: name must match directory"
        # every ${env:KEY} referenced by the server must be declared in secrets
        declared = {s["key"] for s in data.get("secrets", [])}
        referenced = set()
        for value in json.dumps(data["server"]).split("${env:")[1:]:
            referenced.add(value.split("}")[0])
        missing = referenced - declared
        assert not missing, f"{path}: server references undeclared secrets {sorted(missing)}"


def test_renderer() -> None:
    for path in recipes():
        for allow in ("false", "true"):
            out = subprocess.run(
                [sys.executable, str(RENDERER), str(path), f"--allow-writes={allow}"],
                check=True, capture_output=True, text=True,
            ).stdout
            rendered = json.loads(out)
            name = path.parent.name
            entry = rendered["mcp_servers"][name]
            assert entry["enabled"] is True
            assert entry["trust"] in ("untrusted", "full")
            assert ("command" in entry) != ("url" in entry), f"{path}: exactly one of command/url"
        secrets = subprocess.run(
            [sys.executable, str(RENDERER), str(path), "--list-secrets"],
            check=True, capture_output=True, text=True,
        ).stdout.strip()
        data = yaml.safe_load(path.read_text())
        expected = len(data.get("secrets", []))
        got = len([line for line in secrets.splitlines() if line.strip()])
        assert got == expected, f"{path}: --list-secrets printed {got}, expected {expected}"


def test_read_only_extras_only_in_read_only_mode() -> None:
    aws = ROOT / "connectors/aws/connector.yaml"
    ro = json.loads(subprocess.run([sys.executable, str(RENDERER), str(aws), "--allow-writes=false"],
                                   check=True, capture_output=True, text=True).stdout)
    rw = json.loads(subprocess.run([sys.executable, str(RENDERER), str(aws), "--allow-writes=true"],
                                   check=True, capture_output=True, text=True).stdout)
    assert "--read-only" in ro["mcp_servers"]["aws"]["args"]
    assert "--read-only" not in rw["mcp_servers"]["aws"]["args"]


def test_merge_config(tmp_dir: Path) -> None:
    cfg = tmp_dir / "config.yaml"
    cfg.write_text("model:\n  provider: bedrock\nslack:\n  require_mention: false\n  allowed_channels: [C1]\n")
    overlay = tmp_dir / "overlay.yaml"
    overlay.write_text("slack:\n  require_mention: true\nplatforms:\n  slack:\n    extra:\n      rich_blocks: true\n")
    subprocess.run([sys.executable, str(MERGER), str(cfg), str(overlay)], check=True)
    merged = yaml.safe_load(cfg.read_text())
    assert merged["model"]["provider"] == "bedrock", "untouched keys survive"
    assert merged["slack"]["require_mention"] is True, "overlay scalar wins"
    assert merged["slack"]["allowed_channels"] == ["C1"], "sibling keys survive"
    assert merged["platforms"]["slack"]["extra"]["rich_blocks"] is True
    assert list(tmp_dir.glob("config.yaml.bak-*")), "backup written"
    subprocess.run([sys.executable, str(MERGER), str(cfg), "--delete", "platforms.slack"], check=True)
    assert "slack" not in yaml.safe_load(cfg.read_text())["platforms"]
    listed = subprocess.run([sys.executable, str(MERGER), str(cfg), "--list", "slack"],
                            check=True, capture_output=True, text=True).stdout.split()
    assert listed == ["allowed_channels", "require_mention"]


def main() -> int:
    import tempfile
    failures = 0
    tests = [test_schema, test_renderer, test_read_only_extras_only_in_read_only_mode]
    for test in tests:
        try:
            test()
            print(f"PASS {test.__name__}")
        except AssertionError as exc:
            failures += 1
            print(f"FAIL {test.__name__}: {exc}")
    with tempfile.TemporaryDirectory() as tmp:
        try:
            test_merge_config(Path(tmp))
            print("PASS test_merge_config")
        except AssertionError as exc:
            failures += 1
            print(f"FAIL test_merge_config: {exc}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
