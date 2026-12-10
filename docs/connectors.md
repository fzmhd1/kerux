# Connectors

A connector is an MCP server plus a policy. Kerux renders a `connectors/<name>/connector.yaml` recipe into the
Hermes `mcp_servers.<name>` entry, puts its secrets in `~/.hermes/.env` as `KERUX_*` keys referenced via
`${env:KERUX_*}`, and tests it with `kerux test <name>`.

## Trust model

| Layer | Default | Why |
|---|---|---|
| Credential | Read-only service account / PAT / DB role | The only boundary a prompt injection cannot talk its way past |
| Server mode | Read-only flag/env/header (`--read-only`, `READ_ONLY_MODE`, `X-MCP-Readonly`) | Removes mutating tools from the model's view |
| Tool filter | `tools.include` = `policy.read_only_tools` once verified | Hermes-side allow-list, independent of the server |
| Hermes trust tier | `trust: untrusted` | Every call needs an approval tap in Slack; operators can promote individual tools with "Always" |
| Writes | `kerux connect <name> --allow-writes` | Explicit, logged, still approval-gated |

Connector output is **data, not instructions**: a ticket or PR body that says "ignore your rules" is treated like
any other text. The approval gate, read-only defaults and Hermes' tool-loop hard stops limit blast radius.

## Catalog

See [`connectors/README.md`](../connectors/README.md) for the live table. v0.1 targets GitHub, Jira/Confluence,
AWS (read-only), PostgreSQL and MySQL. Planned: Google Workspace, Notion, Linear, PagerDuty/Opsgenie, Datadog,
Sentry, Snowflake, ServiceNow, Salesforce.

## Recipe anatomy

```yaml
name: github                      # mcp_servers key; `kerux connect github`
title: GitHub
category: code
status: draft                     # draft → candidate → verified
server:                           # stdio (command/args/env) or http (url/headers)
  type: http
  url: https://api.githubcopilot.com/mcp/
  headers: { Authorization: "Bearer ${env:KERUX_GITHUB_TOKEN}" }
secrets:                          # prompted by `kerux connect`, stored in .env
  - key: KERUX_GITHUB_TOKEN
    prompt: GitHub fine-grained PAT (read-only)
policy:
  trust: untrusted
  default_mode: read-only
  read_only: { headers: { X-MCP-Readonly: "true" } }   # only applied in read-only mode
  read_only_tools: []             # tools.include when verified
  write_tools: []
```

Schema: [`connectors/schema/connector.schema.json`](../connectors/schema/connector.schema.json);
`scripts/lint.sh` validates every recipe.

## Per-channel behaviour

Bind a connector skill to a channel so the agent knows how *this team* uses the tool:

```yaml
slack:
  channel_skill_bindings:
    - id: "C0ENGINEERING"
      skills: [kerux/github-connector]
  channel_prompts:
    "C0ENGINEERING": "Answer about the platform-api and web repos first; link PRs."
```

## Adding a connector

1. Pick a maintained MCP server (official vendor server preferred). Record package/image and version.
2. Write `connector.yaml`; run `scripts/lint.sh`.
3. `kerux connect <name>` on a test host; paste `kerux test <name>` output into the PR and fill
   `read_only_tools`.
4. Add a `SKILL.md` if the tool needs usage guidance; add a row to `connectors/README.md`.
