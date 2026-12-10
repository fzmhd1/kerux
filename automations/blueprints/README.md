# Blueprints — ready-made duties and signals

One file per blueprint. `kerux blueprint list|show <name>` reads them; `kerux blueprint add <name> --channel <C…|U…>
[--at HH:MM] [--tz TZ] [--as <job-name>]` creates the duty or signal with the recipe's prompt and schedule.
In Slack, `/kerux blueprints` shows the same catalog.

Fields: `name`, `kind` (duty|signal), `title`, `summary`, `schedule` (cron for duties; `every Nm` for signals),
`monitor` (signals: a script from `automations/monitors/`, or a URL), `args_hint` (signals: the monitor arguments the operator must pass with `--args "…"`; required when the hint has no `(optional)`), `needs` (connectors the prompt relies on,
informational), `prompt`. Add your own file here (in your fork) or under `<data dir>/kerux-blueprints/`.
