#!/usr/bin/env python3
"""Kerux data-dir checks: is this filesystem fit to hold a Hermes home (tokens, SQLite, a Python runtime)?

Used by `kerux init --data-dir`, `kerux data-dir …`, `kerux doctor` and the watchdog. Stdlib only.

  datadir.py inspect <path> [--json] [--force]   probe the filesystem; exit 1 when a FAIL finding exists (0 with --force)
  datadir.py record  <path> --state <file>       write the identity of the volume that holds <path> (mount, device, UUID)
  datadir.py verify  --state <file> [--json]     exit 0 = same volume mounted and dir present; 2 = missing/unmounted;
                                                 3 = a different volume is mounted at that path (never write there)

Why each probe exists:
  perms   0600 must stick — exFAT/FAT/NTFS silently ignore chmod, so .env would be world-readable.
  locks   Hermes keeps SQLite databases (sessions, cron); network and FAT filesystems break fcntl/WAL locking.
  exec    the per-machine Hermes runtime (venv) lives inside the home; a `noexec` mount cannot run it.
  space   runtime + sessions + backups need several GiB; refuse under 3 GiB, warn under 10 GiB.
  owners  macOS "Ignore ownership on this volume" (`noowners`) makes every file readable by any local account.
  crypt   a portable disk should be encrypted (APFS encrypted / LUKS); we warn, we cannot verify every stack.
"""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import platform
import shutil
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

GIB = 1024 ** 3
FAIL_FSTYPES = {"exfat", "msdos", "fat", "vfat", "fat32", "ntfs", "fuseblk", "ntfs3"}
NETWORK_FSTYPES = {"smbfs", "cifs", "nfs", "nfs4", "afpfs", "webdav", "sshfs", "fuse.sshfs", "9p"}


# ----------------------------------------------------------------------------- mounts
def _mounts() -> list[dict]:
    """[{mount_point, device, fstype, options}] for the current host (Linux /proc, else `mount` output)."""
    rows: list[dict] = []
    if Path("/proc/self/mounts").exists():
        for line in Path("/proc/self/mounts").read_text().splitlines():
            parts = line.split()
            if len(parts) >= 4:
                rows.append({"device": parts[0], "mount_point": parts[1].replace("\\040", " "),
                             "fstype": parts[2], "options": parts[3].split(",")})
        return rows
    try:
        out = subprocess.run(["mount"], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return rows
    for line in out.splitlines():
        # macOS/BSD: "/dev/disk3s1 on /Volumes/Kerux (apfs, local, nodev, nosuid, journaled, noowners)"
        if " on " not in line or " (" not in line:
            continue
        device, rest = line.split(" on ", 1)
        mount_point, opts = rest.rsplit(" (", 1)
        tokens = [t.strip() for t in opts.rstrip(")").split(",")]
        rows.append({"device": device.strip(), "mount_point": mount_point.strip(),
                     "fstype": tokens[0] if tokens else "?", "options": tokens[1:]})
    return rows


def _df_mount_point(path: Path) -> str | None:
    """Mount point per `df -P` — authoritative on macOS, where /Users is a firmlink into /System/Volumes/Data
    (a plain prefix match would wrongly pick the sealed system volume `/`)."""
    try:
        out = subprocess.run(["df", "-P", str(path)], capture_output=True, text=True, timeout=10).stdout.splitlines()
    except (OSError, subprocess.SubprocessError):
        return None
    if len(out) < 2:
        return None
    return out[-1].split()[-1] if out[-1].split() else None


def mount_for(path: Path) -> dict:
    resolved = str(path.resolve())
    rows = _mounts()
    df_mp = _df_mount_point(path)
    if df_mp:
        for row in rows:
            if row["mount_point"] == df_mp:
                return row
    best = {"device": "?", "mount_point": "/", "fstype": "?", "options": []}
    for row in rows:
        mp = row["mount_point"]
        if resolved == mp or resolved.startswith(mp.rstrip("/") + "/") or mp == "/":
            if len(mp) >= len(best["mount_point"]):
                best = row
    return best


def _diskutil_info(mount_point: str) -> dict:
    """macOS volume facts from `diskutil info` (best effort)."""
    if platform.system() != "Darwin":
        return {}
    try:
        out = subprocess.run(["diskutil", "info", mount_point], capture_output=True, text=True, timeout=15).stdout
    except (OSError, subprocess.SubprocessError):
        return {}
    facts = {}
    for line in out.splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            facts[k.strip()] = v.strip()
    return facts


def _linux_block_facts(device: str) -> dict:
    """Linux: is the backing device dm-crypt / removable? (best effort via lsblk)."""
    if platform.system() != "Linux" or not device.startswith("/dev/"):
        return {}
    try:
        out = subprocess.run(["lsblk", "-rno", "TYPE,RM,PKNAME", device], capture_output=True, text=True,
                             timeout=10).stdout.split()
    except (OSError, subprocess.SubprocessError):
        return {}
    facts: dict = {}
    if out:
        facts["lsblk_type"] = out[0]
        facts["removable"] = out[1] == "1" if len(out) > 1 else None
    try:  # encrypted if the device or any parent is a crypt mapping
        tree = subprocess.run(["lsblk", "-rno", "TYPE", "--inverse", device], capture_output=True, text=True,
                              timeout=10).stdout.split()
        facts["encrypted"] = "crypt" in tree
    except (OSError, subprocess.SubprocessError):
        pass
    return facts


# ----------------------------------------------------------------------------- probes
def _writable_dir(path: Path) -> tuple[bool, str]:
    try:
        path.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path, prefix=".kerux-probe-"):
            pass
        return True, ""
    except OSError as exc:
        return False, exc.strerror or str(exc)


def probe(path: Path) -> dict:
    writable, why = _writable_dir(path)
    anchor = path if path.exists() else next((p for p in path.parents if p.exists()), Path("/"))
    mount = mount_for(anchor)
    usage = shutil.disk_usage(anchor)
    result = {
        "path": str(path.resolve()), "mount_point": mount["mount_point"], "device": mount["device"],
        "fstype": mount["fstype"].lower(), "options": mount["options"], "st_dev": os.stat(anchor).st_dev,
        "free_bytes": usage.free, "total_bytes": usage.total, "writable": writable, "unwritable_reason": why,
        "uid_match": None, "perms_ok": None, "lock_ok": None, "sqlite_ok": None, "exec_ok": None,
        "encrypted": None, "removable": None, "volume_uuid": None, "platform": platform.system(),
    }
    if not writable:
        return _enrich(result, mount)
    with tempfile.TemporaryDirectory(dir=path, prefix=".kerux-probe-") as tmp:
        probe_file = Path(tmp) / "perm"
        probe_file.write_text("x")
        os.chmod(probe_file, 0o600)
        st = os.stat(probe_file)
        result["perms_ok"] = stat.S_IMODE(st.st_mode) == 0o600
        result["uid_match"] = st.st_uid == os.getuid()
        try:
            with open(Path(tmp) / "lock", "w") as fh:
                fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
                fcntl.flock(fh, fcntl.LOCK_UN)
            result["lock_ok"] = True
        except OSError:
            result["lock_ok"] = False
        try:
            con = sqlite3.connect(str(Path(tmp) / "probe.db"))
            con.execute("PRAGMA journal_mode=WAL")
            con.execute("CREATE TABLE t(x)"); con.execute("INSERT INTO t VALUES (1)"); con.commit()
            result["sqlite_ok"] = con.execute("SELECT count(*) FROM t").fetchone()[0] == 1
            con.close()
        except sqlite3.Error:
            result["sqlite_ok"] = False
        script = Path(tmp) / "exec.sh"
        script.write_text("#!/bin/sh\nexit 0\n")
        os.chmod(script, 0o755)
        try:
            result["exec_ok"] = subprocess.run([str(script)], timeout=10).returncode == 0
        except (OSError, subprocess.SubprocessError):
            result["exec_ok"] = False
    return _enrich(result, mount)


def _enrich(result: dict, mount: dict) -> dict:
    """Volume facts that do not need write access (encryption, removability, UUID)."""
    facts = _diskutil_info(mount["mount_point"])
    if facts:
        enc = (facts.get("Encrypted") or facts.get("FileVault") or "").lower()
        result["encrypted"] = True if enc.startswith("yes") else False if enc.startswith("no") else None
        loc = (facts.get("Device Location") or "").lower()
        rem = (facts.get("Removable Media") or "").lower()
        result["removable"] = ("external" in loc) or ("removable" in rem) or None
        result["volume_uuid"] = facts.get("Volume UUID") or None
    blk = _linux_block_facts(mount["device"])
    if blk:
        result["encrypted"] = blk.get("encrypted", result["encrypted"])
        result["removable"] = blk.get("removable", result["removable"])
    return result


def verdict(p: dict) -> list[tuple[str, str, str]]:
    """[(level, code, message)] — level FAIL blocks (unless --force), WARN advises, INFO informs."""
    out: list[tuple[str, str, str]] = []
    if p.get("writable") is False:
        out.append(("FAIL", "unwritable", f"cannot create files under {p['path']}: {p.get('unwritable_reason') or 'permission denied'}"))
    fs = p.get("fstype", "?")
    if fs in FAIL_FSTYPES:
        out.append(("FAIL", "fstype", f"{fs} cannot hold a Hermes home: no POSIX permissions/locking. "
                                      "Reformat the disk as APFS (encrypted) on macOS or ext4 on LUKS on Linux."))
    elif fs in NETWORK_FSTYPES:
        out.append(("FAIL", "network-fs", f"{fs} is a network filesystem: SQLite locking is unreliable. Use a local disk."))
    if p.get("perms_ok") is False:
        out.append(("FAIL", "perms", "chmod 0600 does not stick on this filesystem — secrets would be readable."))
    if p.get("lock_ok") is False or p.get("sqlite_ok") is False:
        out.append(("FAIL", "locks", "file locking / SQLite WAL failed here — Hermes databases would corrupt."))
    if p.get("exec_ok") is False:
        out.append(("FAIL", "noexec", "programs cannot execute from this mount (noexec) — the Hermes runtime lives in the home."))
    free = p.get("free_bytes") or 0
    if free < 3 * GIB:
        out.append(("FAIL", "space", f"only {free / GIB:.1f} GiB free; at least 3 GiB is required (10 GiB recommended)."))
    elif free < 10 * GIB:
        out.append(("WARN", "space", f"{free / GIB:.1f} GiB free; 10 GiB recommended (runtime + sessions + backups)."))
    if "noowners" in [o.lower() for o in p.get("options", [])]:
        out.append(("WARN", "noowners", "macOS 'Ignore ownership on this volume' is ON: any local account can read these files. "
                                        "Finder → Get Info on the volume → untick 'Ignore ownership'."))
    if p.get("uid_match") is False:
        out.append(("WARN", "owner", "files are not owned by the current user on this filesystem."))
    if p.get("encrypted") is False:
        out.append(("WARN", "encryption", "volume is not encrypted — Slack tokens and sessions sit on it in clear. "
                                          "APFS (Encrypted) / LUKS is strongly recommended for a portable disk."))
    elif p.get("encrypted") is None and p.get("mount_point") not in ("/", "/System/Volumes/Data"):
        out.append(("INFO", "encryption", "could not determine whether the volume is encrypted; make sure it is."))
    if p.get("removable"):
        out.append(("INFO", "removable", "external/removable volume: stop the gateway before unplugging "
                                         "(kerux watchdog does this when the disk disappears)."))
    return out


def identity(p: dict) -> dict:
    return {"path": p["path"], "mount_point": p["mount_point"], "device": p["device"], "fstype": p["fstype"],
            "st_dev": p["st_dev"], "volume_uuid": p.get("volume_uuid"), "recorded_at": int(time.time())}


def verify(state: dict) -> tuple[int, str]:
    """0 ok · 2 dir missing or volume not mounted · 3 different volume mounted at the same place."""
    path = Path(state["path"])
    if not path.is_dir():
        return 2, f"{path} is not present (disk unplugged or not mounted)"
    mount = mount_for(path)
    if mount["mount_point"] != state["mount_point"]:
        # The recorded mount point is gone; whatever is at the path now belongs to a parent filesystem.
        return 2, f"{state['mount_point']} is not mounted (path now resolves to {mount['mount_point']})"
    st_dev = os.stat(path).st_dev
    same_uuid = (state.get("volume_uuid") is None) or (_diskutil_info(mount["mount_point"]).get("Volume UUID") == state["volume_uuid"])
    if st_dev != state["st_dev"] and not same_uuid:
        return 3, f"a different volume is mounted at {state['mount_point']} (device {mount['device']})"
    if not same_uuid:
        return 3, f"volume UUID at {state['mount_point']} differs from the recorded data disk"
    return 0, f"{path} on {mount['device']} ({mount['fstype']}) is mounted"


# ----------------------------------------------------------------------------- CLI
def _print_report(p: dict, findings: list[tuple[str, str, str]]) -> None:
    print(f"  path      {p['path']}")
    print(f"  volume    {p['mount_point']}  device {p['device']}  type {p['fstype']}")
    print(f"  space     {p['free_bytes'] / GIB:.1f} GiB free of {p['total_bytes'] / GIB:.1f} GiB")
    flags = [k for k in ("perms_ok", "lock_ok", "sqlite_ok", "exec_ok") if p.get(k)]
    print(f"  probes    {' '.join(f.replace('_ok', '') + '✓' for f in flags) or 'none passed'}"
          f"   encrypted={p.get('encrypted')}  removable={p.get('removable')}")
    for level, code, msg in findings:
        print(f"  {level:<4} [{code}] {msg}")
    if not findings:
        print("  OK    no findings")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Kerux data-dir filesystem checks")
    sub = ap.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("inspect"); i.add_argument("path"); i.add_argument("--json", action="store_true"); i.add_argument("--force", action="store_true")
    r = sub.add_parser("record"); r.add_argument("path"); r.add_argument("--state", required=True)
    v = sub.add_parser("verify"); v.add_argument("--state", required=True); v.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    if args.cmd == "inspect":
        p = probe(Path(args.path).expanduser())
        findings = verdict(p)
        if args.json:
            print(json.dumps({"probe": p, "findings": [{"level": a, "code": b, "message": c} for a, b, c in findings]}, indent=2))
        else:
            _print_report(p, findings)
        failed = any(level == "FAIL" for level, _, _ in findings)
        return 1 if failed and not args.force else 0
    if args.cmd == "record":
        p = probe(Path(args.path).expanduser())
        state_path = Path(args.state).expanduser()
        state_path.parent.mkdir(parents=True, exist_ok=True)
        state_path.write_text(json.dumps(identity(p), indent=2) + "\n")
        print(f"recorded {p['path']} on {p['device']} ({p['fstype']}) → {state_path}")
        return 0
    if args.cmd == "verify":
        state = json.loads(Path(args.state).expanduser().read_text())
        code, msg = verify(state)
        if args.json:
            print(json.dumps({"code": code, "message": msg}))
        else:
            print(msg)
        return code
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
