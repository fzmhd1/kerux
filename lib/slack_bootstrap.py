#!/usr/bin/env python3
"""Kerux Slack bootstrap: create the Slack app, install it, mint both tokens — with two human actions.

Human actions (the only ones Slack does not expose an API for):
  1. Generate an *App Configuration Token* once at https://api.slack.com/apps ("Your App Configuration Tokens")
     and paste it when prompted. It is scoped to one user + one workspace, lives 12 hours, and is never stored.
  2. Click **Allow** in the browser when Slack asks to install the app.

Everything else is automated with Slack's own APIs:
  tooling.tokens.rotate   (only if a refresh token xoxe-1-… was pasted instead of an access token)
  apps.manifest.create    → app_id + client credentials                      (documented)
  oauth/v2/authorize → local http://localhost:<port>/oauth/callback → oauth.v2.access → bot token xoxb-…
  apps.token.create       → Socket Mode app-level token xapp-… (connections:write)
                            (used by Slack's own app-settings UI; not in the public reference — on failure
                             the operator is guided to generate it manually, nothing else changes)
  auth.test, apps.connections.open, conversations.open + chat.postMessage → self-check and a welcome DM.

The installing user becomes the first entry of SLACK_ALLOWED_USERS, so the deny-by-default allow-list is
satisfied without anyone hunting for a member ID.

Stdlib only. Usage (normally via `kerux init` / `kerux slack-bootstrap`):
  slack_bootstrap.py --manifest ~/.hermes/slack-manifest.json --env ~/.hermes/.env [--port N] [--no-browser]
                     [--out tokens.json] [--api-base URL] [--authorize-base URL]
Environment: SLACK_CONFIG_TOKEN may carry the configuration token (for tests/CI); otherwise prompted without echo.
"""
from __future__ import annotations

import argparse
import getpass
import http.server
import json
import os
import secrets
import socket
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path

DEFAULT_API_BASE = "https://slack.com/api"
DEFAULT_AUTHORIZE_BASE = "https://slack.com/oauth/v2/authorize"
CALLBACK_PATH = "/oauth/callback"
OAUTH_TIMEOUT_S = 300
APP_TOKEN_NAME = "kerux-socket-mode"


class BootstrapError(RuntimeError):
    pass


def mask(token: str) -> str:
    return token[:9] + "…" if token else "(empty)"


# ----------------------------------------------------------------------------- Slack HTTP
_DEFAULT_TOKEN = object()  # sentinel: "use the client's configuration token"


class SlackAPI:
    def __init__(self, api_base: str, token: str | None = None):
        self.api_base = api_base.rstrip("/")
        self.token = token

    def call(self, method: str, token=_DEFAULT_TOKEN, **params) -> dict:
        """POST a Slack Web API method. ``token`` overrides the bearer; ``token=None`` sends none at all
        (oauth.v2.access authenticates with client_id/client_secret and must never see the config token)."""
        data = urllib.parse.urlencode({k: v for k, v in params.items() if v is not None}).encode()
        headers = {"Content-Type": "application/x-www-form-urlencoded", "User-Agent": "kerux-bootstrap"}
        tok = self.token if token is _DEFAULT_TOKEN else token
        if tok:
            headers["Authorization"] = f"Bearer {tok}"
        req = urllib.request.Request(f"{self.api_base}/{method}", data=data, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                body = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raise BootstrapError(f"{method}: HTTP {exc.code} {exc.reason}") from exc
        except urllib.error.URLError as exc:
            raise BootstrapError(f"{method}: {exc.reason}") from exc
        if not body.get("ok"):
            detail = body.get("error", "unknown_error")
            errs = body.get("errors")
            if errs:
                detail += " — " + "; ".join(f"{e.get('pointer', '')}: {e.get('message', '')}" for e in errs)
            raise BootstrapError(f"{method}: {detail}")
        return body


# ----------------------------------------------------------------------------- helpers
def classify_config_token(raw: str) -> str:
    """'access' for xoxe.xoxp-… configuration access tokens, 'refresh' for xoxe-1-… refresh tokens."""
    tok = raw.strip()
    if tok.startswith("xoxe.xoxp-"):
        return "access"
    if tok.startswith("xoxe-1-"):
        return "refresh"
    raise BootstrapError("that is not an App Configuration token (expected xoxe.xoxp-… or xoxe-1-…)")


def free_port(preferred: int | None = None) -> int:
    for candidate in ([preferred] if preferred else []) + [0]:
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", candidate))
                return s.getsockname()[1]
            except OSError:
                continue
    raise BootstrapError("no free local port for the OAuth callback")


def with_redirect_url(manifest: dict, redirect_url: str) -> dict:
    """Return a copy of the manifest whose oauth_config.redirect_urls contains redirect_url."""
    out = json.loads(json.dumps(manifest))
    oauth = out.setdefault("oauth_config", {})
    urls = [u for u in oauth.get("redirect_urls", []) if u != redirect_url]
    oauth["redirect_urls"] = urls + [redirect_url]
    return out


def bot_scopes(manifest: dict) -> list[str]:
    return list(manifest.get("oauth_config", {}).get("scopes", {}).get("bot", []))


def write_env(env_path: Path, values: dict[str, str]) -> None:
    """Upsert KEY=value lines into a 0600 .env, preserving everything else."""
    env_path.parent.mkdir(parents=True, exist_ok=True)
    existing = env_path.read_text(encoding="utf-8").splitlines() if env_path.is_file() else []
    kept = [ln for ln in existing if not any(ln.startswith(f"{k}=") or ln.startswith(f"export {k}=") for k in values)]
    lines = kept + [f"{k}={v}" for k, v in values.items()]
    fd, tmp = tempfile.mkstemp(dir=str(env_path.parent), prefix=".env.")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines).rstrip("\n") + "\n")
    os.chmod(tmp, 0o600)
    os.replace(tmp, env_path)


# ----------------------------------------------------------------------------- OAuth callback
class _Callback(http.server.BaseHTTPRequestHandler):
    result: dict = {}
    expected_state = ""

    def log_message(self, format, *args):  # noqa: A002 - silence request logging
        pass

    def do_GET(self):  # noqa: N802
        url = urllib.parse.urlparse(self.path)
        if url.path != CALLBACK_PATH:
            self.send_response(404); self.end_headers(); return
        qs = urllib.parse.parse_qs(url.query)
        state = (qs.get("state") or [""])[0]
        if state != self.expected_state:
            self._page(400, "State mismatch — close this tab and re-run kerux init.")
            _Callback.result = {"error": "state_mismatch"}
            return
        if "error" in qs:
            _Callback.result = {"error": qs["error"][0]}
            self._page(400, f"Slack reported: {qs['error'][0]}. You can close this tab.")
            return
        _Callback.result = {"code": (qs.get("code") or [""])[0]}
        self._page(200, "Kerux is installed in your workspace. You can close this tab and return to the terminal.")

    def _page(self, status: int, text: str):
        body = f"<!doctype html><title>Kerux</title><body style='font-family:system-ui;margin:3em'><h2>Kerux</h2><p>{text}</p></body>"
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(body.encode("utf-8"))


def wait_for_code(port: int, state: str, timeout_s: int) -> str:
    _Callback.result = {}
    _Callback.expected_state = state
    server = http.server.HTTPServer(("127.0.0.1", port), _Callback)
    server.timeout = 1
    deadline = time.monotonic() + timeout_s
    try:
        while time.monotonic() < deadline and not _Callback.result:
            server.handle_request()
    finally:
        server.server_close()
    if not _Callback.result:
        raise BootstrapError(f"no response from the browser within {timeout_s}s")
    if "error" in _Callback.result:
        raise BootstrapError(f"authorisation did not complete: {_Callback.result['error']}")
    return _Callback.result["code"]


# ----------------------------------------------------------------------------- flow
def run(args: argparse.Namespace, *, prompt=getpass.getpass, opener=webbrowser.open, out=print) -> dict:
    manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    env_path = Path(args.env).expanduser()

    raw = os.environ.get("SLACK_CONFIG_TOKEN") or prompt(
        "Paste your Slack App Configuration token (from https://api.slack.com/apps → "
        "Your App Configuration Tokens → Generate; input is hidden): ")
    kind = classify_config_token(raw)
    api = SlackAPI(args.api_base)
    if kind == "refresh":
        rotated = api.call("tooling.tokens.rotate", refresh_token=raw.strip())
        config_token = rotated["token"]
        out("  ✓ configuration token rotated (the pasted refresh token is now invalid; a new one was issued and discarded)")
    else:
        config_token = raw.strip()
    api.token = config_token

    port = free_port(args.port)
    redirect_url = f"http://localhost:{port}{CALLBACK_PATH}"
    created = api.call("apps.manifest.create", manifest=json.dumps(with_redirect_url(manifest, redirect_url)))
    app_id = created["app_id"]
    creds = created.get("credentials", {})
    out(f"  ✓ Slack app created: {app_id}  (settings: https://api.slack.com/apps/{app_id})")

    state = secrets.token_urlsafe(24)
    authorize = (f"{args.authorize_base}?" + urllib.parse.urlencode({
        "client_id": creds["client_id"], "scope": ",".join(bot_scopes(manifest)),
        "redirect_uri": redirect_url, "state": state}))
    out("  → Opening your browser to install the app. Click Allow.")
    out(f"    If nothing opens, visit: {authorize}")
    if not args.no_browser:
        try:
            opener(authorize)
        except Exception:  # noqa: BLE001 - headless hosts
            pass
    code = wait_for_code(port, state, args.timeout)
    install = api.call("oauth.v2.access", token=None, client_id=creds["client_id"],
                       client_secret=creds["client_secret"], code=code, redirect_uri=redirect_url)
    bot_token = install["access_token"]
    team = install.get("team", {}) or {}
    installer = (install.get("authed_user", {}) or {}).get("id", "")
    out(f"  ✓ installed in workspace {team.get('name', team.get('id', '?'))}; bot token {mask(bot_token)}")

    try:
        minted = api.call("apps.token.create", app_id=app_id, name=APP_TOKEN_NAME, scopes="connections:write")
        app_token = minted["token"]
        out(f"  ✓ Socket Mode app-level token minted {mask(app_token)}")
    except BootstrapError as exc:
        out(f"  ! could not mint the app-level token automatically ({exc}).")
        out(f"    Generate it once: https://api.slack.com/apps/{app_id}/general → App-Level Tokens → "
            f"Generate Token and Scopes → connections:write")
        app_token = prompt("    Paste the xapp- token (hidden): ").strip()
        if not app_token.startswith("xapp-"):
            raise BootstrapError("that is not an app-level token (xapp-…)") from exc

    checks = {}
    who = api.call("auth.test", token=bot_token)
    checks["auth.test"] = f"bot @{who.get('user')} in {who.get('team')}"
    api.call("apps.connections.open", token=app_token)
    checks["socket_mode"] = "app-level token accepted (apps.connections.open)"
    if installer:
        dm = api.call("conversations.open", token=bot_token, users=installer)
        channel = dm["channel"]["id"]
        api.call("chat.postMessage", token=bot_token, channel=channel,
                 text=(f"Hi <@{installer}> — Kerux is installed in *{team.get('name', 'your workspace')}* and "
                       "you are its first allowed user. Once the service is running, message me here or "
                       "@mention me in a channel and I will finish setting things up with you."))
        checks["welcome_dm"] = f"sent to {installer}"

    values = {"SLACK_BOT_TOKEN": bot_token, "SLACK_APP_TOKEN": app_token}
    if installer:
        values["SLACK_ALLOWED_USERS"] = installer
    values["KERUX_SLACK_APP_ID"] = app_id
    if team.get("id"):
        values["KERUX_SLACK_TEAM_ID"] = team["id"]
    if args.out:
        out_path = Path(args.out).expanduser()
        out_path.write_text(json.dumps(values, indent=2) + "\n", encoding="utf-8")
        os.chmod(out_path, 0o600)
        out(f"  ✓ tokens written to {out_path} (0600) — move them to the host's .env or Secrets Manager")
    else:
        write_env(env_path, values)
        out(f"  ✓ {env_path} updated (0600): SLACK_BOT_TOKEN, SLACK_APP_TOKEN, SLACK_ALLOWED_USERS={installer or '(unknown)'}")
    for k, v in checks.items():
        out(f"  ✓ {k}: {v}")
    return {"app_id": app_id, "team": team, "installer": installer, "checks": checks}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Create, install and self-check the Kerux Slack app.")
    ap.add_argument("--manifest", required=True, help="path to the Hermes-generated slack-manifest.json")
    ap.add_argument("--env", default="~/.hermes/.env", help="target .env (ignored with --out)")
    ap.add_argument("--out", help="write the tokens as JSON here instead of the .env (laptop → server hand-off)")
    ap.add_argument("--port", type=int, default=3333, help="preferred local callback port (falls back to a free one)")
    ap.add_argument("--timeout", type=int, default=OAUTH_TIMEOUT_S, help="seconds to wait for the browser")
    ap.add_argument("--no-browser", action="store_true", help="print the authorise URL instead of opening a browser")
    ap.add_argument("--api-base", default=os.environ.get("SLACK_API_BASE", DEFAULT_API_BASE), help=argparse.SUPPRESS)
    ap.add_argument("--authorize-base", default=os.environ.get("SLACK_AUTHORIZE_BASE", DEFAULT_AUTHORIZE_BASE),
                    help=argparse.SUPPRESS)
    args = ap.parse_args(argv)
    try:
        sys.stdout.reconfigure(line_buffering=True)  # progress (and the authorise URL) must appear immediately
    except AttributeError:  # pragma: no cover - non-TextIO stdout
        pass
    try:
        run(args)
    except BootstrapError as exc:
        print(f"\n[kerux] Slack bootstrap failed: {exc}", file=sys.stderr)
        print("[kerux] If an app was created, delete or reuse it at https://api.slack.com/apps before retrying.",
              file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\n[kerux] cancelled", file=sys.stderr)
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
