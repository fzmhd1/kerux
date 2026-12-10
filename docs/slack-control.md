# Slack as the control surface

Kerux ships an engine plugin (`plugin/kerux/`, installed to `<data dir>/plugins/kerux` by `kerux apply-profile`)
that puts the operator's day-to-day into Slack. Nothing in it phones home; every call it makes goes to your
Slack workspace with your bot token.

## The status card

Ask in plain words — *"how are you doing?"*, *"what's connected?"*, *"do backups run?"* — and the bot answers
from the read-only `kerux_status` tool. Or run the slash form: **`/hermes kerux status`**.

```
Kerux status · up 3d 4h · v0.1.0
engine: Hermes Agent v1.0.0 · stable
Connectors: github (untrusted, 9 tools), atlassian (untrusted, 6 tools)
Duties: standup-digest (scheduled, next 9h, last success)
Signals: pr-review-nudges (scheduled, last success)
Access: 6 allow-listed · 1 waiting at the door: @nia — operators got an Allow button
Backups: last 7h ago
Disk: 412.3 GiB free of 931.5 on the data dir /Volumes/Kerux/hermes · watchdog ok (2h ago)
Privacy: telemetry and update pings off ✓
```

Sources, all local files Kerux already keeps: the running process, `kerux-installed.lock`, `config.yaml`,
`cron/jobs.json`, `<state>/last-backup`, `<state>/watchdog.json`, the engine's pairing store.

> Why `/hermes kerux …` and not `/kerux`? Slack allows 50 slash commands per app and the engine's own command
> set fills them; plugin commands are reachable through the `/hermes <command>` umbrella (engine behaviour,
> documented in its `commands_platforms.py`). Upstream request filed: let a deployment demote aliases so a
> plugin command can surface natively. The natural-language path needs no slash at all.

## Someone new is knocking

A teammate who is not on the allow-list DMs the bot. The engine answers them with its pairing prompt
(`unauthorized_dm_behavior: pair`, set by the profile). A few seconds later every **operator** gets a DM:

> 👋 @nia (Nia Chen) messaged me but is not on the allow-list.
> *Allow* adds them to `SLACK_ALLOWED_USERS` and takes effect immediately. *Ignore* keeps them out.
> [ Allow ]  [ Ignore ]

*Allow* approves the engine's pending pairing request: the user is authorised live (authorisation is the union
of the allow-list and pairing approvals), `SLACK_ALLOWED_USERS` in `.env` is updated for the next restart, and
the newcomer gets a welcome DM. *Ignore* records a decline so they are not re-offered for a while. Buttons
pressed by a non-operator are refused. One notice per person per hour.

Operators are `KERUX_OPERATORS` (comma-separated member IDs in `.env`) or, when unset, the installer — the
first entry of `SLACK_ALLOWED_USERS`, which `kerux init` sets automatically.

Other ways in: `/hermes kerux allow @user` (operators, in Slack) or `kerux allow U…` on the host (takes
effect at the next `kerux restart`).

## Blueprints: ready-made duties and signals

`/hermes kerux blueprints` lists the catalog; adding one runs on the host:

```bash
kerux blueprint list
kerux blueprint add standup-digest   --channel C0123ABCDEF --at 09:15 --tz Europe/London
kerux blueprint add pr-review-nudges --channel C0123ABCDEF --args "--repo acme/api --repo acme/web"
kerux blueprint add incident-watch   --channel C0123ABCDEF --args "--region eu-west-1"
kerux blueprint add personal-digest  --channel U0123ABCDEF --at 08:30     # a private DM digest
```

| Blueprint | Kind | Default schedule | Needs |
|---|---|---|---|
| `standup-digest` | duty | weekdays 09:00 | github, atlassian |
| `pr-review-nudges` | signal | every 30 min, speaks only when the set of PRs awaiting review changes | github |
| `incident-watch` | signal | every 5 min, speaks only when an alarm enters or leaves ALARM | aws |
| `oncall-handoff` | duty | daily 08:00 | aws, atlassian |
| `release-notes` | duty | Fridays 16:00 | github |
| `personal-digest` | duty (DM) | weekdays 08:30 | github, atlassian |

Blueprints are YAML files in `automations/blueprints/`; operator-added ones in `<data dir>/kerux-blueprints/`
override shipped ones by name. `--at HH:MM` moves a duty's time; signals poll on their interval. A signal
blueprint whose monitor needs arguments refuses to be added without `--args` and prints the exact hint.

## Who may run which slash commands

Beside the allow-list, the profile sets the engine's per-platform slash policy. Operators
(`platforms.slack.extra.allow_admin_from`, filled by `kerux apply-profile` from `KERUX_OPERATORS` or the
installer) get every command. Everyone else allow-listed gets the session-scoped set in
`profile/config.yaml` → `user_allowed_commands` (new, retry, undo, branch, compress, stop, approve/deny, goal,
loop, plan, context, resume, usage, memory, kerux, …) plus `/help` and `/whoami`. Model switching, approval
mode, `/yolo`, restart, reload, home-channel, personality and the automation editors stay with operators.
Edit the list in your fork or in `config.yaml`; it never affects plain chat.

## Files

| Path | Role |
|---|---|
| `plugin/kerux/__init__.py` | `register(ctx)`: command, tool, hook, two button handlers |
| `plugin/kerux/status.py` | collect + render the card |
| `plugin/kerux/knock.py` | newcomer notice, Allow/Ignore handlers |
| `plugin/kerux/blueprints.py` | catalog reader for Slack |
| `plugin/kerux/common.py` | paths (`<data dir>/kerux.json`), secrets, stdlib Slack Web API |
| `automations/blueprints/*.yaml` | the catalog |
| `tests/test_plugin.py` | fake Slack API + fake pairing store |
