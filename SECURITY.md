# Security Policy

## Reporting a vulnerability

Please **do not** open a public issue for security problems. Use GitHub's private vulnerability reporting
on this repository ("Security" tab → "Report a vulnerability"). You will get an acknowledgement within
72 hours and a fix or mitigation plan within 14 days for confirmed issues.

Vulnerabilities in Hermes Agent itself should be reported to Nous Research per
https://github.com/NousResearch/hermes-agent/blob/main/SECURITY.md; tell us too so we can pin a fixed release.

## Supported versions

Only the latest minor release line receives security fixes. The pinned Hermes Agent version is recorded in
`kerux.lock`; a Kerux security release may consist solely of bumping that pin.

## Security model in one paragraph

Kerux runs Hermes Agent on a host you own, connected to Slack over an outbound WebSocket (Socket Mode) — no
inbound ports. Access is deny-by-default: only Slack member IDs in the allow-list can talk to the bot, and
unknown DMs get a pairing prompt. Connectors default to read-only tool sets and `trust: untrusted`, so each
tool call that can change something requires an approval tap in Slack until an operator promotes it. Secrets
live in `~/.hermes/.env` (mode 0600) on the host, rendered from AWS Secrets Manager on EC2; nothing secret is
written to `config.yaml`, CloudFormation outputs, or logs. See `docs/security.md` for the threat model.
