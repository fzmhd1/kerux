# Security

Status: controls below are implemented in the scaffold (profile, template, CLI) unless marked *planned*. A formal
threat-model review is Phase 4.

## Assets

Slack tokens (`xoxb`, `xapp`), model-provider credentials, connector credentials, conversation history and
memory, the host itself, and the organisation's data reachable through connectors.

## Trust boundaries and controls

| Boundary | Control |
|---|---|
| Internet → host | **No inbound ports.** Socket Mode is outbound; SG has zero ingress; admin via SSM Session Manager (IAM-authenticated, audited in CloudTrail) |
| Slack user → bot | Deny-by-default allow-list (`SLACK_ALLOWED_USERS`); unknown DMs get a pairing prompt; optional channel allow-list; mention gating; other bots ignored |
| Bot → connectors | Read-only credentials, read-only server mode, Hermes `tools.include`, `trust: untrusted` approval taps; writes opt-in per connector |
| Model output → actions | Hermes approval surface for dangerous commands; tool-loop hard stop on unattended sessions; per-connector `spend_limit` (*planned defaults*) |
| Secrets at rest | Secrets Manager (IAM-scoped to the instance role, resource ARNs only); `.env` 0600 owned by the `kerux` user; no secrets in `config.yaml`, CloudFormation outputs or logs |
| Host | Dedicated non-root service user, `NoNewPrivileges`, `MemoryMax`/`TasksMax`, IMDSv2, encrypted EBS, AL2023 with SSM patching (*planned: patch baseline*) |
| Data residency | Bedrock keeps prompts in-account; external providers documented as a choice |
| Supply chain | Pinned Hermes release in `kerux.lock`; Kerux installed from a tagged release; CI runs shellcheck, cfn-lint, schema tests, secret scan (*planned: checksums + Sigstore*) |

## Prompt injection posture

Connector results (tickets, PRs, pages, query results) are untrusted input. Mitigations: read-only defaults,
approval taps for any write, no auto-execution of instructions found in tool output (persona + Hermes
guardrails), `display.live_status: verb` so shared channels do not leak paths/commands, and per-user sessions so
one user's context cannot steer another's.

## Operator responsibilities

- Keep the allow-list current; remove leavers (Slack deactivation also stops access).
- Mint least-privilege connector credentials from service accounts, not personal ones.
- Rotate Slack tokens and connector secrets on your schedule (`docs/slack-app.md#rotation`).
- Review `trust` promotions ("Always" approvals) — they persist in Hermes' `command_allowlist`.
- Watch the heartbeat alarm and CloudWatch logs; back up before upgrades (`kerux upgrade` does).

## Reporting

See [`SECURITY.md`](../SECURITY.md).
