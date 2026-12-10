# Workspaces — thread → pull request (design)

Status: **proposal** (Phase 4 headline). Nothing here is implemented; `docs/PLAN.md` D14.

## Goal

"@Kerux fix the flaky `OrderServiceTest` in `acme/api`" → the agent clones/updates the repository on *its own*
host, works in an isolated sandbox, pushes a branch and opens a pull request **as the bot's own identity**, posts
the link in the thread, and later picks up review comments addressed to it. Humans review and merge in GitHub.
All of it runs on infrastructure the customer owns; the only hosted service involved is their own GitHub.

## Building blocks already in Hermes v1.0.0

| Need | Hermes primitive | Notes |
|---|---|---|
| Checkout isolation per task | `hermes worktree` / `--worktree`, `--workdir` with AGENTS.md injection | one worktree per Slack thread; cheap, shares the object store |
| Command isolation | terminal `env_type: docker` (`docker_image`, `docker_volumes`, `docker_mount_cwd_to_workspace`, per-session isolated containers, `docker_extra_args` for network/resource flags) | keeps `.env`, the Hermes home and the host OS out of reach of agent commands |
| Tool scoping per surface | `platform_toolsets`, `agent.disabled_toolsets`, MCP `tools.include` | shell + file tools only where Workspaces are enabled |
| Approvals | `trust: untrusted` MCP taps, terminal approval prompts in Slack | one tap before `git push` / PR creation |
| Secrets | `${env:VAR}` from `.env`, `hermes secrets` sources | GitHub App private key in Secrets Manager → `.env` |
| Background follow-up | cron monitor mode (`kerux signal`) | "review comments mentioning the bot" monitor |

## Options

### A. Git identity

| | Personal access token of an operator | Deploy keys per repo | **GitHub App installation (recommended)** |
|---|---|---|---|
| Who the commit/PR is attributed to | a human (misleading; audit nightmare) | nobody (pushes only; cannot open PRs) | `kerux[bot]` — honest attribution, PRs by the bot, reviews requested from humans |
| Scope | whatever the human has | one repo each | per-installation repo selection + fine-grained permissions (contents: write, pull_requests: write, metadata: read) |
| Credential lifetime | long-lived | long-lived | private key at rest; **installation tokens minted on demand, valid 1 h** — nothing long-lived ever touches a working tree |
| Rotation | manual | per repo | rotate one key; tokens expire by themselves |
| Branch protection | counts as a person | n/a | can be exempted or required-to-review like any actor; bot cannot approve its own PR |

Recommendation: **GitHub App**, one per Kerux deployment, created by the customer in their org
(`kerux-<org>`), installed on selected repositories. Kerux stores `KERUX_GITHUB_APP_ID`, `KERUX_GITHUB_APP_INSTALLATION_ID`
and `KERUX_GITHUB_APP_PRIVATE_KEY_FILE` (0600, rendered from Secrets Manager). A small helper (`kerux gh-token`) mints a
1-hour installation token and configures `git` with a credential helper that calls it — the token never lands in
`.git/config`, the shell history, or the model context. The same token powers the **write-mode GitHub connector** when
one is enabled, so there is a single bot identity across API and git.

Gotcha: GHES/GitHub Enterprise Cloud with EMU may block third-party apps; document a fallback to a machine-user +
fine-grained PAT, still behind the same approvals.

### B. Where the code lives

| | Clone per task (ephemeral) | **Persistent clone + worktree per task (recommended)** | Remote dev environment (Codespaces/devcontainer) |
|---|---|---|---|
| Cold start | slow for big repos | fast after the first clone (`git fetch` + `worktree add`) | depends on provider |
| Disk | bounded by cleanup | one object store + N worktrees; prune on PR close | off-host |
| Secrets exposure | same host | same host, but bind-mounted into the sandbox only | separate infra, extra cost/complexity |
| Fits Hermes | yes | yes — native `worktree` support | no native support today |

Layout: `/var/lib/kerux/repos/<owner>/<name>.git` (bare or mirror) + `/var/lib/kerux/work/<thread-id>/<name>` worktrees,
on a dedicated EBS volume (stack parameter `WorkspaceVolumeSize`), owned by `kerux`. `kerux repo add <url>` registers a
repository (fetch via the App token), `kerux repo list|remove`, and a nightly janitor prunes worktrees whose PR is merged
or closed.

### C. Command isolation

| | Host shell as `kerux` | **Docker terminal backend (recommended)** | Firecracker / microVM |
|---|---|---|---|
| Blast radius | the whole Hermes home incl. `.env` and Slack tokens | container with the worktree mounted, no Hermes home, no instance-metadata access (`--network` egress rules), resource limits | strongest, heavy to operate on one EC2 |
| Toolchains | whatever is on the host | per-language images (`kerux/workspace-node`, `-python`, `-java`), customer-extendable | same |
| Hermes support | default | built in (`terminal.env_type: docker`, image/volume/extra-args options; Hermes flags bind mounts that expose host paths) | none |

Recommendation: Docker backend, agent commands execute in a per-session container; only the worktree and a scratch
volume are mounted; the GitHub token reaches `git` through the credential helper on the **host** side (push happens
from the host, not from inside the container), so the token is never inside the sandbox.

### D. What gets approved

Default policy (editable in `profile/TEAM.md`):

- **No approval:** fetch, read, build, test, lint, commit on a `kerux/<thread>` branch inside the sandbox.
- **One approval tap in the thread:** `git push` and PR creation (the approver's Slack ID is recorded in the PR body),
  force-push to the bot's own branch, closing a PR.
- **Never:** pushing to protected/default branches, merging, editing workflows under `.github/`, touching repos
  not registered with `kerux repo add`. Enforced by the App's permissions and branch protection, not only by prompt.

### E. Follow-through

- A `kerux signal` monitor lists PRs by the bot with new review comments/requested changes since the last state;
  on change, the agent re-enters the matching worktree, addresses comments, pushes (approval tap) and replies in the
  original Slack thread.
- CI failures on the bot's PR: same mechanism via the check-runs API.
- Thread memory: the originating thread id ↔ worktree ↔ PR mapping lives in a small SQLite table under the Kerux
  home; `kerux repo status` shows it.

## Proposed CLI surface

```
kerux repo add https://github.com/acme/api [--default-branch main] [--image kerux/workspace-java]
kerux repo list | remove acme/api | status
kerux workspace enable      # installs Docker backend config, GitHub App env, worktree root, janitor duty
kerux gh-token              # prints a fresh installation token (for scripts/credential helper only)
```

Slack: `@Kerux work on <ticket or description> in <repo>` opens a workspace; the task card shows branch, PR link,
CI status.

## Risks and mitigations

| Risk | Mitigation |
|---|---|
| Prompt injection via repo content (README, issues) steering the agent to exfiltrate | read-only connectors, Docker egress restrictions, no secrets in the sandbox, approval tap before any push, PR review by humans |
| Runaway builds filling disk/CPU | container limits, worktree janitor, `MemoryMax`/`TasksMax` on the unit |
| Token leakage in logs | token minted by a helper, never passed as an argument; redaction in Hermes logs; 1-hour lifetime |
| "Bot approved its own PR" | GitHub forbids it; branch protection requires a human review |
| Repo bloat on one EC2 | dedicated EBS volume, size parameter, shallow fetch for huge monorepos |

## Verification before shipping

1. On a dev deployment: register a sandbox repo, run "fix the failing test", confirm the PR is authored by
   `kerux-<org>[bot]`, the thread received the link after one approval tap, and the container had no access to
   `~/.hermes` or the instance metadata endpoint.
2. Review-comment signal picks up a "please also update the docs" comment and the bot pushes a follow-up commit.
3. Delete the stack: worktrees gone with the volume, App key gone with the secret, nothing left in the repos but
   the branch/PR history.
