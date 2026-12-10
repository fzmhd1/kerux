#!/usr/bin/env python3
"""End-to-end test of lib/slack_bootstrap.py against a fake Slack API served on localhost.

The fake implements the exact methods the bootstrap calls (tooling.tokens.rotate, apps.manifest.create,
oauth/v2/authorize → browser redirect, oauth.v2.access, apps.token.create, auth.test, apps.connections.open,
conversations.open, chat.postMessage) and records what it received, so the test can assert: the manifest
reached Slack with the localhost redirect URL added, the install used the manifest's bot scopes, the
callback state round-tripped, both tokens landed in a 0600 .env with the installer as SLACK_ALLOWED_USERS,
and the fallback to a manually pasted app-level token works when apps.token.create is unavailable.

Run: python3 tests/test_slack_bootstrap.py   (stdlib only)
"""
from __future__ import annotations

import http.server
import json
import os
import sys
import tempfile
import threading
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import slack_bootstrap as sb  # noqa: E402

MANIFEST = {
    "display_information": {"name": "Kerux"},
    "features": {"bot_user": {"display_name": "Kerux"}},
    "oauth_config": {"scopes": {"bot": ["chat:write", "app_mentions:read", "im:write", "users:read"]}},
    "settings": {"socket_mode_enabled": True},
}


class FakeSlack(http.server.BaseHTTPRequestHandler):
    calls: list[tuple[str, dict]] = []
    token_create_ok = True

    def log_message(self, format, *args):  # noqa: A002
        pass

    def _json(self, obj, status=200):
        body = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):  # the browser hitting oauth/v2/authorize → redirect back with code+state
        url = urllib.parse.urlparse(self.path)
        qs = {k: v[0] for k, v in urllib.parse.parse_qs(url.query).items()}
        FakeSlack.calls.append(("authorize", qs))
        target = qs["redirect_uri"] + "?" + urllib.parse.urlencode({"code": "CODE123", "state": qs["state"]})
        self.send_response(302)
        self.send_header("Location", target)
        self.end_headers()

    def do_POST(self):
        method = self.path.rsplit("/", 1)[-1]
        length = int(self.headers.get("Content-Length") or 0)
        params = {k: v[0] for k, v in urllib.parse.parse_qs(self.rfile.read(length).decode()).items()}
        params["_auth"] = self.headers.get("Authorization", "")
        FakeSlack.calls.append((method, params))
        if method == "tooling.tokens.rotate":
            return self._json({"ok": True, "token": "xoxe.xoxp-ROTATED", "refresh_token": "xoxe-1-NEW"})
        if method == "apps.manifest.create":
            return self._json({"ok": True, "app_id": "A0TEST", "credentials": {
                "client_id": "123.456", "client_secret": "sek", "signing_secret": "sig"},
                "oauth_authorize_url": "unused"})
        if method == "oauth.v2.access":
            return self._json({"ok": True, "access_token": "xoxb-BOT", "bot_user_id": "B0T",
                               "team": {"id": "T0TEAM", "name": "Acme"}, "authed_user": {"id": "U0INSTALLER"}})
        if method == "apps.token.create":
            if not FakeSlack.token_create_ok:
                return self._json({"ok": False, "error": "unknown_method"})
            return self._json({"ok": True, "token": "xapp-MINTED"})
        if method == "auth.test":
            return self._json({"ok": True, "user": "kerux", "team": "Acme", "user_id": "B0T"})
        if method == "apps.connections.open":
            return self._json({"ok": True, "url": "wss://fake"})
        if method == "conversations.open":
            return self._json({"ok": True, "channel": {"id": "D0DM"}})
        if method == "chat.postMessage":
            return self._json({"ok": True, "ts": "1.0"})
        return self._json({"ok": False, "error": f"unexpected_method_{method}"}, 404)


def start_fake() -> tuple[http.server.HTTPServer, str]:
    srv = http.server.HTTPServer(("127.0.0.1", 0), FakeSlack)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_port}"
    return srv, base


def fake_browser(url: str) -> bool:
    """Stand-in for webbrowser.open: GET the authorize URL and follow the redirect to the local callback."""
    def go():
        try:
            urllib.request.urlopen(url, timeout=10).read()
        except Exception:  # noqa: BLE001 - 4xx from the callback is still a completed round-trip
            pass
    threading.Thread(target=go, daemon=True).start()
    return True


def run_flow(tmp: Path, *, token: str, token_create_ok: bool, pasted_app_token: str = "") -> tuple[dict, dict]:
    FakeSlack.calls = []
    FakeSlack.token_create_ok = token_create_ok
    srv, base = start_fake()
    try:
        manifest_path = tmp / "manifest.json"
        manifest_path.write_text(json.dumps(MANIFEST))
        env_path = tmp / ".env"
        env_path.write_text("OPENAI_API_KEY=keep-me\nSLACK_BOT_TOKEN=old\n")
        args = sb.argparse.Namespace(manifest=str(manifest_path), env=str(env_path), out=None, port=0,
                                     timeout=20, no_browser=False, api_base=base,
                                     authorize_base=f"{base}/oauth/v2/authorize")
        prompts = iter([token, pasted_app_token])
        logs: list[str] = []
        result = sb.run(args, prompt=lambda _msg: next(prompts), opener=fake_browser, out=logs.append)
        env = dict(ln.split("=", 1) for ln in env_path.read_text().splitlines() if "=" in ln)
        assert oct(env_path.stat().st_mode & 0o777) == "0o600", env_path.stat().st_mode
        return result, env
    finally:
        srv.shutdown()


def test_access_token_happy_path() -> None:
    with tempfile.TemporaryDirectory() as d:
        result, env = run_flow(Path(d), token="xoxe.xoxp-ACCESS", token_create_ok=True)
    methods = [m for m, _ in FakeSlack.calls]
    assert "tooling.tokens.rotate" not in methods
    assert methods[0] == "apps.manifest.create"
    sent = json.loads(dict(FakeSlack.calls)["apps.manifest.create"]["manifest"])
    assert sent["oauth_config"]["redirect_urls"][0].startswith("http://localhost:")
    assert sent["oauth_config"]["redirect_urls"][0].endswith("/oauth/callback")
    authorize = dict(FakeSlack.calls)["authorize"]
    assert authorize["scope"] == "chat:write,app_mentions:read,im:write,users:read"
    access = dict(FakeSlack.calls)["oauth.v2.access"]
    assert access["code"] == "CODE123" and access["redirect_uri"] == authorize["redirect_uri"]
    assert access["_auth"] == "", "oauth.v2.access must not carry the configuration token"
    assert dict(FakeSlack.calls)["apps.token.create"]["scopes"] == "connections:write"
    assert env["SLACK_BOT_TOKEN"] == "xoxb-BOT" and env["SLACK_APP_TOKEN"] == "xapp-MINTED"
    assert env["SLACK_ALLOWED_USERS"] == "U0INSTALLER" and env["OPENAI_API_KEY"] == "keep-me"
    assert env["KERUX_SLACK_APP_ID"] == "A0TEST" and env["KERUX_SLACK_TEAM_ID"] == "T0TEAM"
    assert result["checks"]["welcome_dm"] == "sent to U0INSTALLER"
    assert dict(FakeSlack.calls)["chat.postMessage"]["channel"] == "D0DM"


def test_refresh_token_rotates_and_manual_app_token_fallback() -> None:
    with tempfile.TemporaryDirectory() as d:
        _, env = run_flow(Path(d), token="xoxe-1-REFRESH", token_create_ok=False, pasted_app_token="xapp-PASTED")
    methods = [m for m, _ in FakeSlack.calls]
    assert methods[0] == "tooling.tokens.rotate"
    assert dict(FakeSlack.calls)["apps.manifest.create"]["_auth"] == "Bearer xoxe.xoxp-ROTATED"
    assert env["SLACK_APP_TOKEN"] == "xapp-PASTED"


def test_helpers() -> None:
    assert sb.classify_config_token(" xoxe.xoxp-abc ") == "access"
    assert sb.classify_config_token("xoxe-1-abc") == "refresh"
    try:
        sb.classify_config_token("xoxb-bot")
        raise AssertionError("accepted a bot token as a config token")
    except sb.BootstrapError:
        pass
    m = sb.with_redirect_url({"oauth_config": {"redirect_urls": ["http://localhost:1/oauth/callback"]}},
                             "http://localhost:1/oauth/callback")
    assert m["oauth_config"]["redirect_urls"] == ["http://localhost:1/oauth/callback"]
    assert MANIFEST.get("oauth_config", {}).get("redirect_urls") is None, "with_redirect_url must not mutate input"


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    failed = 0
    for t in tests:
        try:
            t(); print(f"PASS {t.__name__}")
        except Exception as exc:  # noqa: BLE001
            failed += 1; print(f"FAIL {t.__name__}: {exc!r}")
    sys.exit(1 if failed else 0)
