# Slack app setup

Kerux runs as a Slack app **in your workspace**, talking to your own host over Socket Mode (outbound WebSocket —
no public URL, no inbound ports). Nothing is hosted by the Kerux project.

## The default path: two human actions

`kerux init` creates, installs and verifies the app for you. You do exactly two things:

| You | Why Slack needs a human here |
|---|---|
| **1. Paste an App Configuration token** — https://api.slack.com/apps → scroll to *Your App Configuration Tokens* → **Generate** → copy the *Access Token* (`xoxe.xoxp-…`) | This token authorises creating apps in your workspace. It is tied to you + this workspace, expires after 12 hours and is never stored by Kerux. (A refresh token `xoxe-1-…` is also accepted; Kerux rotates it.) |
| **2. Click "Allow"** when your browser opens | Installing an app into a workspace is an OAuth consent; there is no API that skips it. |

Everything else is automated with Slack's APIs:

1. `apps.manifest.create` builds the app from the generated manifest (`kerux manifest`) (all bot scopes, events, Socket
   Mode, every slash command, Agent view) plus a `http://localhost:<port>/oauth/callback` redirect URL.
2. Your browser opens `oauth/v2/authorize`; after **Allow**, Slack redirects to a one-shot listener on your
   machine; Kerux exchanges the code (`oauth.v2.access`) for the **bot token** and learns **your member ID**.
3. `apps.token.create` mints the **Socket Mode app-level token** (`connections:write`). This is the endpoint
   Slack's own settings page uses but it is not in the public reference; if it ever fails, Kerux prints the
   exact click path to generate the token once and asks you to paste it — nothing else changes.
4. Self-check: `auth.test`, `apps.connections.open` (Socket Mode token works), then a **welcome DM** to you.
5. `~/.hermes/.env` (0600) gets `SLACK_BOT_TOKEN`, `SLACK_APP_TOKEN` and `SLACK_ALLOWED_USERS=<your ID>` —
   the deny-by-default allow-list is satisfied without anyone hunting for a member ID.

`kerux init` then applies the profile, asks for a model provider if none is set, and prints the one-line
service command. Start it, open the DM Kerux sent you, and let it finish setup with you: the `kerux-onboarding`
skill checks what is wired, tells you exactly what to grant per connector, verifies each with a live call and
diagnoses failures.

### Remote host (EC2, home server)

The browser step happens where a browser is. Run `kerux slack-bootstrap --out tokens.json` on your laptop,
then move the values into the host's `~/.hermes/.env` (or Secrets Manager → `kerux secrets sync`). With
Tailscale enabled, the callback can instead be served on the tailnet (see `docs/network-tailscale.md`).

### Manual path

`kerux init --manual` prints the click-by-click instructions (create from manifest, generate app-level token,
install, copy member ID) and runs the engine's interactive Slack setup (you type the tokens). Use it if your Slack admin policy forbids
configuration tokens.

Workspace admins: if app installation requires approval in your workspace, the **Allow** step becomes an
approval request to the admin — nothing else changes.

## Naming in Slack

The app's name, description, command descriptions and Agent blurb come out as Kerux (or `KERUX_BOT_NAME`): `kerux
manifest` generates the manifest with the engine and then `lib/brand_manifest.py` rewrites every human-readable
field. One command keeps its name: `/hermes <subcommand>` — the engine's Slack adapter registers exactly that
umbrella command, so it cannot be renamed without a fork. Every subcommand is also a first-class slash command
(`/new`, `/help`, `/status`, …), so people rarely need it.

## What the manifest grants

Bot scopes (Agent-view manifest, engine v1.0.0): `app_mentions:read`, `assistant:write`, `channels:history`,
`channels:read`, `chat:write`, `commands`, `files:read`, `files:write`, `groups:history`, `groups:read`,
`im:history`, `im:read`, `im:write`, `mpim:history`, `mpim:read`, `reactions:read`, `users:read`.
Events: `app_context_changed`, `app_home_opened`, `app_mention`, `message.channels`, `message.groups`,
`message.im`, `message.mpim`, `reaction_added`, `reaction_removed`. Interactivity and Socket Mode on; token
rotation off.

## Behaviour defaults (set by the Kerux profile)

| Where | Behaviour |
|---|---|
| 1:1 DM | Always answers allow-listed users; unknown users get a pairing prompt |
| Channel | Answers only when @mentioned; replies in a thread; follows that thread without further mentions |
| Group DM | Treated like a channel (mention required) |
| Message addressed to someone else (`@priya …`) | Ignored unless the bot is also mentioned |
| Other bots/apps | Ignored (`allow_bots: none`) |
| Rendering | Block Kit, live task cards, native streaming, feedback buttons, suggested prompts |

Tune per deployment in `~/.hermes/config.yaml` — e.g. `slack.free_response_channels` for an ops channel where
every message should be answered, `slack.allowed_channels` to fence the bot into specific channels,
`slack.channel_skill_bindings` to load a skill per channel.

## Adding people

Operators add member IDs to `SLACK_ALLOWED_USERS` (comma-separated) and restart the gateway. An unknown user's
pairing prompt tells them whom to ask. A `kerux allow @user` helper is planned.

## Keeping the app in sync

After `kerux upgrade`, run `kerux manifest` and paste the new JSON into **Features → App Manifest** so new slash
commands appear; Slack prompts for a reinstall when scopes changed. (`apps.manifest.update` automation with a
fresh configuration token is planned.)

## Rotation

Regenerate tokens under **Install App** (bot token: reinstall) and **Basic Information** (app token), update the
secret (`kerux/<stack>/slack` on AWS, or `~/.hermes/.env` locally), run `kerux secrets sync` on AWS, then
`sudo kerux restart`.
