# Kerux

**κῆρυξ, the herald: a Slack teammate you host yourself.**

[![CI](https://github.com/fzmhd1/kerux/actions/workflows/ci.yml/badge.svg)](https://github.com/fzmhd1/kerux/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/fzmhd1/kerux?include_prereleases&sort=semver)](https://github.com/fzmhd1/kerux/releases)
[![License](https://img.shields.io/badge/license-Apache--2.0-blue)](LICENSE)
[![Telemetry](https://img.shields.io/badge/telemetry-none-brightgreen)](PRIVACY.md)

Kerux answers questions and does small jobs in your Slack, grounded in the systems your team already uses
(GitHub, Jira/Confluence, AWS, databases), and it runs on hardware you own: a laptop, an encrypted external SSD,
an always-on home box, or your own AWS account.

- **No inbound ports.** Slack Socket Mode: the host opens one outbound WebSocket. Nothing listens.
- **No telemetry.** None in the code, the engine's opt-in metrics pinned off, CI fails if any is ever added. → [`PRIVACY.md`](PRIVACY.md)
- **Deny by default.** An allow-list decides who may talk to it, connectors are read-only, and every write needs an approval tap in Slack.

> **Status: pre-alpha.** Everything below is implemented and tested against fake Slack and AWS APIs; the first run
> against a live Slack workspace is still pending. Expect rough edges. Plan of record: [`docs/PLAN.md`](docs/PLAN.md).

<!-- demo slot: ≤10 MB MP4 after the first live run — first 10 s: @mention → grounded answer → approval tap before a write -->

## Install: one command, two clicks

```bash
curl -fsSL https://raw.githubusercontent.com/fzmhd1/kerux/main/install.sh | bash   # engine + kerux CLI
kerux init                                                                         # creates the Slack app for you
```

`kerux init` generates the Slack app manifest, creates and installs the app in your workspace — you paste a
12-hour App Configuration token and click **Allow**; tokens never pass through chat — mints the Socket Mode
token, makes you the first allowed user, applies the hardened profile and asks you to pick a model provider.
Then `/invite @Kerux` in a channel and @mention it.

| Where it runs | How |
|---|---|
| Laptop or personal VM | `kerux service install` — background service, starts at login |
| Encrypted external SSD you carry between machines | `kerux init --data-dir /Volumes/Kerux/hermes` + `kerux watchdog install` → [local hosting](docs/local-hosting.md) |
| Always-on Linux home box | `deploy/local/bootstrap.sh` → service user, system unit bound to the data disk, watchdog, nightly backups |
| Your AWS account | One CloudFormation stack: hardened EC2, Secrets Manager, S3 backups, CloudWatch, SSM — no inbound rules → [AWS deployment](docs/aws-deployment.md) |

## What you get

| You want to… | Kerux |
|---|---|
| Ask it things it can actually check | Connectors (MCP) to GitHub, Jira/Confluence, AWS, PostgreSQL, MySQL — `kerux connect <name>`; answers cite ticket keys, PR numbers, paths, tables |
| Make it proactive without opening a port | **Duties** (scheduled prompts posted to a channel or DM) and **signals** (it speaks only when a cheap monitor's output changes) — six ready-made [blueprints](docs/slack-control.md#blueprints-ready-made-duties-and-signals) |
| Run it like a service | `kerux doctor`, `kerux backup` (verified archives, pruning, S3 or a NAS), `kerux watchdog`, boot-time units, heartbeat alarm on AWS |
| Operate it from Slack | `/hermes kerux status` card; operators get an **Allow / Ignore** button when someone new messages the bot → [Slack as the control surface](docs/slack-control.md) |
| Pass a security review | the table below, [`docs/security.md`](docs/security.md), [`PRIVACY.md`](PRIVACY.md), [`SECURITY.md`](SECURITY.md) |
| Change anything | Persona, team rules, access policy, connectors, automations, skills, deployment — all plain files → [Make it yours](docs/customizing.md) |

## Security posture (defaults, not add-ons)

| Concern | Default |
|---|---|
| Who can talk to it | Deny by default. `kerux init` refuses to start a bot without an allow-list; newcomers who DM the bot get a pairing prompt and operators get an Allow/Ignore button |
| Network | Socket Mode, outbound only. The AWS stack's security group has no inbound rules; shell access is SSM, no key pair |
| Writes | Connectors ship with read-only token scopes **and** a read-only tool filter, at `trust: untrusted`: any call that could change something asks for an approval tap first. Writes are opt-in per connector |
| Slash commands | Operators get every command; everyone else a session-scoped set (no model switching, approval mode, restart or `/yolo`) |
| Secrets | `.env` mode 0600 on the host; AWS Secrets Manager on EC2; never in config, CloudFormation outputs or logs; rotation runbook |
| Model traffic | The provider you choose. Bedrock keeps prompts inside your AWS account; any OpenAI-compatible endpoint works, including a local one |
| Data at rest | Your disk — encrypted external SSD or encrypted EBS; filesystem checks before the data dir is used; verified backups you can restore anywhere with `kerux restore` |
| Telemetry | None. Profile pins the engine's opt-in metrics and version pings off; `kerux doctor` checks; CI blocks any analytics SDK |
| Supply chain | Pinned engine release in `kerux.lock`; CI runs shellcheck, cfn-lint, yamllint, schema tests, a secret scan and the no-telemetry guard |

## Architecture

```mermaid
flowchart LR
    P["People in Slack<br/>DM · @mention · slash commands"] -->|"Socket Mode — one outbound WebSocket, no inbound ports"| K
    subgraph H["Your host — laptop · encrypted SSD · home box · your AWS account"]
        K["Kerux gateway"] --> A["Agent engine (pinned release)"]
        A -->|"read-only by default · approval tap before any write"| C["Connectors over MCP<br/>GitHub · Jira/Confluence · AWS · PostgreSQL · MySQL"]
        A --- D[("Data dir<br/>config · tokens · sessions · memory · backups")]
        S["Duties & signals<br/>scheduled prompts · change monitors"] --> A
    end
    A -->|"prompts"| M["Model provider you choose<br/>Bedrock in your account · OpenAI-compatible · local"]
```

Everything a person sees says Kerux. Details and what deliberately keeps the engine's name: [`docs/architecture.md`](docs/architecture.md).

## Proactive: duties and signals

```bash
kerux blueprint add standup-digest   --channel C0123ABCDEF --at 09:15 --tz Europe/London
kerux blueprint add pr-review-nudges --channel C0123ABCDEF --args "--repo acme/api --repo acme/web"
kerux blueprint add incident-watch   --channel C0123ABCDEF --args "--region eu-west-1"
kerux blueprint add personal-digest  --channel U0123ABCDEF            # a private morning DM
```

A duty runs on a schedule. A signal runs a cheap monitor every tick and wakes the agent only when the monitor's
output changes, so an unchanged tick costs nothing and says nothing. Monitors are stdlib Python with one rule:
byte-stable output. → [`docs/automations.md`](docs/automations.md)

## Yours

Nothing phones home: no analytics, usage statistics, crash reports or version pings — the only traffic is what
you configured (Slack, your model provider, your connectors). And every behaviour is a file meant to be edited:
the persona (`SOUL.md`), access policy, connector recipes, blueprints, skills, the deployment scripts, even the
name (`scripts/rename.sh`). Fork it, keep your changes, or send them back — your call.
→ [`PRIVACY.md`](PRIVACY.md) · [`docs/customizing.md`](docs/customizing.md) · [Why self-host?](docs/why-self-host.md)

## Documentation

- [Quickstart](docs/quickstart.md) · [Slack app setup](docs/slack-app.md) · [AWS deployment](docs/aws-deployment.md) · [Local hosting](docs/local-hosting.md)
- [Slack as the control surface](docs/slack-control.md) · [Connectors](docs/connectors.md) · [Automations](docs/automations.md)
- [Security](docs/security.md) · [Operations](docs/operations.md) · [Architecture](docs/architecture.md)
- [IDE access (ACP)](docs/ide-access.md) · [Network: Tailscale (design)](docs/network-tailscale.md) · [Workspaces (design)](docs/workspaces.md)
- [Implementation plan](docs/PLAN.md) · [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md)

## Built on Hermes Agent

Kerux pins a released version of [Hermes Agent](https://github.com/NousResearch/hermes-agent) (MIT, Nous Research;
see [`kerux.lock`](kerux.lock) and [`NOTICE`](NOTICE)) and configures it through its public CLI and config surface — nothing is
forked or patched. Operators only type `kerux`; `kerux engine <args>` reaches the engine CLI when you need it.

## Name and license

*Kerux* (κῆρυξ) is Ancient Greek for "herald". Rename the whole project in one command: `scripts/rename.sh <newname>`.
Apache-2.0 — see [`LICENSE`](LICENSE).
