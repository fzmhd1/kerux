# Why self-host your Slack AI teammate

A Slack bot that answers from your repositories, tickets, cloud accounts and databases reads a great deal: every
message in the channels it joins, every result it fetches, every prompt it sends to a model. The question is not
whether that is useful — it is — but **who else is in the path**. Kerux's answer is: nobody you did not choose.

## Where it runs

On a machine you own: a laptop, an encrypted external SSD you carry between machines, an always-on Linux box at
home or in the office, or an EC2 instance in your own AWS account created by a CloudFormation template you can
read. There is no Kerux service and no Kerux account. The project has no servers and receives nothing from your
deployment — not a ping, not a version number ([`PRIVACY.md`](../PRIVACY.md)).

Slack is reached over **Socket Mode**: the host opens one outbound WebSocket and nothing listens. On AWS the
security group has no inbound rules at all; you reach the box through SSM, not SSH keys.

## Who sees your prompts

| Party | Sees |
|---|---|
| Slack | What any Slack app sees: the messages the bot reads and sends, in the channels it was invited to |
| Your model provider | The prompts, which include the content needed to answer — message text plus tool results. With Amazon Bedrock that traffic stays inside your AWS account; with an OpenAI-compatible endpoint it goes where you point it, including a local model |
| Your connectors | Only the queries the agent makes with the credentials you issued — read-only by default |
| Kerux, the project | Nothing |

That is the whole list. Nothing is proxied, cached or aggregated anywhere else.

## What is retained, and where

Conversations, memory, sessions, tokens, automations and backups are plain files and SQLite databases under one
directory — `~/.hermes` by default, or the disk you chose with `kerux init --data-dir`. Backups are zip archives
you can open. Delete the directory and the Slack app and Kerux is gone without a trace; `kerux restore` on any
other machine brings it back. Retention is whatever your disk and your backup pruning say it is.

## How writes are gated

1. **Allow-list.** `kerux init` refuses to start a bot without one. A teammate who messages the bot before being
   added gets a pairing prompt, and operators get an Allow/Ignore button.
2. **Read-only credentials.** Each connector recipe asks for the narrowest token that answers questions:
   repository *read*, issue *browse*, `ReadOnlyAccess`, a database user with `SELECT`.
3. **Read-only tool filter.** Even if a token could do more, the engine only exposes the connector's read-only
   tools unless an operator ran `kerux connect <name> --allow-writes`.
4. **Approval tap.** Connectors run at `trust: untrusted`: any call that could change something posts an approval
   request in Slack and waits. Operators can promote individual tools to "always" — deliberately, and reversibly.
5. **Slash-command policy.** Operators get every command; everyone else a session-scoped set. Nobody but an
   operator can switch the model, change the approval mode, restart the bot or turn approvals off.

Every step is a default, not an add-on, and every one is a plain file you can tighten or loosen per deployment.

## Why this matters now

- **Platform terms keep moving.** In May 2025 Slack updated its API terms to reinforce restrictions on how
  third-party applications may store, use and share data obtained through Slack APIs, and to confirm the Slack
  Marketplace as the only channel for distributing apps commercially
  ([Slack changelog, 29 May 2025](https://docs.slack.dev/changelog/2025/05/29/tos-updates/)). Kerux sidesteps the
  question rather than arguing with it: it is **your own internal app**, created in your workspace by you, with no
  third party in the data path and nothing to distribute.
- **Access controls are where AI deployments fail.** IBM's 2025 *Cost of a Data Breach* report found that 13% of
  organisations reported breaches of AI models or applications, and 97% of those lacked proper AI access controls
  ([IBM, 30 July 2025](https://newsroom.ibm.com/2025-07-30-ibm-report-13-of-organizations-reported-breaches-of-ai-models-or-applications,-97-of-which-reported-lacking-proper-ai-access-controls)).
  Kerux's allow-list, read-only connectors, approval taps and operator-only commands are the defaults you get
  before you have written a single line of policy.

## What self-hosting costs you

Honestly: you run it. A laptop that sleeps is a bot that sleeps (the home-box and AWS paths exist for that). You
pay your model provider directly, at their list price, with their data terms — choose accordingly. You apply
upgrades (`kerux upgrade` takes a backup first) and you read `kerux doctor` now and then. On AWS, expect on the
order of US$30–35 a month for the smallest recommended instance, storage and Secrets Manager before model tokens
(estimate; verify in your account).

## When not to self-host

If nobody on the team can own a box, if you need a bot that other companies install from a marketplace, or if
you need inbound webhooks today (Kerux polls; a relay design exists but is not built), a hosted product may fit
better. Kerux is for teams that want the teammate *and* the audit trail, on their own terms.
