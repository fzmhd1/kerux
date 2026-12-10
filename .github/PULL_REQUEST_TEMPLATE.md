## What and why

<!-- One concern per PR. Link the issue if there is one. -->

## Grounding

<!-- Every engine command, config key or env var you rely on must exist in the pinned release (kerux.lock).
     Paste the doc URL or source path here. -->

## Checklist

- [ ] `scripts/lint.sh` passes locally
- [ ] No secrets, member IDs or hostnames in code, fixtures, docs or screenshots
- [ ] Deny-by-default and approval-before-write are intact (or the PR says why not)
- [ ] No telemetry, analytics or phone-home of any kind
- [ ] Docs updated where behaviour changed; `CHANGELOG.md` → Unreleased
- [ ] Labelled for the release notes: `enhancement` · `bug` · `security` · `connector` · `blueprint` · `deploy` · `engine` · `documentation` · `breaking`
