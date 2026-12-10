#!/usr/bin/env python3
"""Tests for lib/datadir.py: verdict rules on synthetic probes, a live probe of a temp dir, identity record/verify,
and the mount-point resolver. Stdlib only.

Run: python3 tests/test_datadir.py
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import datadir  # noqa: E402

GIB = 1024 ** 3


def _probe(**over) -> dict:
    base = {"path": "/x", "mount_point": "/Volumes/X", "device": "/dev/disk9s1", "fstype": "apfs", "options": [],
            "st_dev": 1, "free_bytes": 50 * GIB, "total_bytes": 100 * GIB, "writable": True, "unwritable_reason": "",
            "uid_match": True, "perms_ok": True, "lock_ok": True, "sqlite_ok": True, "exec_ok": True,
            "encrypted": True, "removable": True, "volume_uuid": "U", "platform": "Darwin"}
    base.update(over)
    return base


def codes(findings, level=None):
    return [c for lv, c, _ in findings if level is None or lv == level]


def test_verdict_refuses_fat_ntfs_and_network_filesystems() -> None:
    for fs in ("exfat", "msdos", "ntfs", "fuseblk", "vfat"):
        assert "fstype" in codes(datadir.verdict(_probe(fstype=fs)), "FAIL"), fs
    for fs in ("smbfs", "cifs", "nfs", "nfs4"):
        assert "network-fs" in codes(datadir.verdict(_probe(fstype=fs)), "FAIL"), fs
    for fs in ("apfs", "ext4", "xfs", "btrfs", "zfs"):
        assert not codes(datadir.verdict(_probe(fstype=fs)), "FAIL"), fs


def test_verdict_probe_failures_and_space() -> None:
    assert "perms" in codes(datadir.verdict(_probe(perms_ok=False)), "FAIL")
    assert "locks" in codes(datadir.verdict(_probe(sqlite_ok=False)), "FAIL")
    assert "locks" in codes(datadir.verdict(_probe(lock_ok=False)), "FAIL")
    assert "noexec" in codes(datadir.verdict(_probe(exec_ok=False)), "FAIL")
    assert "unwritable" in codes(datadir.verdict(_probe(writable=False, unwritable_reason="Read-only file system")), "FAIL")
    assert "space" in codes(datadir.verdict(_probe(free_bytes=2 * GIB)), "FAIL")
    assert "space" in codes(datadir.verdict(_probe(free_bytes=8 * GIB)), "WARN")
    assert "space" not in codes(datadir.verdict(_probe(free_bytes=20 * GIB)))


def test_verdict_warnings_and_info() -> None:
    f = datadir.verdict(_probe(options=["local", "noowners"], encrypted=False, removable=True))
    assert "noowners" in codes(f, "WARN") and "encryption" in codes(f, "WARN") and "removable" in codes(f, "INFO")
    assert not codes(f, "FAIL")
    assert "encryption" in codes(datadir.verdict(_probe(encrypted=None)), "INFO")
    assert "encryption" not in codes(datadir.verdict(_probe(encrypted=None, mount_point="/")))


def test_live_probe_on_temp_dir_passes_core_checks() -> None:
    with tempfile.TemporaryDirectory() as d:
        p = datadir.probe(Path(d) / "hermes")
        assert p["writable"] and p["perms_ok"] and p["lock_ok"] and p["sqlite_ok"] and p["exec_ok"], p
        assert p["mount_point"] and p["fstype"] not in ("", "?"), p
        assert not [c for c in codes(datadir.verdict(p), "FAIL") if c != "space"], datadir.verdict(p)
        assert not list((Path(d) / "hermes").glob(".kerux-probe-*")), "probe left temp files behind"


def test_identity_record_and_verify_roundtrip() -> None:
    with tempfile.TemporaryDirectory() as d:
        target = Path(d) / "hermes"
        state = datadir.identity(datadir.probe(target))
        assert state["path"] == str(target.resolve()) and state["st_dev"] == os.stat(target).st_dev
        assert datadir.verify(state)[0] == 0
        target.rename(Path(d) / "gone")
        code, msg = datadir.verify(state)
        assert code == 2 and "not present" in msg
        # a different volume mounted at the same place → 3
        (Path(d) / "gone").rename(target)
        foreign = dict(state, st_dev=state["st_dev"] + 1, volume_uuid="not-the-same")
        assert datadir.verify(foreign)[0] == 3
        # recorded mount point no longer mounted → 2
        unmounted = dict(state, mount_point="/definitely/not/a/mount")
        assert datadir.verify(unmounted)[0] == 2


def test_mount_for_matches_df() -> None:
    with tempfile.TemporaryDirectory() as d:
        m = datadir.mount_for(Path(d))
        df_mp = datadir._df_mount_point(Path(d))
        assert df_mp is None or m["mount_point"] == df_mp, (m, df_mp)


def test_cli_inspect_json_and_exit_codes() -> None:
    import subprocess
    with tempfile.TemporaryDirectory() as d:
        out = subprocess.run([sys.executable, str(ROOT / "lib/datadir.py"), "inspect", f"{d}/h", "--json"],
                             capture_output=True, text=True)
        data = json.loads(out.stdout)
        assert "probe" in data and "findings" in data
        state = Path(d) / "state.json"
        subprocess.run([sys.executable, str(ROOT / "lib/datadir.py"), "record", f"{d}/h", "--state", str(state)], check=True,
                       capture_output=True)
        verify = [sys.executable, str(ROOT / "lib/datadir.py"), "verify", "--state", str(state)]
        assert subprocess.run(verify, capture_output=True).returncode == 0
        os.rmdir(f"{d}/h")
        assert subprocess.run(verify, capture_output=True).returncode == 2


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    failed = 0
    for t in tests:
        try:
            t(); print(f"PASS {t.__name__}")
        except Exception as exc:  # noqa: BLE001
            failed += 1; print(f"FAIL {t.__name__}: {exc!r}")
    sys.exit(1 if failed else 0)
