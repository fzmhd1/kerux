"""Blueprint catalog reader (plugin side). Files: `<kerux checkout>/automations/blueprints/*.yaml` plus any
operator-added `<HERMES_HOME>/kerux-blueprints/*.yaml`. Read-only here; creating one runs on the host."""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from .common import hermes_home


def load(kerux_root: Optional[Path]) -> list[dict]:
    try:
        import yaml
    except ImportError:  # pragma: no cover
        return []
    dirs = []
    if kerux_root:
        dirs.append(Path(kerux_root) / "automations" / "blueprints")
    dirs.append(hermes_home() / "kerux-blueprints")
    out: dict[str, dict] = {}
    for d in dirs:
        if not d.is_dir():
            continue
        for path in sorted(d.glob("*.yaml")):
            try:
                data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
            except Exception:  # noqa: BLE001
                continue
            if isinstance(data, dict) and data.get("name") and data.get("prompt"):
                out[str(data["name"])] = data  # later dirs (operator) override shipped ones
    return list(out.values())


def render(items: list[dict]) -> str:
    if not items:
        return "No blueprints found — is the Kerux checkout recorded? Run `kerux apply-profile` on the host."
    lines = ["*Blueprints* — ready-made duties and signals. Add one on the host:",
             "`kerux blueprint add <name> --channel <C…|U…> [--at HH:MM] [--tz TZ]`", ""]
    for b in items:
        needs = f" · needs {', '.join(b['needs'])}" if b.get("needs") else ""
        lines.append(f"• `{b['name']}` — *{b.get('title', b['name'])}* ({b.get('kind', 'duty')}, `{b.get('schedule', '')}`{needs})")
        if b.get("summary"):
            lines.append(f"   _{b['summary']}_")
        if b.get("args_hint"):
            lines.append(f"   args: `--args \"{b['args_hint']}\"`")
    return "\n".join(lines)
