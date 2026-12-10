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

Conventional commits (`feat:`, `fix:`, `docs:`, `deploy:`). Label pull requests for the release notes
(`enhancement`, `bug`, `security`, `connector`, `blueprint`, `deploy`, `engine`, `documentation`, `breaking`;
`.github/release.yml` groups them) and add a line under *Unreleased* in `CHANGELOG.md`.

Releasing `vX.Y.Z`: set `KERUX_VERSION=X.Y.Z` in `kerux.lock`, move the changelog entry under a dated heading,
commit, `git tag -a vX.Y.Z`, push the tag, create the GitHub release (generate notes, paste the changelog
section on top), then set `KERUX_VERSION=X.Y+1.0-dev`. `install.sh` installs the latest published release by
default, so a tag is live for new installs the moment its release exists. Bugs in the Slack app flow or the
installer warrant a patch release rather than a hot-fixed `main`.

## Repository layout

```
install.sh                 one-line installer (engine + the kerux CLI; latest release by default)
bin/kerux                  the operator CLI (Bash); lib/*.py are its stdlib+PyYAML helpers
profile/                   SOUL.md persona, hardened config.yaml, skills, locale overrides
plugin/kerux/              the Slack control surface (engine plugin: status card, Allow button, blueprints)
connectors/                connector catalog (connector.yaml + optional SKILL.md per system) + JSON schema
automations/               monitors (signals) and blueprints (ready-made duties/signals)
deploy/aws/                CloudFormation template + EC2 user-data bootstrap
deploy/local/              bootstrap for an always-on Linux home box
docs/                      everything an operator or reviewer reads
scripts/                   lint.sh (the whole test suite), rename.sh
tests/                     stdlib tests with fake Slack/AWS APIs; CI runs them via scripts/lint.sh
```

By contributing you agree your contributions are licensed under Apache-2.0.
