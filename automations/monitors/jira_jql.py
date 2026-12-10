#!/usr/bin/env python3
"""Kerux signal monitor: the result set of a Jira JQL query.

Stable output: one line per issue, `KEY | status | assignee | summary`, sorted by key. Order the JQL however
you like — the output is re-sorted so Jira's ordering never counts as a change. Volatile fields (updated,
comment counts) are deliberately excluded; include a field only if a change in it should wake the agent.

Usage:
  jira_jql.py --jql 'project = OPS AND status = "Needs Triage"' [--field priority] [--max 200]

Auth: KERUX_JIRA_URL, KERUX_ATLASSIAN_EMAIL, KERUX_ATLASSIAN_API_TOKEN (environment or $HERMES_HOME/.env) —
the same values the Atlassian connector uses. Jira Cloud REST v3 (`/rest/api/3/search/jql`).
"""
from __future__ import annotations

import argparse
import base64
import json
import sys
import urllib.error
import urllib.parse
import urllib.request

from _common import env_from_dotenv, fail, stable_lines

DEFAULT_FIELDS = ["summary", "status", "assignee"]


def search(base: str, email: str, token: str, jql: str, fields: list[str], max_results: int) -> list[dict]:
    auth = base64.b64encode(f"{email}:{token}".encode()).decode()
    headers = {"Authorization": f"Basic {auth}", "Accept": "application/json", "User-Agent": "kerux-monitor"}
    issues: list[dict] = []
    next_token: str | None = None
    while len(issues) < max_results:
        params = {"jql": jql, "fields": ",".join(fields), "maxResults": min(100, max_results - len(issues))}
        if next_token:
            params["nextPageToken"] = next_token
        url = f"{base}/rest/api/3/search/jql?" + urllib.parse.urlencode(params)
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=30) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:  # pragma: no cover - network
            fail(f"Jira API {exc.code}: {exc.reason}")
        issues.extend(data.get("issues", []))
        next_token = data.get("nextPageToken")
        if not next_token or data.get("isLast", True):
            break
    return issues


def render(issues: list[dict], extra_fields: list[str]) -> list[str]:
    lines = []
    for issue in issues:
        f = issue.get("fields") or {}
        status = ((f.get("status") or {}).get("name")) or "?"
        assignee = ((f.get("assignee") or {}).get("displayName")) or "unassigned"
        parts = [issue.get("key", "?"), status, assignee, (f.get("summary") or "").strip()]
        for name in extra_fields:
            value = f.get(name)
            if isinstance(value, dict):
                value = value.get("name") or value.get("value") or value.get("displayName")
            parts.append(f"{name}={value}")
        lines.append(" | ".join(str(p) for p in parts))
    return lines


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--jql", required=True)
    ap.add_argument("--field", action="append", default=[], help="extra field to include (repeatable)")
    ap.add_argument("--max", type=int, default=200, help="maximum issues to list (default 200)")
    args = ap.parse_args(argv)

    env = env_from_dotenv()
    base = (env.get("KERUX_JIRA_URL") or fail("KERUX_JIRA_URL is not set (kerux connect atlassian)")).rstrip("/")
    email = env.get("KERUX_ATLASSIAN_EMAIL") or fail("KERUX_ATLASSIAN_EMAIL is not set")
    token = env.get("KERUX_ATLASSIAN_API_TOKEN") or fail("KERUX_ATLASSIAN_API_TOKEN is not set")

    issues = search(base, email, token, args.jql, DEFAULT_FIELDS + args.field, args.max)
    sys.stdout.write(stable_lines(render(issues, args.field)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
