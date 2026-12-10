# Quickstart (laptop or VM)

Target: from nothing to a reply in Slack in under 10 minutes. Phase 1 status: scripted, not yet timed end-to-end.

## Prerequisites

- Linux or macOS, Bash 4+, `git`, `curl`, `tar`. Linux additionally needs `libatomic` (the Hermes installer
  installs it, asking for sudo once).
- A Slack workspace where you can create apps (workspace admin, or app creation allowed for members).
- A model provider: an Anthropic or OpenAI API key, Amazon Bedrock access, or a Nous Portal subscription.

## 1. Install

```bash
curl -fsSL https://raw.githubusercontent.com/fzmhd1/kerux/main/install.sh | bash
export PATH="$HOME/.local/bin:$PATH"
```

This installs Hermes Agent (stable channel, browser tools skipped) and the `kerux` CLI.

## 2. Initialise

```bash
kerux init
```

The wizard:

1. Generates the Slack app manifest (`kerux manifest`).
2. **Creates and installs the Slack app for you.** You paste one App Configuration token and click **Allow** in
   the browser; Kerux mints both tokens, makes you the first allowed user, runs a self-check and sends you a
   welcome DM — see [slack-app.md](slack-app.md). (`kerux init --manual` keeps the paste-the-tokens path.)
3. Applies the hardened profile ([`profile/config.yaml`](../profile/config.yaml)).
4. Runs `kerux model` if no provider is configured yet.
5. Prints the service command for your platform.

## 3. Run

```bash
kerux service install      # background user service (laptop)
# or
kerux run                   # foreground, for a first test
```

In Slack: open the DM Kerux sent you and say hello — it checks what is wired and walks you through connecting
your systems. In a channel: `/invite @<your app>`, then `@<your app> hello`.

## 4. Connect something

```bash
kerux connect github        # prompts for a read-only PAT, tests the connector
kerux restart
```

Ask: `@<your app> what PRs are open in <org>/<repo>?`

## 5. Check health

```bash
kerux doctor
```

## Uninstall

`kerux service uninstall`, then remove `~/.hermes`, `~/.kerux`, `~/.local/bin/{hermes,kerux}` and delete the
Slack app at https://api.slack.com/apps.

## Running Kerux next to an existing Hermes install (isolated home)

If this machine already runs Hermes for yourself, give Kerux its own data directory so configs, tokens and
sessions never mix:

```bash
export HERMES_HOME="$HOME/.kerux-dev/hermes"   # put it in your shell profile for the dev bot's terminal
kerux init                                     # every kerux (and engine) command now targets that directory
kerux run                             # first start prepares an isolated runtime (a few minutes)
```

`kerux doctor` warns when more than one `hermes` launcher is on your PATH; the first one wins.
