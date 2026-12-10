"""Shared helpers for Kerux monitor scripts.

Monitor scripts feed Hermes cron *monitor mode*: Hermes runs the script before the agent each tick and hashes
its exact stdout bytes. Unchanged output = the agent does not run (silent tick); changed output = the agent
runs with a "MONITOR CHANGE DETECTED" diff in its prompt. A non-zero exit is recorded as an ERROR, not as a
change, and the stored hash is left untouched. Therefore:

  * emit sorted, deterministic lines; never timestamps, counters, durations or random ordering;
  * exit non-zero (fail()) on auth/network errors instead of printing an error line — an error line would
    itself be a "change" and wake the agent;
  * keep lines short and self-describing: the agent only sees the diff plus the job prompt.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import NoReturn


def fail(message: str, code: int = 2) -> NoReturn:
    sys.stderr.write(f"monitor error: {message}\n")
    raise SystemExit(code)


def env_from_dotenv() -> dict[str, str]:
    """Process environment overlaid with $HERMES_HOME/.env (without overriding set variables).

    Hermes loads .env into the gateway process, but monitor scripts are also run by hand and from tests;
    reading the file directly keeps both paths identical. Values are never printed by any monitor.
    """
    merged = dict(os.environ)
    home = Path(os.environ.get("HERMES_HOME") or Path.home() / ".hermes")
    dotenv = home / ".env"
    if dotenv.is_file():
        for raw in dotenv.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            if line.startswith("export "):
                line = line[len("export "):]
            key, _, value = line.partition("=")
            key, value = key.strip(), value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            merged.setdefault(key, value)
    return merged


def stable_lines(lines: list[str]) -> str:
    """Sort, de-duplicate and newline-terminate; empty input renders as an empty string (= 'nothing')."""
    uniq = sorted({ln.rstrip() for ln in lines if ln and ln.strip()})
    return "".join(f"{ln}\n" for ln in uniq)
