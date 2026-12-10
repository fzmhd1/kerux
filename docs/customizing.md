# Make it yours

Kerux is a starting point, not a product you adapt to. Every behaviour is a plain file you are expected to
edit, replace or delete — the Apache-2.0 licence means you can fork it, rebrand it (`scripts/rename.sh`),
ship it inside your company or sell support for it. Nothing phones home (see [`PRIVACY.md`](../PRIVACY.md)),
so a modified Kerux is simply yours.

## The map: what to change, where

| You want to… | Edit | Notes |
|---|---|---|
| Change the bot's personality, tone, rules of engagement | `profile/SOUL.md` → applied to `<home>/SOUL.md` | Markdown read by the agent on every turn. `kerux apply-profile` never overwrites a customised `SOUL.md` |
| Capture how **your** team works (repos, environments, owners, forbidden actions) | `<home>/SOUL.md` today; `profile/TEAM.md` template planned (Phase 2.5) | Keep it short and declarative; the agent treats it as standing rules |
| Who may talk to the bot, where, how | `<home>/.env` (`SLACK_ALLOWED_USERS`, `SLACK_ALLOWED_CHANNELS`, `SLACK_HOME_CHANNEL`) and `<home>/config.yaml` → `slack.*`, `platforms.slack.extra.*` | Hermes documents every key: hermesagent.com/docs/user-guide/messaging/slack |
| Looser or stricter defaults (free-response channels, reactions, streaming, cards) | `<home>/config.yaml` | Re-running `kerux apply-profile` re-merges Kerux defaults but keeps keys you added; change a Kerux default by editing `profile/config.yaml` in your fork |
| Add a system the bot can reach | `connectors/<name>/connector.yaml` (+ optional `SKILL.md`) | Validate with `scripts/lint.sh`; then `kerux connect <name>`. Any MCP server works: stdio or HTTP |
| Allow writes somewhere | `kerux connect <name> --allow-writes` | Still approval-gated while `trust: untrusted` |
| Teach the bot a procedure | a skill directory under `<home>/skills/` (`SKILL.md`) or `profile/skills/` in your fork | Skills load only when relevant; keep them imperative |
| Make the bot proactive | `kerux blueprint add <name>` from the catalog, or `kerux duty add …` / `kerux signal add …`; your own recipes in `<data dir>/kerux-blueprints/`; new monitors in `automations/monitors/` | Monitors are stdlib Python with one contract: byte-stable output |
| Decide who may run which slash commands | `platforms.slack.extra.user_allowed_commands` (profile) and `allow_admin_from` (operators; `KERUX_OPERATORS` in `.env`) | Gates slash commands only, never chat |
| Change the Slack control surface itself | `plugin/kerux/` (status card, Allow button, catalog) | An ordinary engine plugin: `hermes plugins validate plugin/kerux` keeps it honest |
| Change the model, provider or reasoning effort | `kerux model`, per-duty `--model`, `<home>/config.yaml` → `model.*` | Bedrock keeps data in your AWS account; local/OSS models work through any OpenAI-compatible endpoint |
| Change how it is deployed | `deploy/aws/cloudformation/kerux-ec2.yaml`, `deploy/aws/userdata/bootstrap.sh`, `deploy/local/bootstrap.sh` | Plain CloudFormation and Bash; no custom tooling to learn |
| Change what `kerux` itself does | `bin/kerux` (Bash), `lib/*.py` (stdlib Python) | ~1,000 lines total; `scripts/lint.sh` is the whole test suite |
| Change what the bot is called in Slack | `KERUX_BOT_NAME` (and `KERUX_BOT_DESCRIPTION`) before `kerux manifest` / `kerux apply-profile`; wording tweaks in `profile/locales/<lang>.yaml` | Display name, manifest text and every chat-facing string follow the name; `/hermes` stays (engine contract, see architecture) |
| Rename the project | `scripts/rename.sh <newname>` | Rewrites names, paths and the GitHub slug |

`<home>` is `~/.hermes` or the data dir you set (`kerux data-dir show`).

## Principles we kept, so you can keep them too

- **Deny by default, widen deliberately.** Allow-lists, read-only connectors, approval taps. Loosen them per
  deployment, knowingly.
- **Hermes is upstream, not forked.** Kerux configures a pinned Hermes release through its public CLI and
  config. Upgrading Hermes is `kerux upgrade`; nothing in Kerux patches Hermes code.
- **Plain files beat frameworks.** YAML, Markdown, Bash, stdlib Python, CloudFormation. Anyone on your team
  can read every line.
- **Verify, don't trust.** Every helper has a test or a probe; `kerux doctor` tells you what is actually true
  on the host.

## Contributing back is optional

If a change is general (a new connector recipe, a monitor, a fix), a pull request is welcome — see
[`CONTRIBUTING.md`](../CONTRIBUTING.md). If it is specific to your organisation, keep it in your fork; that is
what the fork is for.
