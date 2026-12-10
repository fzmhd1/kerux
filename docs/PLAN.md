# Kerux — Implementation Plan

> Execute task-by-task; each task ends with a verification step. Release blockers are marked 🔴. Decisions
> marked *Recommended* are proposals awaiting maintainer confirmation.

**Goal:** Ship an open-source, self-hosted Slack AI agent that an organisation can install into its own Slack
workspace and its own AWS account (or a machine it owns) in minutes, connect to its internal systems through a
curated connector catalog, and operate at enterprise standards — built as a thin, opinionated layer over a pinned
Hermes Agent release, not a fork.

**Architecture:** Hermes Agent (pinned, `kerux.lock`) runs as a boot-time systemd service under a dedicated
non-root user on a customer-owned EC2 instance (or any Linux/macOS host). Slack connectivity is Socket Mode
(outbound WebSocket, no inbound ports). Kerux adds: an installer + `kerux` CLI that drives Hermes' own setup
surface, a hardened agent profile, a connector catalog rendered into Hermes `mcp_servers`, automations
(recurring duties and polling signal tasks on Hermes cron), and a CloudFormation stack that provisions the
instance with least-privilege IAM, Secrets Manager, S3 backups, CloudWatch logs/alarms and SSM access.

**Tech stack:** Bash (installer, CLI, bootstrap), Python 3.14 stdlib + PyYAML (helpers, tests — the Python Hermes
installs), YAML/JSON Schema (connector catalog), CloudFormation (AWS), systemd, Amazon Linux 2023 arm64, GitHub
Actions (CI/release). Hermes Agent **v1.0.0** (commit `2e0157dd`, 2026-12-08), MIT.

---

## 1. Decisions

| # | Decision | Status | Rationale / gotchas |
|---|---|---|---|
| D1 | Working name **Kerux**; package `kerux-agent`; rename via `scripts/rename.sh` | Open — alternatives checked: Talaria, Herald (very generic), Wingfoot | All bare PyPI names are taken; `*-agent` forms are free. GitHub: ~30 "kerux" repos, none prominent |
| D2 | Repository `github.com/fzmhd1/kerux` — **private for now**, public + organisation transfer later | Decided (created 2026-12-10) | While private, `raw.githubusercontent.com` URLs in `install.sh`/user-data need auth → test deploys fetch from a clone or an S3 copy until the repo is public |
| D3 | License Apache-2.0 (+ NOTICE crediting Hermes, MIT) | Decided | Patent grant matters to enterprise legal; MIT→Apache layering is fine |
| D4 | Bare source install (Hermes installer + systemd), not Docker, for the agent itself | Decided | Simpler host debugging and one runtime layer; cost: Kerux owns OS deps (libatomic, git, Node via Hermes PM) and the upgrade path (`kerux upgrade`). Docker is still used later as the *tool sandbox* (Phase 4) |
| D5 | Service identity: `useradd kerux`; `sudo kerux service install --system --run-as-user kerux` (boot-time system unit) | Recommended | Hermes refuses a root system service without an explicit override; a `--user` unit + linger also works but a system unit survives logout/linger drift. Verify the generated unit sets `User=kerux` and `HERMES_HOME` |
| D6 | Secrets: AWS Secrets Manager → rendered to `~kerux/.hermes/.env` (0600) at boot and on `kerux secrets sync`; never in `config.yaml` | Recommended | Hermes resolves `${env:VAR}` in `mcp_servers` from `.env`. CFN `NoEcho` params are still stored by CFN; the template therefore *also* supports leaving them blank and filling the secret out-of-band |
| D7 | Model provider default on AWS: **Amazon Bedrock via instance role** (`model.provider: bedrock`); BYO Anthropic/OpenAI key and Nous Portal as alternatives | Recommended | Keeps prompts/data inside the customer's AWS account; supports Guardrails. Needs the `bedrock` extra (`pm.sync_venv(['bedrock'])`) and IAM `bedrock:InvokeModel*`, `ListFoundationModels`, `ListInferenceProfiles` |
| D8 | Single EC2 instance + EC2 auto-recovery alarm + nightly `hermes backup` to S3 (restore = `kerux restore`) | Recommended for v0.1 | An ASG-of-one with restore-from-backup-on-boot is the Phase 5 "cattle" upgrade; v0.1 keeps state on encrypted EBS |
| D9 | Access policy defaults: `SLACK_ALLOWED_USERS` required, `unauthorized_dm_behavior: pair`, `require_mention: true`, `allow_bots: none`, `group_sessions_per_user: true`, `display.live_status: verb`, connectors `trust: untrusted` + read-only `tools.include` | Recommended | All keys exist in Hermes v1.0.0 Slack docs; the Hermes gateway already denies everyone when no allow-list is set |
| D10 | Distribution: GitHub Releases (`vX.Y.Z`) with `install.sh` + CFN template as assets; Launch-Stack button points at a versioned S3 copy; no Slack Marketplace listing (self-hosted model) | Recommended | Marketplace would require a hosted OAuth endpoint; a Socket Mode per-workspace app from the generated manifest is the right fit |
| D11 | Instance class default `t4g.medium` (arm64, 2 vCPU/4 GiB), 30 GiB gp3 encrypted | Recommended | Hermes gateway + a few MCP children fit in 4 GiB; expose as a parameter. `MemoryMax`/`TasksMax` on the unit guard against runaway child processes |
| D12 | Automations run on Hermes cron: recurring duties = cron → Slack channel; signal tasks = cron **monitor mode** (`--monitor-script`/`--monitor-url`: the agent runs only when a cheap poll's output changes) | Recommended | Zero inbound ports; no second scheduler; Hermes already de-duplicates unchanged polls. Inbound webhooks are an optional later bridge |
| D13 | IDE access via Hermes' ACP server, operator-enabled, toolset-narrowed, over SSH-over-SSM | Recommended | Remote ACP tools run on the gateway host; default ACP toolset includes a shell → must be narrowed (see `docs/ide-access.md`) |
| D14 | Workspaces: host-side repo checkouts, GitHub App identity for commits/PRs, write-mode GitHub access behind approvals, Docker terminal backend for isolation | Proposal (`docs/workspaces.md`) | The headline feature after the one-click deploy |
| D15 | **Zero-friction Slack install**: `kerux init` creates, installs and verifies the Slack app itself via `apps.manifest.create` → OAuth install with a localhost callback → `apps.token.create`; the human does two things (paste one App Configuration token, click Allow); the installer becomes the first allow-listed user | **Decided**, implemented in `lib/slack_bootstrap.py` (fake-Slack tested; first live run pending) | `apps.token.create` is the endpoint Slack's own settings UI uses but it is not in the public reference → graceful fallback to a guided manual token. Manual path kept (`kerux init --manual`) for admin policies that forbid configuration tokens |
| D16 | **Tailscale as the connective tissue**: `kerux connect tailscale` joins the host to the customer's tailnet as `tag:kerux` (OAuth client or single-use pre-authorized key); connectors reach internal systems by MagicDNS; operators use Tailscale SSH; Serve hosts the tailnet-only setup page; optional Aperture for per-user model spend | Proposal (`docs/network-tailscale.md`) | Zero inbound ports preserved; deny-by-default ACL snippet shipped; agent→machine SSH is opt-in per machine and approval-gated |
| D17 | **The bot finishes onboarding in Slack**: after install it DMs the operator and the `kerux-onboarding` skill discovers what is wired, gives exact permission sets per connector, verifies with live calls and diagnoses failures; secrets never travel through Slack | **Decided** (skill shipped; secret-entry page over Tailscale is Phase 2) | The agent may run read-only host commands (`kerux doctor`, `kerux test`) on its own; state changes need an approval |
| D18 | **Local hosting B + C**: `kerux init --data-dir` keeps every byte of state on a chosen (encrypted) disk after filesystem checks (type, 0600, locks/SQLite, exec, space, ownership, encryption); `kerux watchdog` stops the gateway when the disk disappears and restarts it when it returns; `kerux backup` to local/NAS directories with verification and pruning; `deploy/local/bootstrap.sh` for an always-on Linux box | **Decided**, implemented (macOS verified; Linux bootstrap untested on a real box) | No AWS emulator: it would add a fake cloud and no security. exFAT/NTFS/network filesystems are refused. One running gateway per Slack app |
| D19 | **No telemetry, ever; built to be modified.** Kerux ships no analytics, usage statistics, crash reporting or version pings; the profile pins Hermes' opt-in metrics off (`telemetry.shared_metrics.*: false`, `computer_use.cua_telemetry: false`) and disables passive update checks (`updates.check: false`, `plugins.auto_update_check_hours: 0`); `kerux doctor` verifies, CI's no-telemetry guard blocks regressions. Users are told explicitly (README, `PRIVACY.md`, `docs/customizing.md`, persona, operator skill) that every behaviour is a plain file meant to be changed and the project may be forked/renamed | **Decided**, implemented | Only functional traffic remains: Slack, the chosen model provider, enabled connectors, explicit install/upgrade downloads |
| D20 | **Kerux is the only name users and operators see.** Slack app, every chat-facing string (via the engine's own locale overlay, generated from the installed release), the Slack manifest, CloudFormation descriptions, docs and every operator verb (`kerux start/stop/restart/status/logs/service/model/restore/test/engine`). Attribution to the engine stays where licences and honesty need it (NOTICE, README "Relationship", architecture) | **Decided**, implemented | Not renamed, by design: the engine CLI `hermes`, `HERMES_HOME`, the default `~/.hermes` data dir, the engine's `hermes-gateway` unit, and the `/hermes` umbrella slash command (the Slack adapter registers exactly that name — upstream request: make it configurable). Kerux wraps these rather than forking |

## 2. What Kerux builds on (verified against Hermes v1.0.0)

Facts the plan relies on, with where they come from. Anything not listed here is to be verified before use.

- **Slack adapter** is the built-in plugin `plugins/platforms/slack` (slack-bolt, Socket Mode). Required env:
  `SLACK_BOT_TOKEN` (xoxb), `SLACK_APP_TOKEN` (xapp). Optional: `SLACK_ALLOWED_USERS`, `SLACK_ALLOW_ALL_USERS`,
  `SLACK_HOME_CHANNEL(_NAME)`, `SLACK_ALLOWED_CHANNELS`, `SLACK_ALLOW_BOTS`, `SLACK_API_HUMAN_USERS`,
  `SLACK_REACTION_TRIGGERS`. *(plugin.yaml; docs/user-guide/messaging/slack)*
- **Manifest generation:** `hermes slack manifest --agent-view --write [--name N --description D]` →
  `$HERMES_HOME/slack-manifest.json`, declares scopes, events and every slash command. New apps must use Agent
  view. *(same doc, Step 1; `hermes slack manifest --help`)*
- **Setup & service:** `hermes gateway setup` (interactive, pick Slack), `kerux service install` (user unit;
  launchd on macOS), `sudo kerux service install --system [--run-as-user <user>]` (boot-time system unit; refuses
  root without override), `kerux service install --if-missing --start-on-login --no-start-now` (used by the
  upstream installer). *(docs Step 8; `hermes_cli/gateway.py`; installer source)*
- **Behaviour controls:** `group_sessions_per_user`, `unauthorized_dm_behavior: pair|ignore`,
  `slack.{require_mention,strict_mention,thread_require_mention,ignore_other_user_mentions,
  require_mention_channels,free_response_channels,allowed_channels,channel_prompts,channel_skill_bindings,
  reaction_triggers}`, `platforms.slack.extra.{reply_in_thread,reply_broadcast,unfurl_links,unfurl_media,
  rich_blocks,feedback_buttons,native_task_cards,suggested_prompts,allow_bots,api_human_users}`,
  `display.live_status: full|verb|off`, `streaming.enabled` (native Slack streaming). *(same doc)*
- **Multi-workspace:** comma-separated bot tokens or `~/.hermes/slack_tokens.json` keyed by team ID; one
  app-level token. *(same doc, "Multi-Workspace Support")*
- **Connectors = MCP:** `mcp_servers.<name>` with `command/args/env` (stdio) or `url/headers` (HTTP),
  `${env:VAR}` resolved from the agent's `.env`, `tools.include/exclude`, `trust: full|untrusted`
  (untrusted → approval tap per call), `lazy`, `spend_limit`, `timeout`. *(docs/reference/mcp-config-reference)*
- **Cron:** `hermes cron create <schedule> [prompt] --name N --deliver slack:<C…|U…> [--timezone TZ]
  [--skill S] [--script P] [--no-agent] [--monitor-script P | --monitor-url URL] [--workdir DIR] [--model M --pin]
  [--catch-up on|off]`; `list/edit/pause/resume/run/cancel/remove/runs/incidents/doctor`. Monitor mode runs the
  cheap source each tick and only invokes the agent when its output changes (exact-bytes hash), injecting a
  "MONITOR CHANGE DETECTED" diff. Scripts live under `~/.hermes/scripts/`. Delivery needs the gateway up.
  *(`hermes cron create --help`; docs/user-guide/features/cron)*
- **ACP:** `kerux engine acp` runs Hermes as an ACP server over stdio (extra: `pm.sync_venv(['acp'])`); it is a viewer
  of the running gateway; `platform_toolsets.acp` / `agent.disabled_toolsets` narrow its tools and MCP servers;
  the default `hermes-acp` toolset includes terminal and execute_code. *(docs/user-guide/features/acp)*
- **Installer:** `curl -fsSL https://hermesagent.com/install.sh | bash` with `--non-interactive`,
  `--skip-browser`, `--skip-computer-use`, `--channel main|stable`, **`--commit <sha>`** (exact pin; must be on
  the branch, default `main`), `--branch <ref>`, `--hermes-home <dir>`, `--dir <checkout>`; installs to
  `~/.hermes/hermes-agent` (venv at `hermes-agent/venv`, launcher `hermes-agent/.hermes/bin/hermes` symlinked
  from `~/.local/bin/hermes`), data `~/.hermes` (`HERMES_HOME`); PM supplies Python 3.14/Node; Linux needs
  `libatomic`; service-user installs documented (run installer as that user, `loginctl enable-linger`).
  *(docs/getting-started/installation; install.sh source read 2026-12-10)*
- **CLI behaviour verified on macOS (Desktop bundle v1.0.0):** `HERMES_HOME=<dir>` fully isolates a second agent
  (own config/.env/sessions; first `gateway run` prepares an isolated runtime, ~4–5 min); `kerux model` is
  interactive-only (set `model.provider`/`model.default` by config merge for unattended installs; provider id for
  OpenAI API keys is `openai-api`); `kerux doctor` exits 1 whenever optional tool keys are missing;
  `kerux status` exits 0 even when down (text "Gateway is not running"); `hermes gateway service-status
  --json` reports the launchd/systemd service; Desktop bundle layout is `agent-payload/{bin,venv,tools,hermes-agent}`;
  slack-bolt is bundled.
- **Bedrock:** native provider; instance role is zero-config; `model.provider: bedrock`, `bedrock.region`,
  optional `bedrock.guardrail`; extra installed with `python -c "import pm; pm.sync_venv(['bedrock'], explicit=True)"`
  in the activated checkout. *(docs/guides/aws-bedrock)*
- **Backup/restore:** `hermes backup -o file.zip` (whole Hermes home incl. `.env`), `kerux restore file.zip --keep-host`.
  *(docs/user-guide/backup-and-transfer)*
- **Unattended safety:** gateway/cron sessions enable `tool_loop_guardrails.non_interactive_hard_stop_enabled`
  by default. *(docs/user-guide/docker, "Tool-loop hard stops")*
- **Other primitives available for later phases:** `hermes profile create`, `gateway.multiplex_profiles`,
  `kerux test`, `hermes config get/set`, `hermes worktree`, `--worktree`, `--workdir` context files
  (AGENTS.md), Docker terminal backend (Configuration → Docker Backend), goals / delegation / deliverable mode,
  memory curator, `hermes secrets` (Bitwarden/1Password sources), `hermes security` (OSV audit).

## 3. Operational requirements (lessons from running Hermes Slack agents in production)

| Failure mode observed in the wild | Kerux requirement |
|---|---|
| Gateway reachable by every workspace member; dashboards bound to `0.0.0.0` | 🔴 Deny-by-default allow-list is mandatory in `kerux init`; no dashboard/API server exposed; SG has zero ingress; admin via SSM Session Manager |
| Host rebuilds lose service units, venv extras and IAM trust relationships | 🔴 Everything the host needs is in `bootstrap.sh` (idempotent) + CFN; `kerux doctor` verifies unit, venv extras, secrets, IAM |
| Unattended jobs silently inheriting an operator's interactive cloud login | Service user has no personal credentials — only the instance role; `kerux doctor` warns when login caches exist |
| Unbounded child processes exhausting memory | systemd drop-in: `MemoryMax`, `TasksMax`, `OOMPolicy=continue`; MCP servers get `timeout`, `idle_timeout_seconds` |
| Secrets embedded in wrapper scripts; redaction tooling corrupting them | Secrets only via `${env:VAR}` in `mcp_servers`; CLI never echoes secret values; secret-pattern scan in CI |
| "Read-only" enforced by prompt rules or hooks instead of credentials | Connectors ship read-only credential guidance + read-only tool `include` lists + `trust: untrusted`; writes are a separate, explicit grant |
| Role chains and profile indirection producing silent wrong-account reads | One instance role, scoped inline policy, no role chaining in v0.1; cross-account is a documented extension |
| Health "heartbeats" posted into chat become noise | Heartbeat is a CloudWatch *metric*, alarm only on absence; Slack stays quiet when healthy |
| Polling monitors that re-alert on every tick | Signal tasks use Hermes cron monitor mode (change detection) and post only on change |

## 4. Non-goals (v0.x)

- Not a hosted SaaS, not a Slack Marketplace listing, no multi-tenant control plane.
- No telemetry, analytics, crash reporting or phone-home of any kind — permanently (D19, `PRIVACY.md`).
- No fork or patch of Hermes Agent; if Hermes lacks something, open an upstream issue and work around via config.
  Open upstream requests: a configurable name for the `/hermes` umbrella slash command (`plugins/platforms/slack/adapter.py`
  pins `^/hermes$`); a `--name` for the gateway service unit; a way for a deployment to demote aliases at Slack's
  50-slash cap so a plugin command (`/kerux`) can surface natively (`commands_platforms.slack_native_slashes` ranks
  plugin commands last). Until then Kerux wraps the first two and reaches the third as `/hermes kerux …`.
- No custom web UI; Hermes' Desktop/dashboard remain optional and are not exposed by the AWS stack.
- No Terraform/Pulumi in v0.1 (Phase 5); no Kubernetes.

---

## 5. Phases

### Phase 0 — Scaffold ✅

Repository layout, licence, this plan, installer + CLI skeleton, hardened profile, connector schema + five
draft recipes, CloudFormation template + bootstrap, docs skeleton, CI workflow, rename script. `scripts/lint.sh`
green; CI green on `main`.

### Phase 1 — Local MVP: zero → reply in Slack in ≤ 10 minutes (in progress)

**Objective:** a new user on a laptop/VM runs `install.sh`, `kerux init`, and gets a reply in Slack.

Progress 2026-12-10 (macOS, isolated `HERMES_HOME`): tasks 1, 3, 4 verified — `install.sh` detects an existing
Hermes and links the CLI; `kerux manifest` writes a Kerux-named Agent-view manifest; `kerux apply-profile`
replaces the stock persona and merges the hardened config (Block Kit, task cards, native streaming, feedback
buttons, suggested prompts, live status); `kerux doctor` reports only the expected failures (tokens, gateway);
`kerux run` starts in the isolated home. Task 2 waits on an operator entering Slack tokens.

Tasks
1. `install.sh`: prerequisites, Hermes installer (`--non-interactive --skip-browser --skip-computer-use
   --hermes-home`, optional `--commit`), link `kerux`, record versions. **Done on macOS**; verify on Ubuntu 24.04
   and AL2023 arm64 VMs.
2. `kerux init` with **automatic Slack bootstrap** (D15): manifest → `lib/slack_bootstrap.py` (config token →
   `apps.manifest.create` with localhost redirect → browser Allow → `oauth.v2.access` → `apps.token.create` →
   `auth.test` + `apps.connections.open` + welcome DM → `.env` with the installer as `SLACK_ALLOWED_USERS`) →
   🔴 refuse without an allow-list → profile → model → service command. **Implemented and tested against a fake
   Slack API** (`tests/test_slack_bootstrap.py` + CLI wiring run); 🔴 first live run on a dev workspace must
   confirm: Slack accepts the `http://localhost:<port>/oauth/callback` redirect URL in a manifest, and
   `apps.token.create` mints the app-level token (else the guided fallback engages). `--manual` path kept.
3. `kerux apply-profile`. **Done** (now also installs the `kerux-onboarding` skill and signal monitors).
4. `kerux doctor`. **Done on macOS**; Linux unit check pending.
5. Docs: `docs/quickstart.md`, `docs/slack-app.md` (two-human-actions flow). Exit criterion: a person with no
   context completes the quickstart in ≤ 10 minutes, timed — target now ≤ 5.
6. **Local hosting** (D18, `docs/local-hosting.md`): `kerux init --data-dir` + `lib/datadir.py` checks,
   `kerux data-dir set|status|migrate`, `kerux watchdog install|check|status` (launchd / systemd user or system
   timer; stops the gateway without touching the missing path), `kerux backup <dir>` + `kerux backup install`,
   `deploy/local/bootstrap.sh` (Linux home box: service user, system unit bound to the data disk's mount unit,
   watchdog, nightly backup, token import from a laptop-produced `tokens.json`). **Implemented**; verified on
   macOS (data-dir set/status/migrate, watchdog state machine incl. disk-vanish/return, launchd timer plumbing,
   local backup with verification). Pending: a run of `deploy/local/bootstrap.sh` on a real Linux box
   (Debian + Raspberry Pi OS), and a real external APFS-encrypted SSD round-trip between two Macs.

### Phase 2 — Connectors and IDE access

**Objective:** `kerux connect <name>` safely wires a catalog connector; five connectors verified live; IDE access
documented and switchable.

Tasks
1. Freeze `connectors/schema/connector.schema.json`; schema tests (done) stay green.
2. `kerux connect <name>` (implemented; verify live): secrets → `.env` (0600), `mcp_servers.<name>` with `trust`,
   `tools.include` (read-only set), `timeout`; `kerux test <name>`; `--allow-writes`; `kerux disconnect`.
3. Verify each recipe against the real server and fill `policy.read_only_tools` from actual tool lists: GitHub
   (hosted MCP, 🔴 verify read-only header), Atlassian (`uvx mcp-atlassian`, `READ_ONLY_MODE=true`), AWS
   (`uvx mcp-proxy-for-aws --read-only`), PostgreSQL, MySQL (package chosen by test).
4. Connector skills (`SKILL.md` per connector, templated), bound per channel via `slack.channel_skill_bindings`;
   per-connector `spend_limit` defaults.
5. IDE access: `kerux acp enable` (installs the ACP extra, merges a narrowed `platform_toolsets.acp`, prints the
   SSH-over-SSM client config) per `docs/ide-access.md`; verify with VS Code ACP Client and Zed against a host.
6. **Network: `kerux connect tailscale`** (D16, `docs/network-tailscale.md`): install Tailscale, join as
   `tag:kerux` from an OAuth client or single-use key, `--ssh` for operator access, `tailscale serve` for the
   tailnet-only **setup page** (OAuth callback for remote hosts + connector secret entry form, so secrets never
   go through Slack or SSH), deny-by-default ACL snippet, `kerux doctor` reachability checks. Agent→machine
   Tailscale SSH (`tailnet-exec` skill) is opt-in per machine and approval-gated.
7. **In-Slack onboarding** (D17): the `kerux-onboarding` skill drives first contact — discover, grant, verify,
   fix. **Implemented 2026-12-10 as the Kerux engine plugin** (`plugin/kerux`, `docs/slack-control.md`): read-only
   `kerux_status` tool + `/hermes kerux status` card; *someone new is knocking* → operators get Allow/Ignore
   buttons wired to the engine's pairing store; `/hermes kerux allow @user`; `kerux allow U…` on the host;
   per-platform slash policy (operators = `allow_admin_from`, everyone else the profile's
   `user_allowed_commands`). Verified by loading the plugin through the engine's own plugin manager (command,
   tool, hook, both action handlers registered) and a fake-Slack test suite; live button round-trips need the
   dev workspace.
   Exit criterion: on a dev workspace, "list open PRs in <repo>" and "what's in ticket X" answer correctly with
   read-only tokens; a write attempt produces an approval tap and denial is honoured; an editor opens a chat with
   the host agent without shell tools exposed; a fresh operator connects GitHub end-to-end guided only by the bot.

### Phase 2.5 — Team-agent capabilities

**Objective:** Kerux is proactive about doing work, not just answering: recurring duties, signal tasks, follow-through,
and team rules — all on Hermes primitives, no inbound ports.

Tasks
1. **Recurring duties** — `kerux duty add <name> --every <cron|30m> --channel <C…|U…> [--tz TZ] [--skill S] "<prompt>"`
   wraps `hermes cron create … --deliver slack:<id>`; `kerux duty list|pause|resume|remove|run`. Verify: a
   "morning digest" duty posts to a channel at the scheduled time; `kerux engine cron runs` shows the attempt.
2. **Signal tasks** — `kerux signal add <name> --every 5m --channel <id> --monitor <script|url> "<prompt>"` wraps cron
   monitor mode. Ship stable-output monitor scripts in `automations/monitors/` (installed to
   `~/.hermes/scripts/kerux-monitors/`): GitHub open PRs/review requests, Jira JQL result set, CloudWatch alarms
   in ALARM, generic URL status (via `--monitor-url`). Verify: the agent runs only when a monitor's output
   changes and posts the diff-aware summary; unchanged ticks are silent.
   **Blueprints shipped** (`automations/blueprints/`, `kerux blueprint list|show|add`): standup-digest,
   pr-review-nudges, incident-watch, oncall-handoff, release-notes, personal-digest (DM); `--at` moves a duty's
   time, `--args` passes monitor arguments (refused with the exact hint when missing); operator recipes in
   `<data dir>/kerux-blueprints/` override by name.
3. **Follow-through** — evaluate Hermes goals / `delegate_task` / deliverable mode for channel-originated tasks;
   add a report-back template to the persona ("what was done, what is next, what needs a human").
4. **Team rules and shared context** — `profile/TEAM.md` template ("how this team works": repos, environments,
   owners, conventions, forbidden actions) merged into the persona; `kerux rules edit`; memory curator on.
5. **Inbound bridge (optional, design only)** — relay or API Gateway → SQS polled by a `no_agent` cron, for teams
   that need push events; still no inbound ports on the agent host.
   Exit criterion: a team runs one duty and one signal task for a week with zero noise complaints.

### Phase 3 — AWS one-click deployment + workspace host prerequisites

**Objective:** Launch Stack → bot online, with no manual host steps; the host is ready for Workspaces.

Tasks
1. `deploy/aws/cloudformation/kerux-ec2.yaml` (scaffolded): `cfn-lint` clean (done); `cfn_nag`/`checkov` clean or
   documented suppressions; add optional parameters for a workspace EBS volume, Docker install, a GitHub App
   secret slot (`kerux/<stack>/github-app`) and a Tailscale auth key / OAuth client slot (`kerux/<stack>/tailscale`).
2. `deploy/aws/userdata/bootstrap.sh` (scaffolded): verify every step live; add Docker engine + `kerux` user in
   the `docker` group when the workspace option is on; join the tailnet before the gateway starts when the
   Tailscale slot is set (SG stays zero-ingress).
3. Slack tokens for a remote host: `kerux slack-bootstrap --out` on the laptop → Secrets Manager
   (`kerux secrets sync`), or the tailnet-served callback when Tailscale is on.
4. 🔴 Test deploy in a sandbox account: stack create → bot replies → `kerux doctor` clean → forced gateway kill
   → heartbeat alarm fires → stack delete leaves only the backup bucket → document cost (~$30–35/month for
   t4g.medium + EBS + Secrets Manager before model tokens).
5. Pin Hermes exactly via the installer's `--commit` (`HERMES_COMMIT` in `kerux.lock`); verify the v1.0.0 commit is
   on `main` and how `kerux upgrade` behaves on a pinned checkout.
6. `docs/aws-deployment.md`: IAM walk-through, secrets out-of-band, SSM access, upgrade, teardown.
   Exit criterion: a second person deploys from the README alone in a fresh account.

### Phase 4 — Workspaces + PR flow (headline), enterprise hardening, v0.1.0

1. **Workspaces** (`docs/workspaces.md`): `kerux repo add <url>` host-side checkouts; GitHub App identity
   (installation tokens minted on demand, commits/PRs as `<app>[bot]`); write-mode GitHub access behind an
   explicit approval; Docker terminal backend so agent commands run in a container with repos mounted; a signal
   task that picks up review comments addressed to the bot. Exit: "@Kerux fix the flaky test in <repo>" produces
   a reviewed PR with the bot identity, after one approval tap.
2. **Spend visibility** — `kerux usage` report from Hermes' session store (tokens by user, channel, trigger:
   chat / duty / signal / IDE); Bedrock cost-allocation tags; per-channel budgets via model choice and
   `spend_limit`.
3. **Model routing** — a Kerux plugin or per-channel config: cheap model for triage/digests, strong model for
   code; pinned models on duties (`--model --pin`).
4. Threat model and audit trail (`docs/security.md`): trust boundaries, prompt-injection posture, secret lifecycle,
   rotation runbook, log shipping and "who asked what" queries.
5. Channel policy pack (`profile/policies/*.yaml`), supply chain (checksums, Sigstore later, Dependabot).
6. Release v0.1.0: CHANGELOG, GitHub Release with assets, Launch Stack button. **v0.1.0 tagged 2026-12-10**
   (pre-alpha, repo still private): `CHANGELOG.md`, release-notes automation (`.github/release.yml`), issue forms,
   PR template, `install.sh` defaults to the latest published release. Still open: the Launch Stack button (needs
   a public, versioned S3 key for the template), release assets, the 1280×640 social preview upload (UI only).

### Phase 5 — Distribution & scale

Organisation transfer; Terraform module; ASG-of-one with restore-from-backup; Enterprise Grid (multiple bot
tokens via `slack_tokens.json`); more connectors (Google Workspace, Notion, Linear, PagerDuty, Datadog, Sentry,
Snowflake, ServiceNow, Salesforce); macOS LaunchDaemon variant for login-less Mac minis; Docker Compose path for
NAS appliances; Homebrew tap; contributor docs. Telemetry of any kind stays out of scope permanently (D19).

---

## 6. Files

```
install.sh                                   P1
bin/kerux                                    P1–P4 (init, manifest, apply-profile, connect, doctor, status, backup, upgrade,
                                                    secrets, heartbeat, duty, signal; later: acp, repo, usage)
lib/merge_config.py, lib/render_connector.py P1/P2
profile/                                     P1 (SOUL.md, config.yaml, .env.example, skills/kerux-operator); P2.5 TEAM.md
connectors/                                  P2 (schema + recipes)
automations/monitors/                        P2.5 (stable-output monitor scripts for signal tasks)
deploy/aws/                                  P3 (CloudFormation + bootstrap)
docs/                                        P1–P4 (plan, architecture, quickstart, slack-app, aws-deployment, connectors,
                                                    ide-access, automations, workspaces, security, operations)
scripts/lint.sh, scripts/rename.sh           P0
tests/test_connectors_schema.py              P2
.github/workflows/ci.yml, release.yml        P0/P4
```

## 7. Validation matrix

| Layer | How verified |
|---|---|
| Shell | `shellcheck -S style`; `bash -n`; run on Ubuntu 24.04, AL2023 arm64, macOS 15 |
| CloudFormation | `cfn-lint`, `aws cloudformation validate-template`, real create/delete in a sandbox account |
| Connector catalog | JSON-schema test; `kerux test <name>` live per connector |
| Slack behaviour | manual transcript on a dev workspace: DM, @mention in channel, thread follow-up, unauthorised DM → pairing prompt, write → approval tap, `/new`, `/help`, streaming + cards render |
| Automations | duty posts on schedule; signal task silent on unchanged poll, posts on change; `kerux engine cron runs` / `incidents` clean |
| Ops | kill gateway → alarm within 10 min; `kerux backup` → object in S3; `kerux restore` on a fresh instance restores sessions and tokens |
| Security | no ingress in SG; IMDSv2 required; `.env` 0600; CI secret scan; IAM policy reviewed against the action list in `docs/security.md` |

## 8. Risks and open questions

| Risk / question | Mitigation |
|---|---|
| Slack bootstrap depends on `apps.token.create` (used by Slack's UI, not in the public reference) and on manifests accepting a `http://localhost` redirect | Guided manual fallback for the app-level token is built in; redirect acceptance verified on the first live run; `--manual` path always available |
| Hermes exact-version pin | Resolved: installer `--commit <sha>` (`HERMES_COMMIT` in `kerux.lock`); `kerux doctor` warns on drift |
| A second `HERMES_HOME` on a machine that already runs Hermes prepares its own runtime (~4–5 min, extra disk) | Documented; acceptable for dev/test and for local hosting |
| Hosted GitHub MCP read-only header; MySQL MCP package | Verify live in Phase 2; recipes stay `status: draft` until then |
| Monitor scripts must have byte-stable output or signal tasks fire every tick | Scripts sort and strip volatile fields; test harness runs each twice and diffs |
| Model costs are the customer's; runaway tool loops | Hermes hard stops (on by default unattended), Bedrock Guardrails, `spend_limit`, budget alarms, `kerux usage` |
| Remote ACP = shell on the host unless narrowed | `kerux acp enable` always writes the narrowed toolset; docs warn; named developers only |
| Workspaces give the agent write access to code | GitHub App scoped to selected repos; approval tap before push/PR; Docker sandbox; PRs reviewed by humans |
| arm64 AL2023 + Hermes PM toolchain (Node, Chromium skipped) | Hermes supports arm64 Linux; keep `--skip-browser` default on servers |
| Prompt injection via connector content (tickets, PRs) | `trust: untrusted` + read-only includes + approval taps; no auto-execution of instructions from tool output |
| Name collision / trademark | Kerux is a Greek common noun; low collision; re-check before announcing |

## 9. Open decisions for the maintainers

1. Confirm the project name (D1) — then `scripts/rename.sh`.
2. Confirm or override the *Recommended* rows in §1 (D5–D13); D14 is a proposal in `docs/workspaces.md`.
3. Provide a dev Slack workspace for Phase 1–2 verification and a sandbox AWS account for Phase 3.
