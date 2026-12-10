"""`/kerux status` — one card with everything an operator checks first, built from files Kerux already keeps.

Sources (all local, all read-only): the running process (uptime), `<home>/kerux-installed.lock` (versions),
`<home>/config.yaml` (connectors, privacy pins), `<home>/cron/jobs.json` (duties and signals),
`<state>/last-backup`, `<state>/watchdog.json`, `<state>/data-dir`, the pairing store (pending newcomers).
"""
from __future__ import annotations

import json
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .common import allowed_users, hermes_home, logger, state_dir

_LOADED_AT = time.time()


def _yaml_load(path: Path) -> dict:
    try:
        import yaml

        return yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except Exception:  # noqa: BLE001
        return {}


def _read_lock(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.startswith("#"):
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip().strip('"')
    except OSError:
        pass
    return out


def _jobs(home: Path) -> list[dict]:
    try:
        data = json.loads((home / "cron" / "jobs.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    jobs = data.get("jobs", []) if isinstance(data, dict) else data
    return [j for j in jobs if isinstance(j, dict)]


def _pending_newcomers() -> list[dict]:
    try:
        from gateway.pairing import PairingStore

        return PairingStore().list_pending("slack")
    except Exception as exc:  # noqa: BLE001
        logger.debug("pairing store unavailable: %s", exc)
        return []


def _age(iso: str) -> str:
    try:
        then = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    except ValueError:
        return iso
    delta = datetime.now(timezone.utc) - then
    hours = int(delta.total_seconds() // 3600)
    return f"{hours}h ago" if hours < 48 else f"{hours // 24}d ago"


def _human_uptime(seconds: float) -> str:
    m, s = divmod(int(seconds), 60)
    h, m = divmod(m, 60)
    d, h = divmod(h, 24)
    return f"{d}d {h}h" if d else f"{h}h {m:02d}m" if h else f"{m}m {s:02d}s"


def collect() -> dict[str, Any]:
    home = hermes_home()
    state = state_dir()
    cfg = _yaml_load(home / "config.yaml")
    lock = _read_lock(home / "kerux-installed.lock")
    servers = cfg.get("mcp_servers") or {}
    connectors = []
    for name, spec in (servers.items() if isinstance(servers, dict) else []):
        spec = spec if isinstance(spec, dict) else {}
        include = (spec.get("tools") or {}).get("include") if isinstance(spec.get("tools"), dict) else None
        connectors.append({"name": name, "trust": spec.get("trust", "?"),
                           "tools": len(include) if isinstance(include, list) else None})
    duties, signals = [], []
    for job in _jobs(home):
        name = str(job.get("name") or "")
        row = {"name": name.split(":", 1)[-1], "state": job.get("state"), "schedule": job.get("schedule_display"),
               "next": job.get("next_run_at"), "last_status": job.get("last_status"), "deliver": job.get("deliver")}
        if name.startswith("duty:"):
            duties.append(row)
        elif name.startswith("signal:"):
            signals.append(row)
    telemetry = cfg.get("telemetry") or {}
    shared = telemetry.get("shared_metrics") or {} if isinstance(telemetry, dict) else {}
    privacy_off = (str(shared.get("enabled")).lower() == "false" and str(shared.get("send")).lower() == "false"
                   and str((cfg.get("updates") or {}).get("check")).lower() == "false")
    try:
        usage = shutil.disk_usage(home)
        disk = {"free_gib": round(usage.free / 2**30, 1), "total_gib": round(usage.total / 2**30, 1)}
    except OSError:
        disk = {}
    watchdog = {}
    try:
        watchdog = json.loads((state / "watchdog.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    data_dir = ""
    try:
        data_dir = (state / "data-dir").read_text(encoding="utf-8").strip().splitlines()[0]
    except (OSError, IndexError):
        pass
    last_backup = ""
    try:
        last_backup = (state / "last-backup").read_text(encoding="utf-8").strip()
    except OSError:
        pass
    return {
        "home": str(home), "data_dir": data_dir, "uptime": _human_uptime(time.time() - _LOADED_AT),
        "engine": lock.get("HERMES_INSTALLED", ""), "kerux_version": lock.get("KERUX_VERSION", ""),
        "connectors": connectors, "duties": duties, "signals": signals,
        "allowed_users": len(allowed_users()), "pending": _pending_newcomers(),
        "privacy_off": privacy_off, "disk": disk, "watchdog": watchdog, "last_backup": last_backup,
    }


def render(s: dict[str, Any]) -> str:
    """Slack mrkdwn; the adapter turns it into Block Kit."""
    lines = [f"*Kerux status* · up {s['uptime']}" + (f" · {s['kerux_version']}" if s.get("kerux_version") else "")]
    if s.get("engine"):
        lines.append(f"_engine: {s['engine']}_")
    lines.append("")
    if s["connectors"]:
        parts = [f"`{c['name']}` ({c['trust']}" + (f", {c['tools']} tools" if c["tools"] is not None else "") + ")"
                 for c in s["connectors"]]
        lines.append("*Connectors:* " + ", ".join(parts))
    else:
        lines.append("*Connectors:* none yet — `kerux connect github|atlassian|aws|postgres|mysql` on the host")
    def auto(kind: str, rows: list[dict]) -> str:
        if not rows:
            return f"*{kind}:* none — `kerux blueprint list` on the host for ready-made ones"
        bits = []
        for r in rows:
            nxt = f", next {_age(r['next']).replace(' ago', '')}" if r.get("next") and r.get("state") != "paused" else ""
            last = f", last {r['last_status']}" if r.get("last_status") else ""
            bits.append(f"`{r['name']}` ({r['state']}{nxt}{last})")
        return f"*{kind}:* " + ", ".join(bits)
    lines.append(auto("Duties", s["duties"]))
    lines.append(auto("Signals", s["signals"]))
    access = f"*Access:* {s['allowed_users']} allow-listed"
    if s["pending"]:
        who = ", ".join(f"<@{p['user_id']}>" for p in s["pending"] if p.get("user_id"))
        access += f" · *{len(s['pending'])} waiting at the door:* {who} — operators got an Allow button"
    lines.append(access)
    backup = f"*Backups:* last {_age(s['last_backup'])}" if s["last_backup"] else "*Backups:* none recorded — `kerux backup` / `kerux backup install`"
    lines.append(backup)
    if s["disk"]:
        disk = f"*Disk:* {s['disk']['free_gib']} GiB free of {s['disk']['total_gib']}"
        if s.get("data_dir"):
            disk += f" on the data dir `{s['data_dir']}`"
        if s["watchdog"]:
            disk += f" · watchdog {s['watchdog'].get('status', '?')} ({_age(str(s['watchdog'].get('checked_at', '')))})"
        lines.append(disk)
    lines.append("*Privacy:* " + ("telemetry and update pings off ✓" if s["privacy_off"] else "⚠️ telemetry pins missing — run `kerux apply-profile`"))
    return "\n".join(lines)
