#!/usr/bin/env python3
"""Kerux signal monitor: open pull requests in one or more GitHub repositories.

Stable output contract (Hermes cron monitor mode hashes the exact bytes): one line per PR, sorted by
repository then number, no timestamps or volatile fields. Empty output means "no open PRs matching".

Usage (as a cron monitor script; Hermes runs .py monitors with its own Python):
  github_pulls.py --repo owner/name [--repo owner/name …] [--review-requested USER] [--label L] [--draft]

Auth: KERUX_GITHUB_TOKEN (read from the environment, else from $HERMES_HOME/.env). Fine-grained token with
"Pull requests: read" on the repositories is enough. Enterprise Server: set KERUX_GITHUB_API=https://ghe.example/api/v3.
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.parse
import urllib.request

from _common import env_from_dotenv, fail, stable_lines


def fetch_pulls(api: str, token: str, repo: str) -> list[dict]:
    items: list[dict] = []
    page = 1
    while True:
        url = f"{api}/repos/{repo}/pulls?" + urllib.parse.urlencode({"state": "open", "per_page": 100, "page": page})
        req = urllib.request.Request(url, headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "kerux-monitor",
        })
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                batch = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:  # pragma: no cover - network
            fail(f"GitHub API {exc.code} for {repo}: {exc.reason}")
        if not batch:
            return items
        items.extend(batch)
        if len(batch) < 100:
            return items
        page += 1


def render(repo: str, pulls: list[dict], *, review_requested: str | None, label: str | None,
           include_drafts: bool) -> list[str]:
    lines = []
    for pr in pulls:
        if pr.get("draft") and not include_drafts:
            continue
        labels = sorted(lbl.get("name", "") for lbl in pr.get("labels", []) if isinstance(lbl, dict))
        if label and label not in labels:
            continue
        reviewers = sorted(u.get("login", "") for u in pr.get("requested_reviewers", []) if isinstance(u, dict))
        teams = sorted(t.get("slug", "") for t in pr.get("requested_teams", []) if isinstance(t, dict))
        if review_requested and review_requested not in reviewers and review_requested not in teams:
            continue
        author = (pr.get("user") or {}).get("login", "?")
        parts = [f"{repo}#{pr.get('number')}", pr.get("title", "").strip(), f"by {author}"]
        if labels:
            parts.append("labels=" + ",".join(labels))
        if reviewers or teams:
            parts.append("reviewers=" + ",".join(reviewers + [f"team:{t}" for t in teams]))
        if pr.get("draft"):
            parts.append("draft")
        lines.append(" | ".join(parts))
    return lines


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--repo", action="append", required=True, help="owner/name (repeatable)")
    ap.add_argument("--review-requested", help="only PRs requesting a review from this user or team slug")
    ap.add_argument("--label", help="only PRs carrying this label")
    ap.add_argument("--draft", action="store_true", help="include draft PRs (excluded by default)")
    args = ap.parse_args(argv)

    env = env_from_dotenv()
    token = env.get("KERUX_GITHUB_TOKEN") or fail("KERUX_GITHUB_TOKEN is not set (kerux connect github)")
    api = env.get("KERUX_GITHUB_API", "https://api.github.com").rstrip("/")

    out: list[str] = []
    for repo in args.repo:
        out.extend(render(repo, fetch_pulls(api, token, repo), review_requested=args.review_requested,
                          label=args.label, include_drafts=args.draft))
    sys.stdout.write(stable_lines(out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
