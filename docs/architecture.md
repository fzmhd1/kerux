# Architecture

```
 Slack workspace                       Customer AWS account (or any Linux/macOS host)
 ┌──────────────┐   Socket Mode        ┌──────────────────────────────────────────────────────────┐
 │ users, DMs,  │  (outbound WSS)      │ EC2 (AL2023, arm64)                                      │
 │ channels,    │◄────────────────────►│  systemd: hermes-gateway.service  (User=kerux)           │
 │ slash cmds,  │                      │    └─ Hermes Agent v1.0.x  ── Slack plugin (slack-bolt)  │
 │ Block Kit    │                      │         ├─ model provider ──► Bedrock (instance role)    │
 └──────────────┘                      │         │                      or Anthropic/OpenAI API    │
                                       │         └─ mcp_servers ──► GitHub · Jira/Confluence ·     │
                                       │                            AWS (read-only) · Postgres ·  │
                                       │                            MySQL · …                      │
                                       │  kerux CLI · timers: heartbeat (1m) · backup (nightly)   │
                                       │  ~/.hermes/.env ◄── Secrets Manager (kerux/<stack>/*)    │
                                       │  logs ──► CloudWatch Logs   metric ──► Kerux/GatewayHeartbeat │
                                       │  no inbound SG rules · IMDSv2 · encrypted EBS · SSM only │
                                       └──────────────────────────────────────────────────────────┘
```

## Components

| Component | Owner | Notes |
|---|---|---|
| Hermes Agent | upstream (Nous Research) | Agent loop, tools, memory, skills, Slack adapter, MCP client, cron, backup. Pinned in `kerux.lock`. |
| `install.sh` | Kerux | Runs the Hermes source installer non-interactively, installs the `kerux` CLI. |
| `kerux` CLI | Kerux | Orchestrates Hermes' own commands (`slack manifest`, `gateway setup/install`, `model`, `backup`, `mcp test`, `config`) plus Kerux-specific pieces (profile merge, connector rendering, secrets sync, doctor, heartbeat). |
| Profile | Kerux | `SOUL.md` persona, hardened `config.yaml` defaults, operator skill. Merged, never overwriting operator customisations. |
| Connector catalog | Kerux | YAML recipes → `mcp_servers` entries. Read-only by default, `trust: untrusted`. |
| CloudFormation | Kerux | Everything the host needs; the instance is rebuildable from the template + S3 backup. |

## Request flow

1. A user DMs or @mentions the bot. Slack delivers the event over the Socket Mode WebSocket.
2. The Hermes Slack plugin gates it: allow-list (`SLACK_ALLOWED_USERS`), channel allow-list, mention rules,
   bot-message policy. Unknown DM senders get a pairing prompt.
3. Hermes runs the agent turn with the model provider; tools include built-ins (per Hermes toolsets) and the
   MCP connectors. For `trust: untrusted` connectors every tool call posts an approval card in Slack.
4. The reply streams into the thread (native streaming / Block Kit when enabled). Sessions are per user per
   channel (`group_sessions_per_user: true`).

## State and data

| Data | Where | Protection |
|---|---|---|
| Tokens, API keys, connector secrets | `~kerux/.hermes/.env` (0600); source of truth in Secrets Manager | IAM-scoped to the instance role; never in config/logs |
| Sessions, memory, skills, config | `~kerux/.hermes/` on encrypted gp3 EBS | nightly `hermes backup` → S3 (versioned, SSE, TLS-only, lifecycle) |
| Logs | `~kerux/.hermes/logs/` + journald → CloudWatch Logs | retention parameter (90 d default) |
| Prompts and completions | model provider | Bedrock keeps them in-account; external APIs per vendor terms |

## Naming: what says Kerux, what still says hermes

Everything a person sees says Kerux: the Slack app (name, description, command descriptions, Agent blurb),
every chat-facing string — "Kerux is working", the status/help headers, the approval prompt — via the engine's
own i18n overlay (`<data dir>/locales/<lang>.yaml`, generated from the *installed* release by
`lib/brand_locale.py` on every `kerux apply-profile`; `profile/locales/` holds operator wording), the operator
CLI (`kerux start|stop|restart|status|logs|service|model|restore|test`), CloudFormation descriptions, logs and
docs. The engine is credited where licences and honesty require it (NOTICE, README, this page).

Deliberately **not** renamed, because they are the engine's own contracts and Kerux does not fork it: the
`hermes` CLI (reach it with `kerux engine …`), `HERMES_HOME` and the default `~/.hermes` data dir, the
`hermes-gateway` service unit (its `/restart` and upgrade flows manage it by that name; `kerux` wraps it), and
the `/hermes` umbrella slash command — the Slack adapter registers exactly that command, so renaming it would
break it. Every other command is a first-class slash command (`/new`, `/help`, …), so `/hermes` is rarely typed;
its description is neutral. Upstream request: make the name configurable.

## Why not Docker / Kubernetes / a hosted service?

Hermes ships a Docker image, and a container path may be added later; the bare-metal install was chosen
because it mirrors how Hermes Slack agents are commonly run in production, keeps host debugging simple and avoids a second
runtime layer. A hosted/multi-tenant service is explicitly out of scope: the value proposition is "your Slack,
your AWS account, your data".
