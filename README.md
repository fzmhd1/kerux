# Kerux

> **Working name.** *Kerux* (κῆρυξ) is Ancient Greek for "herald". Rename the whole
> project in one command: `scripts/rename.sh <newname>`.

**Kerux is an open-source, self-hosted AI teammate for Slack.** It runs on your laptop, a disk you own, a home box or
your AWS account; its engine is [Hermes Agent](https://github.com/NousResearch/hermes-agent) (MIT), pinned and configured, never forked.
Install it into your own Slack workspace and your own AWS account in minutes, connect it to the systems your
team already uses (GitHub, Jira/Confluence, AWS, databases, …), and run it with enterprise controls:
allow-lists, read-only connectors by default, approval gates for writes, secrets in AWS Secrets Manager,
audit logs, backups, and no inbound ports.

Status: **pre-alpha — planning and scaffolding.** See [`docs/PLAN.md`](docs/PLAN.md) for the implementation plan.

## Why

Hermes Agent already ships a production-grade Slack adapter (Socket Mode, slash commands, threads, Block Kit,
approval buttons, per-channel skills, allow-lists, multi-workspace). What it does not ship is the
*productised path* an organisation needs to adopt it:

| Need | Kerux provides |
|---|---|
| "Install this into our Slack in a few steps" | `install.sh` + `kerux init`: the Slack app is created and installed for you (two clicks), tokens never pass through chat |
| "Run it in our AWS, not someone else's" | One-click CloudFormation stack: hardened EC2, IAM least privilege, Secrets Manager, backups, CloudWatch, SSM access — no inbound ports |
| "Connect it to our tools safely" | A connector catalog (MCP-based) with read-only defaults, approval-gated writes and `kerux connect <name>` |
| "Pass a security review" | Threat model, hardened defaults, secret handling, token rotation, audit logging, upgrade and DR runbooks |
| "Keep it running" | Boot-time systemd service, heartbeat alarms, nightly backups to S3, `kerux doctor` |

Kerux is a thin, opinionated layer. It does **not** fork Hermes; it pins a Hermes release and configures it.

## Yours: no telemetry, built to be modified

- **Nothing phones home.** No analytics, no usage statistics, no crash reports, no version pings; CI fails if
  any such SDK or endpoint is added, and `kerux doctor` checks that Hermes' own opt-in metrics stay off.
  The only network traffic is what *you* configured: Slack, your model provider, your connectors.
  Details: [`PRIVACY.md`](PRIVACY.md).
- **Designed to be changed.** Persona, team rules, access policy, connectors, automations, skills, deployment
  — every behaviour is a plain file meant to be edited, and the whole thing can be forked and renamed in one
  command. Start at [`docs/customizing.md`](docs/customizing.md).

## Quickstart (target experience — Phase 1)

```bash
# 1. On a laptop, VM or EC2 instance (Linux/macOS):
curl -fsSL https://raw.githubusercontent.com/fzmhd1/kerux/main/install.sh | bash

# 2. Create the Slack app from the generated manifest, paste the two tokens, pick a model provider:
kerux init

# 3. Invite the bot to a channel and talk to it:
#    /invite @Kerux   →   @Kerux what changed in our repo this week?
```

On AWS: **Launch Stack** → fill in the two Slack tokens and your Slack member ID → the instance bootstraps
itself and the bot comes online. Details: [`docs/aws-deployment.md`](docs/aws-deployment.md).

## Repository layout

```
install.sh                      one-line installer (wraps the Hermes source installer, installs the kerux CLI)
bin/kerux                       CLI: init | apply-profile | connect | doctor | status | backup | upgrade | secrets | heartbeat
profile/                        the Kerux agent profile applied on top of Hermes (SOUL.md, hardened config, skills)
connectors/                     connector catalog (one directory per connector, connector.yaml + optional skill)
deploy/aws/                     CloudFormation template + EC2 user-data bootstrap
docs/                           plan, architecture, quickstart, Slack app, AWS, connectors, security, operations
scripts/                        rename.sh, lint.sh
tests/                          schema tests for the connector catalog
```

## Documentation

- [Implementation plan](docs/PLAN.md) — phases, tasks, decisions, release blockers
- [Architecture](docs/architecture.md)
- [Quickstart](docs/quickstart.md) · [Slack app setup](docs/slack-app.md) · [AWS deployment](docs/aws-deployment.md) · [Local hosting (laptop · SSD · home box)](docs/local-hosting.md)
- [Connectors](docs/connectors.md) · [Automations](docs/automations.md) · [Network: Tailscale (design)](docs/network-tailscale.md) · [IDE access (ACP)](docs/ide-access.md) · [Workspaces (design)](docs/workspaces.md) · [Security](docs/security.md) · [Operations](docs/operations.md)
- [Slack as the control surface](docs/slack-control.md) — status card, Allow button for newcomers, blueprints, slash policy
- [Make it yours](docs/customizing.md) · [Privacy](PRIVACY.md)

## Relationship to Hermes Agent

Kerux pins a released version of Hermes Agent (see [`kerux.lock`](kerux.lock)) and configures it through its
public CLI and config surface. Operators only type `kerux`: every verb (`kerux service install`, `kerux restart`, `kerux model`,
`kerux backup`/`kerux restore`, `kerux test <connector>`, `kerux manifest`) wraps the corresponding engine command, and
`kerux engine <args>` reaches the engine CLI directly. Chat-facing text is branded through the engine's own locale
overlay (`lib/brand_locale.py`), so nothing in Hermes is patched. Hermes Agent is MIT-licensed by Nous
Research; see [`NOTICE`](NOTICE).

## License

Apache-2.0 — see [`LICENSE`](LICENSE).
