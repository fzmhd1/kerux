# Operations

## Daily

| Task | Command / place |
|---|---|
| Health | `sudo -u kerux kerux doctor` · CloudWatch alarm `Kerux/GatewayHeartbeat` |
| Logs | `kerux logs -f` · `~kerux/.hermes/logs/` · CloudWatch `/kerux/<stack>` |
| Restart | `sudo kerux restart` (wraps the engine's `hermes-gateway` system unit; on a laptop `kerux restart` drives the user service) |
| Who used the bot | the session store carries the Slack user ID per session (`kerux engine sessions …`); Slack audit via workspace admin |

## Access changes

Add/remove a user: edit `SLACK_ALLOWED_USERS` (Secrets Manager → `kerux secrets sync`, or `.env` locally) and
restart. Fence channels with `slack.allowed_channels` in `~/.hermes/config.yaml`.

## Connectors

`kerux connect <name>` / `kerux disconnect <name>`; allow writes with `--allow-writes`; verify with
`kerux test <name>`; restart the gateway after changes.

## Upgrades

- Kerux: `cd /opt/kerux && sudo -u kerux git fetch --tags && sudo -u kerux git checkout vX.Y.Z` (or update the
  stack's `KeruxVersion`), then `sudo -u kerux kerux apply-profile`.
- Engine: `sudo -u kerux kerux upgrade` (backup → engine update → profile re-apply), `sudo kerux restart`, `kerux manifest`
  and paste into the Slack app if slash commands changed.
- Pin drift: `kerux doctor` warns when the installed engine version differs from `kerux.lock`.

## Backup and restore

- Nightly timer writes `kerux-<host>-<UTC>.zip` to `s3://<BackupBucket>/backups/`; local copies in
  `~kerux/.hermes/backups/` (last 7). Backups contain tokens — treat as secrets. Every archive is verified
  (`zipfile -t`) before it counts. Local/NAS destinations and the `kerux backup install` timer are documented
  in [local-hosting.md](local-hosting.md).
- Restore: on a fresh instance, `aws s3 cp` the zip, `sudo -u kerux kerux restore <zip> --keep-host`, restart.
- DR drill (quarterly): create a second stack with blank tokens, restore the latest backup, confirm the bot
  answers, delete the drill stack.

## Rotation

Slack tokens: `docs/slack-app.md#rotation`. Connector secrets: update the `kerux/<stack>/connectors/<name>`
secret → `kerux secrets sync` → restart. Model keys: `kerux/<stack>/provider` likewise (Bedrock needs none).

## Incident quick checks

| Symptom | Check |
|---|---|
| Bot silent in a channel | Invited? On `allowed_channels`? @mentioned? `kerux logs` for `not_authed`/`missing_scope` |
| Bot silent everywhere | Heartbeat alarm; `kerux status`; tokens present in `.env`; Slack app still installed |
| Connector errors | `kerux test <name>`; credential expiry; `uvx`/`npx` on PATH for the service user |
| High cost | Provider dashboard / Bedrock CloudWatch metrics; tighten channels, model choice, `spend_limit` |
