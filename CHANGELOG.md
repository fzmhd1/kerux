# Changelog

All notable changes to Kerux. Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow
[Semantic Versioning](https://semver.org/). GitHub release notes are generated from pull-request labels
(`.github/release.yml`) and link back here.

## [Unreleased]

## [0.1.0] — 2026-12-10

First tagged release. **Pre-alpha**: implemented and tested against fake Slack and AWS APIs; the first run
against a live Slack workspace is pending.

### Added
- `install.sh`: engine (pinned release) + `kerux` CLI in one command; installs the latest Kerux release by default.
- `kerux init`: generates the Slack app manifest, creates and installs the app from it (App Configuration token
  + one **Allow** click), mints the Socket Mode token, makes the installer the first allowed user, applies the
  hardened profile, asks for a model provider; refuses to start a bot without an allow-list. `--manual` path.
- Hardened profile: deny-by-default allow-list, pairing prompt for unknown DMs, one session per user in shared
  channels, Block Kit rendering, task cards, feedback buttons, telemetry and version pings pinned off,
  slash-command policy (operators vs everyone else).
- Branding through the engine's own locale overlay and a post-processed Slack manifest: everything people see says Kerux.
- Operator CLI: `start|stop|restart|status|logs`, `service install|uninstall|status`, `model`, `restore`,
  `test <connector>`, `engine <args>`, `doctor` (secrets, access policy, privacy pins, service, data dir, connectors),
  `backup` to a local directory, NAS or S3 with archive verification and pruning, `backup install` (daily timer),
  `upgrade`, `allow <U…>`.
- Connector catalog (MCP): GitHub, Atlassian, AWS, PostgreSQL, MySQL — read-only tool filters, `trust: untrusted`,
  secrets to `.env` (0600), optional per-connector skill; `kerux connect|disconnect|test`.
- Automations: **duties** (`kerux duty add … --every … --channel …`) and **signals** (`kerux signal add … --monitor …`)
  on the engine's cron; stdlib monitors (GitHub pull requests, Jira JQL, CloudWatch alarms, URL status); six
  **blueprints** (`kerux blueprint list|show|add`): standup-digest, pr-review-nudges, incident-watch,
  oncall-handoff, release-notes, personal-digest.
- Slack control surface (engine plugin): `/hermes kerux status` card and `kerux_status` tool; Allow/Ignore
  buttons for operators when someone new messages the bot; `/hermes kerux allow @user`; `/hermes kerux blueprints`.
- Local hosting: `kerux init --data-dir` with filesystem checks (type, permissions, locks/SQLite, exec, space,
  ownership, encryption), volume identity, `kerux data-dir set|status|show|migrate|unset`, `kerux shellenv`,
  `kerux watchdog install|check|status|uninstall` (stops the gateway when the data disk disappears, restarts it
  when it returns, notifies on transitions), `deploy/local/bootstrap.sh` for an always-on Linux box.
- AWS: CloudFormation template (hardened EC2, IAM least privilege, Secrets Manager, S3 backups, CloudWatch,
  heartbeat alarm, SSM access, no inbound rules) + idempotent user-data bootstrap; `kerux secrets sync`, `kerux heartbeat`.
- Docs: quickstart, Slack app, AWS deployment, local hosting, Slack control surface, connectors, automations,
  security, operations, architecture, customizing, privacy, why self-host, IDE access and network designs, plan.
- CI: shellcheck, cfn-lint, yamllint, connector schema and renderer tests, monitor/bootstrap/data-dir/branding/plugin
  tests, secret scan, no-telemetry guard.

[Unreleased]: https://github.com/fzmhd1/kerux/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/fzmhd1/kerux/releases/tag/v0.1.0
