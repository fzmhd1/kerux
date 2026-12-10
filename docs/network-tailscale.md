# Network: Tailscale as the connective tissue (design)

Status: **proposal** for Phase 2 (`kerux connect tailscale`) with hooks in Phase 3 (AWS) and Phase 5 (local
hosting). Facts below come from the Tailscale docs (auth keys, tags, OAuth clients, Tailscale SSH, Serve,
Aperture) read on 2026-12-10; items marked *verify* are to be confirmed on the first live tailnet.

## Why

Kerux's promise is "Slack is the control room; everything you own is one @mention away". Today the host can
reach the public internet and whatever the customer exposes to it. Most of what teams actually want the agent
to touch is *not* public: Grafana, Jenkins, databases, internal wikis, a NAS, a build box, a laptop. Tailscale
gives every one of those a stable identity and an encrypted path with **no inbound ports anywhere** — the same
posture Kerux already insists on for Slack (Socket Mode) and AWS (zero-ingress SG + SSM).

With the host on the tailnet:

| Need | Without Tailscale | With Tailscale |
|---|---|---|
| Agent reaches internal systems | VPN appliance, bastions, or exposing services publicly | MagicDNS names (`grafana.tail1234.ts.net`) reachable from the host; connectors point at them unchanged |
| Operator reaches the host | SSM (AWS only) or SSH over the internet | Tailscale SSH from any of the operator's devices, identity-based, no keys to manage; check mode for re-auth on sensitive hosts |
| Local hosting (home box, laptop, SSD) | Port forwarding or nothing | Fully reachable for admin, still invisible to the internet |
| Setup pages (OAuth callback for a remote host, connector secret entry) | Impossible without a public URL | **Tailscale Serve**: HTTPS with a valid cert on `kerux.tail1234.ts.net`, reachable only from the tailnet |
| "Control my machines from Slack" | Agents on every machine | Tailscale SSH *from* `tag:kerux` to machines the owner explicitly grants, approval-gated in Slack |
| Model spend and access per person | Per-deployment API key, Bedrock billing | Optional **Aperture** (Tailscale's AI gateway): identity-based routing to OpenAI/Anthropic/Google, per-user and team budgets, org-wide usage view |

## How the host joins

1. The customer creates an **OAuth client** (scope `auth_keys`, tag `tag:kerux`) or a single **pre-authorized,
   tagged auth key** (`tag:kerux`, non-reusable, ≤ 90 days; ephemeral for containers). Tags give the host a
   non-human identity so no person's login is on the server. *(auth-keys, oauth-clients docs)*
2. `kerux connect tailscale` installs Tailscale (official install script, package-signed), then runs
   `tailscale up --auth-key=<key> --hostname=kerux --advertise-tags=tag:kerux [--ssh]` and verifies with
   `tailscale status --json`. With an OAuth client, Kerux mints the auth key via the Tailscale API first, so
   the long-lived secret is the OAuth client, stored like any other connector secret (`KERUX_TAILSCALE_OAUTH_*`).
3. On AWS the CloudFormation stack gains optional `TailscaleAuthKey` / OAuth-client parameters (NoEcho → Secrets
   Manager → `kerux secrets sync`), and `bootstrap.sh` joins the tailnet before the gateway starts. The security
   group stays zero-ingress: Tailscale is outbound-only with NAT traversal/DERP relays.
4. Policy: Kerux ships a **deny-by-default ACL snippet** the customer pastes into their policy file —
   `tag:kerux` may reach only the listed destinations (host:port), nothing else; owners of `tag:kerux` are the
   operators; Tailscale SSH rules are separate and opt-in.

```jsonc
// Example grants for Kerux (customer edits destinations)
"tagOwners": { "tag:kerux": ["group:kerux-operators"] },
"grants": [
  { "src": ["tag:kerux"], "dst": ["tag:observability"], "ip": ["tcp:443", "tcp:3000"] },   // Grafana, Prometheus
  { "src": ["tag:kerux"], "dst": ["tag:databases"],     "ip": ["tcp:5432", "tcp:3306"] },  // read-only DB users still apply
  { "src": ["group:kerux-operators"], "dst": ["tag:kerux"], "ip": ["tcp:22", "tcp:443"] }  // admin SSH + setup page
],
"ssh": [
  { "action": "accept", "src": ["group:kerux-operators"], "dst": ["tag:kerux"], "users": ["kerux", "root"] }
]
```

## What becomes possible from Slack

- **Connectors over the tailnet** — the Grafana/Jenkins/GitLab/Postgres URLs in connector recipes can be
  MagicDNS names; nothing else changes. Connector recipes get an optional `network: tailnet` hint so
  `kerux doctor` checks reachability with `tailscale ping`.
- **Remote command execution on the owner's machines** — opt-in: the owner adds a Tailscale SSH rule with
  `src: ["tag:kerux"]` to specific machines (`dst`) and users. Kerux then exposes a `tailnet-exec` skill:
  "@Kerux restart the media server on nas" → `ssh kerux@nas 'systemctl restart jellyfin'` **after an approval
  tap**, with the command shown verbatim, logged, and refused for machines not in a Kerux-side allow-list.
  Tagged-device sources cannot use check mode (Tailscale limitation), so the Slack approval *is* the
  re-authentication — never skip it.
- **Tailnet awareness** — a Tailscale connector (community MCP servers exist; verify one against the REST API
  and pin it in the catalog) answers "which devices are online / what can I reach / who connected", read-only.
- **Remote-host bootstrap without a laptop detour** — on a tailnet host, `kerux init` can serve the OAuth
  callback and a tailnet-only setup page via `tailscale serve` (`https://kerux.tail1234.ts.net/oauth/callback`,
  valid HTTPS cert, tailnet-only). The operator opens it from any of their devices. *(verify: Slack accepts the
  `*.ts.net` HTTPS redirect URL — it should, it is a public DNS name with a valid certificate.)*
- **Secrets without Slack** — the same tailnet-only setup page is where connector tokens are entered (a small
  form posting to the host, writing `.env`), so secrets never traverse Slack and never need SSH.
- **Spend per person (optional)** — point `model.base_url` at an Aperture gateway: requests authenticate with
  Tailscale identity instead of a shared provider key; admins set per-user/team budgets and see org-wide
  usage. Candidate for the Phase 4 spend-visibility item for customers already on Tailscale.

## Gotchas

| Gotcha | Mitigation |
|---|---|
| Reusable auth keys leak = anyone can join as `tag:kerux` | Default to OAuth client or a single-use pre-authorized key; expiry ≤ 90 days; `kerux doctor` warns on reusable keys |
| Node key expiry (180 days default) silently drops the host off the tailnet | Disable key expiry for the Kerux node in the admin console (tagged nodes: documented step) or alarm on `tailscale status` != Running |
| Tailscale SSH from the agent = root-equivalent power on target machines | Opt-in per machine, non-root users where possible, approval tap per command, Kerux-side machine allow-list, audit log line per execution |
| ACL mistakes expose more than intended | Ship the deny-by-default snippet; `kerux doctor` lists what `tag:kerux` can reach (`tailscale debug netmap` / API) and flags `*` |
| Corporate Tailscale with SSO/SCIM | Tags and OAuth clients are standard; coordinate with the tailnet admin; no user identity on the server |
| Serve needs HTTPS certs enabled in the tailnet | `kerux connect tailscale` checks and prints the one-click admin-console step |

## Proposed CLI surface

```
kerux connect tailscale [--auth-key-env KERUX_TAILSCALE_AUTHKEY | --oauth] [--ssh] [--serve-setup-page]
kerux net status          # tailscale status summary + what tag:kerux can reach
kerux net exec <machine> "<command>"   # operator-side helper; the Slack path is the approval-gated skill
```

## Verification before shipping

1. Host joins a test tailnet with a tagged single-use key; `tailscale status` shows `tag:kerux`; a connector
   reaches a private Grafana by MagicDNS name; the public internet still cannot reach the host.
2. `tailscale serve` exposes the setup page; the Slack OAuth callback works against `https://kerux.<tailnet>.ts.net`.
3. Tailscale SSH from the host to a lab machine succeeds only for the machine in the grant; a command from Slack
   requires an approval tap and is logged.
4. ACL snippet applied → `kerux doctor` reports exactly the granted destinations.
