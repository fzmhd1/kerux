#!/usr/bin/env bash
# Lint everything: shellcheck, bash -n, cfn-lint, yamllint (if present), connector schema tests, secret scan.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

status=0
step() { printf '\n\033[1m== %s\033[0m\n' "$*"; }
have() { command -v "$1" >/dev/null 2>&1; }

step "bash -n"
for f in install.sh bin/kerux deploy/aws/userdata/bootstrap.sh deploy/local/bootstrap.sh scripts/*.sh; do bash -n "$f"; done
echo ok

step "shellcheck"
if have shellcheck; then
  shellcheck -S style install.sh bin/kerux deploy/aws/userdata/bootstrap.sh deploy/local/bootstrap.sh scripts/*.sh && echo ok || status=1
else
  echo "shellcheck not installed — skipped"; status=1
fi

step "cfn-lint"
if have cfn-lint; then
  cfn-lint deploy/aws/cloudformation/kerux-ec2.yaml && echo ok || status=1
else
  echo "cfn-lint not installed — skipped"; status=1
fi

step "yamllint"
if have yamllint; then
  yamllint -d '{extends: default, rules: {line-length: {max: 160}, document-start: disable, truthy: disable, comments-indentation: disable}}' \
    profile/config.yaml connectors/*/connector.yaml automations/blueprints/*.yaml plugin/kerux/plugin.yaml \
    .github/workflows/*.yml .github/ISSUE_TEMPLATE/*.yml .github/release.yml && echo ok || status=1
else
  echo "yamllint not installed — skipped (optional)"
fi

step "connector schema + renderer tests"
PY=""
for c in python3 python; do
  if have "$c" && "$c" -c 'import yaml, jsonschema' >/dev/null 2>&1; then PY="$c"; break; fi
done
if [[ -z "$PY" ]] && have uv; then
  uv run --quiet --with pyyaml --with jsonschema python tests/test_connectors_schema.py && echo ok || status=1
elif [[ -n "$PY" ]]; then
  "$PY" tests/test_connectors_schema.py && echo ok || status=1
else
  echo "need python with pyyaml+jsonschema, or uv — skipped"; status=1
fi

step "monitor script tests (stdlib)"
MPY="${PY:-$(have python3 && echo python3 || echo python)}"
"$MPY" tests/test_monitors.py && echo ok || status=1
for f in automations/monitors/*.py; do "$MPY" -m py_compile "$f" || status=1; done

step "slack bootstrap tests (stdlib, fake Slack API on localhost)"
"$MPY" tests/test_slack_bootstrap.py && echo ok || status=1
"$MPY" -m py_compile lib/slack_bootstrap.py || status=1

step "data-dir filesystem check tests (stdlib)"
"$MPY" tests/test_datadir.py && echo ok || status=1
"$MPY" -m py_compile lib/datadir.py || status=1

step "branding tests (locale overlay + Slack manifest)"
"$MPY" tests/test_branding.py && echo ok || status=1
"$MPY" -m py_compile lib/brand_locale.py lib/brand_manifest.py || status=1

step "Slack control-surface plugin tests (fake Slack API + pairing store)"
"$MPY" tests/test_plugin.py && echo ok || status=1
for f in plugin/kerux/*.py; do "$MPY" -m py_compile "$f" || status=1; done

step "secret pattern scan"
# Token shapes we must never commit (Slack bot/app/user tokens, AWS access keys, GitHub PATs, private keys).
if grep -rnE --exclude-dir=.git --exclude=lint.sh \
     -e 'xox[abpr]-[0-9A-Za-z-]{10,}' -e 'xapp-[0-9A-Za-z-]{10,}' -e 'AKIA[0-9A-Z]{16}' \
     -e 'gh[pousr]_[0-9A-Za-z]{30,}' -e 'BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY' . ; then
  echo "possible secret committed"; status=1
else
  echo ok
fi

step "no-telemetry guard"
# Kerux ships no analytics, crash reporting or phone-home. Any SDK/endpoint of that kind in code or config fails CI;
# PRIVACY.md and the Hermes profile are the only places allowed to *name* telemetry (to say it is off).
if grep -rnE --exclude-dir=.git --exclude=lint.sh --exclude=PRIVACY.md --exclude-dir=docs \
     -e 'posthog|sentry\.io|mixpanel|segment\.(io|com)|amplitude|googletagmanager|google-analytics|datadoghq|telemetry\.nousresearch' \
     -e 'telemetry.*(enabled|send).*true' . ; then
  echo "telemetry/analytics reference found — Kerux must not ship any"; status=1
else
  echo ok
fi

exit "$status"
