# IDE access (ACP)

Hermes Agent can run as an **ACP server** (Agent Client Protocol, JSON-RPC over stdio), so ACP-capable editors —
VS Code (ACP Client extension), Zed (custom agent server), JetBrains via an ACP plugin — can open a chat with the
*same* agent that lives in Slack: same persona, memory, skills and connectors. The editor renders chat, tool
activity, diffs, terminal output, approval prompts and streamed responses. *(Hermes docs: user-guide/features/acp.)*

Kerux treats this as an **operator-enabled, trusted-developer feature**, off by default.

## What you get

| Mode | How it works | Good for | Not for |
|---|---|---|---|
| **Local** — Kerux runs on the developer's own machine | Editor launches `kerux engine acp`; tools act on the local workspace | Solo use, demos, working on local files with the Slack persona | Teams: one Slack bot token = one running gateway |
| **Remote** — Kerux runs on the team's EC2/home box | Editor launches `kerux engine acp` on the host over SSH (SSH-over-SSM, no inbound ports) | Chatting with the team agent from the IDE; driving work in **host-side repo checkouts** — the agent works on its own machine, humans review the pull request | Editing files on your laptop: ACP file/terminal tools run **on the gateway host**, not on the editor machine |

The ACP server (`kerux engine acp`) is a viewer of the running gateway daemon, so the remote mode shares sessions, MCP servers
and memory with Slack; `platform_toolsets.acp` decides which toolsets and MCP servers ACP sessions see.

## Security posture (read before enabling remotely)

- The default `hermes-acp` toolset includes `terminal` and `execute_code`. Over SSH that means the developer can
  run commands **as the `kerux` user on the bot host**, which holds `.env`. Narrow it first, per the Hermes docs:

  ```yaml
  platform_toolsets:
    acp: [file, web, skills]        # add specific MCP server names to expose connectors
  agent:
    disabled_toolsets: [code_execution]
  ```

- Grant SSH-over-SSM only to named operators/developers (`ssm:StartSession` on the instance + an SSH key for the
  `kerux` user). Prefer a **separate Hermes profile** for IDE access when it must have different tools or
  memory than the Slack bot (`hermes profile create ide`; same gateway, own toolsets).
- Approvals reach the editor as *allow once / allow for session / allow always / deny*; `allow always` writes the
  permanent allowlist — treat like a production change.
- An editor that answers approvals programmatically (some hosts do) turns ACP into unattended execution.

## Enabling (planned `kerux acp enable`, Phase 2)

1. On the host, as `kerux`: `cd ~/.hermes/hermes-agent && source ./activate && python -c "import pm; pm.sync_venv(['acp'], explicit=True)"`,
   then `kerux engine acp --check`.
2. Merge the `platform_toolsets.acp` narrowing above into `config.yaml`; restart the gateway.
3. Developer side (`~/.ssh/config`):
   ```
   Host kerux
     HostName i-0123456789abcdef0
     User kerux
     ProxyCommand sh -c "aws ssm start-session --target %h --document-name AWS-StartSSHSession --parameters portNumber=%p"
   ```
   VS Code `acp.agents`: `{"Kerux": {"command": "ssh", "args": ["kerux-host", "kerux", "engine", "acp"]}}` (Zed: the same
   command/args as a custom agent server). Hermes keeps stdout clean for JSON-RPC and logs to stderr.

Status: design only — nothing in Kerux enables ACP yet. Verification items: sshd on AL2023 bound for SSM-SSH,
PATH for non-interactive SSH commands (`kerux` lives in `~/.local/bin`), and the exact ACP plugin for JetBrains.
