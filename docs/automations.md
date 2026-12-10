# Automations: duties and signals

Kerux makes the agent proactive without opening any inbound port. Both kinds of automation are ordinary Hermes
cron jobs (named `duty:<name>` / `signal:<name>`, visible to `kerux engine cron list`), so everything Hermes offers —
run history, failure incidents, pause/resume, per-job model pins — applies. Kerux adds naming, Slack delivery,
a catalog of change-detection monitors, and guard rails.

Nothing fires unless the gateway is running (`kerux status`): the Hermes scheduler lives inside it.

## Duties — recurring work on a schedule

```bash
kerux duty add morning-digest --every "0 9 * * 1-5" --tz Europe/London --channel C0123456789 \
  "Post a short morning digest: open PRs awaiting review, tickets in 'Needs Triage', alarms in ALARM. ≤ 10 lines."

kerux duty list
kerux duty run morning-digest        # fire on the next scheduler tick
kerux duty pause|resume|remove morning-digest
```

Options: `--every <cron|'every 2h'|30m>` (required), `--channel <C…|U…>` (required; a Slack ID, not a name —
copy it from the channel's details pane), `--tz <IANA>`, `--skill <name>` (repeatable), `--model <id>` (pinned so
later `kerux model` changes do not touch the job), `--provider`, `--reasoning <level>`, `--workdir <dir>`,
`--continuity` (each run sees its previous output — good for incremental digests), `--no-catch-up`, `--paused`.

The prompt must be self-contained: the duty runs in a fresh session with the Kerux persona, team rules and
connectors, but no chat history. Output is posted raw (no "Cronjob Response" header).

## Signals — act only when something changes

A signal is a cron job in Hermes **monitor mode**: a cheap monitor runs every tick, Hermes hashes its exact
output, and the agent only runs when the output differs from the last time it ran. Unchanged ticks are silent
and cost no tokens. The agent's prompt receives a `MONITOR CHANGE DETECTED` section with a diff of the output.

```bash
kerux signal add review-queue --every 10m --channel C0123456789 \
  --monitor github_pulls --args "--repo acme/api --repo acme/web --review-requested platform-team" \
  "Open PRs changed. For each added or removed PR say what it is, who should look, and anything blocking."

kerux signal add triage-inbox --every 15m --channel C0123456789 \
  --monitor jira_jql --args "--jql 'project = OPS AND status = \"Needs Triage\"'" \
  "New triage tickets. Read each one, propose a priority and owner, and ask one clarifying question if needed."

kerux signal add alarms --every 5m --channel C0123456789 \
  --monitor cloudwatch_alarms --args "--prefix prod-" \
  "Alarm state changed. Correlate with recent deploys/tickets you can see and suggest the first check."

kerux signal add status-page --every 5m --channel C0123456789 \
  --monitor-url https://status.example.com/api/v2/status.json \
  "A vendor status page changed. Summarise and say whether it affects us."

kerux signal monitors      # list the catalog
kerux signal list|run|pause|resume|remove <name>
```

How it is wired: `kerux signal add` copies the catalog into `$HERMES_HOME/scripts/kerux-monitors/`, writes a
one-line wrapper `$HERMES_HOME/scripts/kerux-signals/<name>.sh` carrying the `--args` (Hermes runs monitor
scripts without arguments and requires them under `scripts/`), **probes the monitor once** (bad credentials or
arguments abort the command and leave nothing behind), then creates the job with
`--monitor-script kerux-signals/<name>.sh`. The first successful tick establishes the baseline and does run the
agent once ("here is the current state"); afterwards only changes do.

### Catalog monitors

| Monitor | Watches | Arguments | Credentials (from `.env`, same as the connector) |
|---|---|---|---|
| `github_pulls` | open PRs per repository | `--repo o/n` (repeatable), `--review-requested <user|team>`, `--label L`, `--draft` | `KERUX_GITHUB_TOKEN` (`KERUX_GITHUB_API` for GHES) |
| `jira_jql` | result set of a JQL query | `--jql '…'`, `--field <name>` (repeatable), `--max N` | `KERUX_JIRA_URL`, `KERUX_ATLASSIAN_EMAIL`, `KERUX_ATLASSIAN_API_TOKEN` |
| `cloudwatch_alarms` | alarms in ALARM (optionally INSUFFICIENT_DATA) | `--region`, `--prefix`, `--include-insufficient` | instance role / AWS env via the AWS CLI |
| *(URL)* | any HTTP(S) JSON/text endpoint | `--monitor-url` | none (public, SSRF-safe fetch, no redirects) |

### Writing a monitor

Any script under `$HERMES_HOME/scripts/` works (`--monitor <path>`); the catalog pattern is a stdlib-only
Python file with a `render()` function and `_common.stable_lines()`:

- **Byte-stable output.** Sorted lines, no timestamps, counters, durations, "updated" fields, random order.
  Include a field only if a change in it should wake the agent.
- **Fail loudly, print nothing.** On auth/network errors exit non-zero (`_common.fail`). Hermes records an ERROR
  and keeps the previous hash; an error *line* on stdout would itself look like a change.
- **Short lines.** The agent sees the diff plus your prompt, not the systems themselves — but it can then use
  the connectors to dig in.
- Test with `tests/test_monitors.py`: render twice from shuffled input and assert equality.

## Operating

- `kerux engine cron runs` / `kerux engine cron incidents` — attempts and durable failures; `kerux engine cron doctor` — health.
- A paused gateway (`kerux engine pause`) pauses automations too.
- Spend: pin cheaper models on chatty signals (`--model …`), and keep polling intervals honest — a 5-minute
  monitor is 288 cheap script runs a day and zero agent runs when nothing changes.
- Noise budget: if a signal fires more than a few times a day, tighten its arguments (labels, prefixes, JQL)
  rather than its prompt.

## Not in scope yet

- Inbound webhooks (GitHub/Jira push events). Design option: a tiny relay (API Gateway → SQS) polled by a
  `--no-agent` cron that drains the queue into a monitor file — still no inbound port on the agent host.
- Follow-through on channel-originated tasks (goals / delegation defaults) — Phase 2.5 task 3.
