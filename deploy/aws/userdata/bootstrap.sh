#!/usr/bin/env bash
# Kerux EC2 bootstrap — runs as root from cloud-init user-data (see deploy/aws/cloudformation/kerux-ec2.yaml).
# Idempotent: safe to re-run with `sudo /usr/local/sbin/kerux-bootstrap` after fixing a step.
#
# Inputs (environment, exported by user-data):
#   KERUX_STACK KERUX_REGION KERUX_REPO KERUX_VERSION KERUX_MODEL_PROVIDER KERUX_BEDROCK_MODEL_ID
#   KERUX_BACKUP_BUCKET KERUX_LOG_GROUP
set -euo pipefail

: "${KERUX_STACK:?KERUX_STACK is required}"
: "${KERUX_REGION:?KERUX_REGION is required}"
KERUX_REPO="${KERUX_REPO:-fzmhd1/kerux}"
KERUX_VERSION="${KERUX_VERSION:-main}"
KERUX_MODEL_PROVIDER="${KERUX_MODEL_PROVIDER:-bedrock}"
KERUX_BEDROCK_MODEL_ID="${KERUX_BEDROCK_MODEL_ID:-us.anthropic.claude-sonnet-4-6}"
KERUX_BACKUP_BUCKET="${KERUX_BACKUP_BUCKET:-}"
KERUX_LOG_GROUP="${KERUX_LOG_GROUP:-/kerux/$KERUX_STACK}"

SERVICE_USER=kerux
SERVICE_HOME=/home/$SERVICE_USER
HERMES_HOME=$SERVICE_HOME/.hermes
GATEWAY_UNIT="hermes-gateway"   # the engine's own systemd unit; kerux wraps it (kerux start|stop|restart|status|logs)
HERMES_BIN=$SERVICE_HOME/.local/bin/hermes
KERUX_DIR=/opt/kerux
STATE_DIR=/etc/kerux

log() { printf '[kerux-bootstrap] %s\n' "$*"; }
as_kerux() { sudo -u "$SERVICE_USER" -H env PATH="$SERVICE_HOME/.local/bin:/usr/local/bin:/usr/bin:/bin" AWS_REGION="$KERUX_REGION" "$@"; }

install_packages() {
  log "installing OS packages"
  dnf install -y -q git tar gzip jq libatomic amazon-cloudwatch-agent
  command -v aws >/dev/null 2>&1 || dnf install -y -q awscli-2
}

create_user() {
  if ! id "$SERVICE_USER" >/dev/null 2>&1; then
    log "creating service user $SERVICE_USER"
    useradd -m -s /bin/bash "$SERVICE_USER"
  fi
  loginctl enable-linger "$SERVICE_USER" >/dev/null 2>&1 || true
  mkdir -p "$STATE_DIR"
  cat > "$STATE_DIR/stack.env" <<EOF
KERUX_STACK=$KERUX_STACK
KERUX_REGION=$KERUX_REGION
KERUX_BACKUP_BUCKET=$KERUX_BACKUP_BUCKET
KERUX_LOG_GROUP=$KERUX_LOG_GROUP
KERUX_MODEL_PROVIDER=$KERUX_MODEL_PROVIDER
EOF
  chmod 0644 "$STATE_DIR/stack.env"
}

fetch_kerux() {
  if [[ -d "$KERUX_DIR/.git" ]]; then
    log "updating Kerux checkout ($KERUX_VERSION)"
    git -C "$KERUX_DIR" fetch -q --tags origin
    git -C "$KERUX_DIR" checkout -q "$KERUX_VERSION"
    git -C "$KERUX_DIR" symbolic-ref -q HEAD >/dev/null && git -C "$KERUX_DIR" pull -q --ff-only
  else
    log "cloning Kerux ($KERUX_VERSION) into $KERUX_DIR"
    git clone -q --depth 1 --branch "$KERUX_VERSION" "https://github.com/$KERUX_REPO" "$KERUX_DIR"
  fi
  chown -R "$SERVICE_USER:$SERVICE_USER" "$KERUX_DIR"
  chmod +x "$KERUX_DIR/bin/kerux" "$KERUX_DIR/install.sh"
  ln -sf "$KERUX_DIR/bin/kerux" /usr/local/bin/kerux
}

install_hermes() {
  log "installing Hermes Agent as $SERVICE_USER (Kerux installer, non-interactive)"
  # install.sh reuses the /opt/kerux checkout when KERUX_HOME points at it.
  as_kerux env KERUX_HOME="$KERUX_DIR" KERUX_VERSION="$KERUX_VERSION" bash "$KERUX_DIR/install.sh"
  [[ -x "$HERMES_BIN" ]] || { log "hermes launcher not found at $HERMES_BIN"; exit 1; }
}

render_secrets() {
  log "rendering ~/.hermes/.env from Secrets Manager (kerux/$KERUX_STACK/*)"
  as_kerux kerux secrets sync --prefix "kerux/$KERUX_STACK" --region "$KERUX_REGION"
  if ! grep -qE '^SLACK_BOT_TOKEN=.+' "$HERMES_HOME/.env" 2>/dev/null; then
    log "NOTE: Slack tokens are not set yet. Fill the secret kerux/$KERUX_STACK/slack, then run:"
    log "      sudo -u kerux kerux secrets sync --prefix kerux/$KERUX_STACK --region $KERUX_REGION && sudo kerux restart"
  fi
}

apply_profile() {
  log "applying Kerux profile"
  as_kerux kerux apply-profile
}

configure_model() {
  local overlay
  overlay="$(mktemp)"
  case "$KERUX_MODEL_PROVIDER" in
    bedrock)
      log "enabling Bedrock provider (instance role) with model $KERUX_BEDROCK_MODEL_ID"
      # Per hermesagent.com/docs/guides/aws-bedrock: install the bedrock extra inside the PM-prepared checkout.
      as_kerux bash -c 'cd ~/.hermes/hermes-agent && source ./activate && python -c "import pm; pm.sync_venv([\"bedrock\"], explicit=True)"'
      cat > "$overlay" <<EOF
model:
  provider: bedrock
  default: $KERUX_BEDROCK_MODEL_ID
bedrock:
  region: $KERUX_REGION
EOF
      ;;
    anthropic|openai)
      log "provider $KERUX_MODEL_PROVIDER: API key comes from the provider secret; selecting provider"
      # Provider/model key names to be confirmed against `kerux model` output in the Phase 3 test deploy.
      cat > "$overlay" <<EOF
model:
  provider: $KERUX_MODEL_PROVIDER
EOF
      ;;
    *) log "unknown provider $KERUX_MODEL_PROVIDER"; exit 1 ;;
  esac
  chown "$SERVICE_USER" "$overlay"
  as_kerux bash -c "\"\$(ls -d ~/.hermes/hermes-agent/venv/bin/python ~/.hermes/hermes-agent/.venv/bin/python 2>/dev/null | head -n1 || echo python3)\" $KERUX_DIR/lib/merge_config.py ~/.hermes/config.yaml $overlay"
  rm -f "$overlay"
}

install_service() {
  log "installing the gateway as a boot-time system service running as $SERVICE_USER"
  "$HERMES_BIN" gateway install --system --run-as-user "$SERVICE_USER" --no-start-now 2>/dev/null \
    || "$HERMES_BIN" gateway install --system --run-as-user "$SERVICE_USER"
  mkdir -p "/etc/systemd/system/$GATEWAY_UNIT.service.d"
  cat > "/etc/systemd/system/$GATEWAY_UNIT.service.d/kerux.conf" <<'EOF'
# Kerux resource guardrails: bound the gateway and its child processes (MCP servers, tools)
[Service]
Restart=always
RestartSec=5
MemoryMax=3G
TasksMax=512
OOMPolicy=continue
NoNewPrivileges=true
EOF
  systemctl daemon-reload
  systemctl enable --now "$GATEWAY_UNIT.service" || true
}

install_timers() {
  log "installing heartbeat and backup timers"
  cat > /etc/systemd/system/kerux-heartbeat.service <<EOF
[Unit]
Description=Kerux gateway heartbeat metric
[Service]
Type=oneshot
User=$SERVICE_USER
Environment=AWS_REGION=$KERUX_REGION
ExecStart=/usr/local/bin/kerux heartbeat --stack $KERUX_STACK --region $KERUX_REGION
EOF
  cat > /etc/systemd/system/kerux-heartbeat.timer <<'EOF'
[Unit]
Description=Run the Kerux heartbeat every minute
[Timer]
OnBootSec=2min
OnUnitActiveSec=1min
AccuracySec=10s
[Install]
WantedBy=timers.target
EOF
  cat > /etc/systemd/system/kerux-backup.service <<EOF
[Unit]
Description=Kerux nightly backup to S3
[Service]
Type=oneshot
User=$SERVICE_USER
Environment=AWS_REGION=$KERUX_REGION
ExecStart=/usr/local/bin/kerux backup s3://$KERUX_BACKUP_BUCKET/backups
EOF
  cat > /etc/systemd/system/kerux-backup.timer <<'EOF'
[Unit]
Description=Run the Kerux backup nightly
[Timer]
OnCalendar=*-*-* 03:15:00 UTC
RandomizedDelaySec=15min
Persistent=true
[Install]
WantedBy=timers.target
EOF
  systemctl daemon-reload
  systemctl enable --now kerux-heartbeat.timer
  [[ -n "$KERUX_BACKUP_BUCKET" ]] && systemctl enable --now kerux-backup.timer
  return 0
}

configure_cloudwatch_agent() {
  log "configuring CloudWatch agent → $KERUX_LOG_GROUP"
  mkdir -p /opt/aws/amazon-cloudwatch-agent/etc
  cat > /opt/aws/amazon-cloudwatch-agent/etc/amazon-cloudwatch-agent.json <<EOF
{
  "agent": { "run_as_user": "root" },
  "logs": {
    "logs_collected": {
      "files": {
        "collect_list": [
          { "file_path": "/var/log/kerux-bootstrap.log", "log_group_name": "$KERUX_LOG_GROUP", "log_stream_name": "{instance_id}/bootstrap", "timezone": "UTC" },
          { "file_path": "$HERMES_HOME/logs/**.log", "log_group_name": "$KERUX_LOG_GROUP", "log_stream_name": "{instance_id}/hermes", "timezone": "UTC" }
        ]
      }
    }
  }
}
EOF
  /opt/aws/amazon-cloudwatch-agent/bin/amazon-cloudwatch-agent-ctl -a fetch-config -m ec2 -s \
    -c file:/opt/aws/amazon-cloudwatch-agent/etc/amazon-cloudwatch-agent.json >/dev/null
}

main() {
  install_packages
  create_user
  fetch_kerux
  install_hermes
  render_secrets
  apply_profile
  configure_model
  install_service
  install_timers
  configure_cloudwatch_agent
  log "bootstrap complete. Verify with: sudo -u kerux kerux doctor"
}

main "$@"
