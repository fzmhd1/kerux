#!/usr/bin/env python3
"""Monitor-script contract tests: stable output regardless of input order, volatile fields excluded,
`.env` overlay semantics. Stdlib only.

Run: python3 tests/test_monitors.py
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "automations/monitors"))

import _common  # noqa: E402
import cloudwatch_alarms  # noqa: E402
import github_pulls  # noqa: E402
import jira_jql  # noqa: E402


def test_stable_lines_sorts_dedupes_and_renders_empty() -> None:
    assert _common.stable_lines(["b", "a", "b", "  ", ""]) == "a\nb\n"
    assert _common.stable_lines([]) == ""


def test_github_render_is_order_independent_and_skips_drafts() -> None:
    pulls = [
        {"number": 2, "title": "Second", "user": {"login": "bob"}, "labels": [{"name": "bug"}],
         "requested_reviewers": [{"login": "carol"}], "requested_teams": [], "draft": False, "updated_at": "T1"},
        {"number": 1, "title": "First", "user": {"login": "amy"}, "labels": [], "requested_reviewers": [],
         "requested_teams": [{"slug": "platform"}], "draft": False, "updated_at": "T2"},
        {"number": 3, "title": "WIP", "user": {"login": "dan"}, "labels": [], "requested_reviewers": [],
         "requested_teams": [], "draft": True},
    ]
    a = _common.stable_lines(github_pulls.render("o/r", pulls, review_requested=None, label=None, include_drafts=False))
    b = _common.stable_lines(github_pulls.render("o/r", list(reversed(pulls)), review_requested=None, label=None,
                                                 include_drafts=False))
    assert a == b
    assert "o/r#3" not in a and "T1" not in a and "T2" not in a
    assert "o/r#1 | First | by amy | reviewers=team:platform" in a
    only_carol = github_pulls.render("o/r", pulls, review_requested="carol", label=None, include_drafts=False)
    assert [ln.split(" | ")[0] for ln in only_carol] == ["o/r#2"]
    with_drafts = github_pulls.render("o/r", pulls, review_requested=None, label=None, include_drafts=True)
    assert any(ln.endswith("| draft") for ln in with_drafts)


def test_jira_render_excludes_volatile_fields() -> None:
    issues = [
        {"key": "OPS-2", "fields": {"summary": "Two", "status": {"name": "Open"}, "assignee": None, "updated": "now",
                                    "priority": {"name": "High"}}},
        {"key": "OPS-1", "fields": {"summary": "One", "status": {"name": "Done"},
                                    "assignee": {"displayName": "Amy"}, "updated": "later"}},
    ]
    out = _common.stable_lines(jira_jql.render(issues, extra_fields=[]))
    assert out == "OPS-1 | Done | Amy | One\nOPS-2 | Open | unassigned | Two\n"
    assert "now" not in out and "later" not in out
    with_priority = jira_jql.render(issues, extra_fields=["priority"])
    assert "priority=High" in with_priority[0]


def test_cloudwatch_render_excludes_reason_and_timestamps() -> None:
    data = {
        "MetricAlarms": [{"AlarmName": "b-cpu", "StateValue": "ALARM", "Namespace": "AWS/EC2", "MetricName": "CPUUtilization",
                          "StateReason": "Threshold Crossed at 2026-12-10T10:00:00Z", "StateUpdatedTimestamp": "2026-12-10"}],
        "CompositeAlarms": [{"AlarmName": "a-site", "StateValue": "ALARM", "StateReason": "x"}],
    }
    out = _common.stable_lines(cloudwatch_alarms.render(data))
    assert out == "a-site | ALARM | composite\nb-cpu | ALARM | AWS/EC2/CPUUtilization\n"
    assert "Threshold" not in out and "2026" not in out


def test_env_from_dotenv_overlays_without_overriding() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / ".env").write_text('KERUX_GITHUB_TOKEN="from-file"\nexport KERUX_JIRA_URL=https://j.example\n'
                                        '# comment\nKERUX_AWS_REGION=eu-west-1\n')
        old = dict(os.environ)
        try:
            os.environ["HERMES_HOME"] = tmp
            os.environ["KERUX_AWS_REGION"] = "us-east-1"
            env = _common.env_from_dotenv()
        finally:
            os.environ.clear(); os.environ.update(old)
    assert env["KERUX_GITHUB_TOKEN"] == "from-file"
    assert env["KERUX_JIRA_URL"] == "https://j.example"
    assert env["KERUX_AWS_REGION"] == "us-east-1"  # process env wins


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    failed = 0
    for t in tests:
        try:
            t(); print(f"PASS {t.__name__}")
        except Exception as exc:  # noqa: BLE001
            failed += 1; print(f"FAIL {t.__name__}: {exc!r}")
    sys.exit(1 if failed else 0)
