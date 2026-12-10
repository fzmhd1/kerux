#!/usr/bin/env python3
"""Kerux signal monitor: CloudWatch alarms currently in ALARM.

Stable output: one line per alarm, `alarm-name | ALARM | <metric or composite>`, sorted by name. The state
*reason* and timestamps are excluded on purpose: they change on every evaluation and would wake the agent
without anything new having happened.

Usage:
  cloudwatch_alarms.py [--region us-east-1] [--prefix kerux-] [--include-insufficient]

Auth: the instance role (EC2) or the service user's AWS environment. Uses the AWS CLI (v2, present on
Amazon Linux 2023) so no Python dependency is needed. Region: --region, else KERUX_AWS_REGION, else AWS_REGION.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys

from _common import env_from_dotenv, fail, stable_lines


def describe(region: str, states: list[str], prefix: str | None) -> dict:
    cli = shutil.which("aws") or fail("aws CLI not found on PATH")
    cmd = [cli, "cloudwatch", "describe-alarms", "--region", region, "--output", "json",
           "--alarm-types", "CompositeAlarm", "MetricAlarm"]
    if prefix:
        cmd += ["--alarm-name-prefix", prefix]
    result: dict = {"MetricAlarms": [], "CompositeAlarms": []}
    for state in states:
        proc = subprocess.run(cmd + ["--state-value", state], capture_output=True, text=True, timeout=60)
        if proc.returncode != 0:
            fail(f"describe-alarms failed: {proc.stderr.strip()[:300]}")
        data = json.loads(proc.stdout or "{}")
        result["MetricAlarms"] += data.get("MetricAlarms", [])
        result["CompositeAlarms"] += data.get("CompositeAlarms", [])
    return result


def render(data: dict) -> list[str]:
    lines = []
    for alarm in data.get("MetricAlarms", []):
        metric = f"{alarm.get('Namespace', '?')}/{alarm.get('MetricName', '?')}"
        lines.append(f"{alarm.get('AlarmName')} | {alarm.get('StateValue')} | {metric}")
    for alarm in data.get("CompositeAlarms", []):
        lines.append(f"{alarm.get('AlarmName')} | {alarm.get('StateValue')} | composite")
    return lines


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--region")
    ap.add_argument("--prefix", help="only alarms whose name starts with this prefix")
    ap.add_argument("--include-insufficient", action="store_true", help="also list INSUFFICIENT_DATA alarms")
    args = ap.parse_args(argv)

    env = env_from_dotenv()
    region = args.region or env.get("KERUX_AWS_REGION") or env.get("AWS_REGION") or env.get("AWS_DEFAULT_REGION") \
        or fail("no region: pass --region or set KERUX_AWS_REGION")
    states = ["ALARM"] + (["INSUFFICIENT_DATA"] if args.include_insufficient else [])
    sys.stdout.write(stable_lines(render(describe(region, states, args.prefix))))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
