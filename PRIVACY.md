# Privacy: what leaves your machine, and what never does

Kerux is software you run. There is no Kerux service, account, licence check or usage reporting. The project
has no servers and receives nothing from your deployment — not a ping, not a version number, not a count.

## What Kerux never does

- **No telemetry, analytics, crash reporting or "anonymous usage statistics."** None in Kerux's code; CI fails
  if an analytics SDK or endpoint is ever added (`scripts/lint.sh`, "no-telemetry guard").
- **No phone-home.** Hermes Agent's optional aggregate metrics are opt-in upstream and off by default; the Kerux
  profile pins them off (`telemetry.shared_metrics.enabled/send: false`) so no consent prompt can flip them, and
  `kerux doctor` fails if the values change. Passive version checks (`updates.check`) and plugin update polling
  are disabled too — upgrades happen only when an operator runs `kerux upgrade`.
- **No copies of your data.** Conversations, memory, sessions, tokens and backups live in your Hermes home
  (`~/.hermes` or the data dir you chose) and nowhere else. Slack feedback buttons are logged locally only.

## What does leave the host — because you asked it to

| Destination | When | What | Controlled by |
|---|---|---|---|
| **Slack** (`slack.com`) | always, while the gateway runs | messages the bot reads and sends, Socket Mode connection | your Slack app, scopes in the manifest, `SLACK_ALLOWED_USERS` |
| **Your model provider** (Bedrock in your AWS account, Anthropic, OpenAI, Nous Portal, …) | every bot reply | prompts, including the content of messages and tool results needed to answer | `kerux model`; Bedrock keeps traffic inside your AWS account |
| **Connectors you enabled** (GitHub, Jira, AWS, databases, …) | when the agent uses a tool | queries the agent makes with the credentials you gave it | `kerux connect`, read-only tokens, approval taps |
| **Automation monitors** (`kerux signal`) | on their schedule | the polls you configured | `kerux signal list` |
| **GitHub / hermesagent.com** | `install.sh`, `kerux upgrade`, `kerux upgrade` | download of Kerux and Hermes releases | you run the command |
| **Tailscale** (optional) | if you join a tailnet | control-plane coordination for your own devices | `kerux connect tailscale` (design) |
| **AWS CloudWatch** (AWS deployment) | continuously | a heartbeat metric and logs, in **your** account | the CloudFormation stack |

Nothing in that table is visible to the Kerux project. If you can read it, it is yours.

## How to verify

```bash
grep -rniE 'posthog|sentry|mixpanel|segment|amplitude|analytics|telemetry' .   # in a clone of this repo
kerux doctor                                                                   # "Privacy" section must be all ✓
```

On a server, enforce it at the network layer: the AWS stack's security group has no inbound rules and you
can restrict egress to Slack, your model provider and your connectors' hosts. Hermes also documents network
isolation (`docs/user-guide/egress/network-isolation`).

## Your data, your rules

Everything Kerux stores is plain files and SQLite under your Hermes home. `kerux backup` produces a zip you can
open; `kerux restore` restores it anywhere. Delete the directory and the Slack app, and Kerux is gone without a
trace — there is no account to close.
