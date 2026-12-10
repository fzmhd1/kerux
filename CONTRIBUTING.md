# Contributing to Kerux

Thanks for helping. Kerux is small on purpose: it configures Hermes Agent, it does not fork it. Before adding
code, ask whether Hermes already exposes the behaviour via its CLI/config — if so, drive that instead.

## Ground rules

- **Grounded changes.** Every Hermes command, config key or env var you reference must exist in the pinned
  Hermes release (`kerux.lock`). Link the doc page or source line in the PR.
- **No secrets in the repo, ever.** Not in tests, fixtures, templates or screenshots. `scripts/lint.sh` runs a
  secret pattern scan.
- **Read-only by default.** A new connector must declare a read-only tool set and ship with
  `policy.trust: untrusted`. Write capability is opt-in.
- **Idempotent automation.** `install.sh`, `bin/kerux` and `deploy/aws/userdata/bootstrap.sh` must be safe to
  re-run on a half-configured host.
- **Small PRs, one concern each.** Prefer a focused change over a wrapper or abstraction "for later".

## Development

```bash
git clone https://github.com/fzmhd1/kerux && cd kerux
scripts/lint.sh          # shellcheck, cfn-lint, yamllint, JSON schema validation of connectors
```

Shell is Bash 4+ (`#!/usr/bin/env bash`, `set -euo pipefail`, `shellcheck` clean). Python helpers target
the Python version Hermes installs (3.14) and must run with only the standard library plus PyYAML.

## Adding a connector

1. `mkdir connectors/<name>` and write `connector.yaml` following `connectors/schema/connector.schema.json`.
2. Prefer an official or well-maintained MCP server; record the exact package/image and version.
3. Fill `policy.read_only_tools` from the server's actual tool list (paste `kerux test <name>` output).
4. Add a row to `docs/connectors.md` and run `scripts/lint.sh`.

## Commits and releases

Conventional commits (`feat:`, `fix:`, `docs:`, `deploy:`). Releases are tags `vX.Y.Z`; the release
workflow publishes `install.sh` and the CloudFormation template as release assets.

By contributing you agree your contributions are licensed under Apache-2.0.
