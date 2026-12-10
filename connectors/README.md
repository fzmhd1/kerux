# Connector catalog

One directory per connector. `connector.yaml` must validate against `schema/connector.schema.json`
(`scripts/lint.sh` runs the check). Optional `SKILL.md` is installed into the agent's skills when connected.

| Name | Category | Status | Server | Read-only mechanism |
|---|---|---|---|---|
| `github` | code | draft | GitHub hosted MCP (HTTP) | read-only header + read-only PAT |
| `atlassian` | tickets/docs | candidate | `uvx mcp-atlassian` | `READ_ONLY_MODE=true` + service-account permissions |
| `aws` | cloud | candidate | `uvx mcp-proxy-for-aws --read-only` | proxy flag + IAM role scope |
| `postgres` | database | draft | `@modelcontextprotocol/server-postgres` | READ ONLY transactions + read-only DB role |
| `mysql` | database | draft | `uvx mysql-mcp-server` | SELECT-only DB account |

Status meanings: **draft** untested recipe · **candidate** package chosen, pending live `hermes mcp test` ·
**verified** tested, `read_only_tools` filled from the real tool list.

See `docs/connectors.md` for the trust model and how to add a connector.
