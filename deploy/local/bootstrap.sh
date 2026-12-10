#!/usr/bin/env bash
# Kerux home-box bootstrap — option C: an always-on Linux machine you own (mini PC, NUC, Raspberry Pi 5, spare
# laptop, VM on a NAS). The bare-metal twin of deploy/aws/userdata/bootstrap.sh without any AWS dependency.
#
#   sudo KERUX_DATA_DIR=/srv/kerux/hermes KERUX_BACKUP_DIR=/mnt/backup/kerux bash deploy/local/bootstrap.sh
#
# Inputs (environment, all optional):
#   KERUX_DATA_DIR      put every byte of state on a chosen disk (fs checks run; ext4/xfs/btrfs on LUKS recommended)
#   KERUX_BACKUP_DIR    local or NAS directory for the nightly backup (another disk than the data dir)
#   KERUX_BACKUP_AT     HH:MM for the nightly backup (default 03:15)
#   KERUX_SERVICE_USER  service account (default kerux)
#   KERUX_REPO / KERUX_VERSION   where to fetch Kerux from (default fzmhd1/kerux @ main)
#   KERUX_SLACK_TOKENS  path to the tokens.json produced on your laptop by `kerux slack-bootstrap --out`;
#                       imported into the service user's .env and then shredded
#
# Idempotent: re-run after fixing anything. Log: /var/log/kerux-bootstrap.log
set -euo pipefail

SERVICE_USER="${KERUX_SERVICE_USER:-kerux}"
KERUX_REPO="${KERUX_REPO:-fzmhd1/kerux}"
KERUX_VERSION="${KERUX_VERSION:-main}"
KERUX_DATA_DIR="${KERUX_DATA_DIR:-}"
KERUX_BACKUP_DIR="${KERUX_BACKUP_DIR:-}"
KERUX_BACKUP_AT="${KERUX_BACKUP_AT:-03:15}"
KERUX_SLACK_TOKENS="${KERUX_SLACK_TOKENS:-}"
KERUX_DIR=/opt/kerux
LOG=/var/log/kerux-bootstrap.log

[[ "$(id -u)" -eq 0 ]] || { echo "run as root: sudo bash $0" >&2; exit 1; }
exec > >(tee -a "$LOG") 2>&1
log() { printf '[kerux-bootstrap] %s\n' "$*"; }

SERVICE_HOME="$(getent passwd "$SERVICE_USER" 2>/dev/null | cut -d: -f6 || true)"
SERVICE_HOME="${SERVICE_HOME:-/home/$SERVICE_USER}"
HERMES_HOME_TARGET="${KERUX_DATA_DIR:-$SERVICE_HOME/.hermes}"
GATEWAY_UNIT="hermes-gateway"   # the engine's own systemd unit; kerux wraps it (kerux start|stop|restart|status|logs)
as_user() { sudo -u "$SERVICE_USER" -H env PATH="$SERVICE_HOME/.local/bin:/usr/local/bin:/usr/bin:/bin" HERMES_HOME="$HERMES_HOME_TARGET" KERUX_HOME="$KERUX_DIR" "$@"; }

install_packages() {
  log "installing OS packages"
  if command -v apt-get >/dev/null 2>&1; then
    export DEBIAN_FRONTEND=noninteractive
    apt-get update -qq
    apt-get install -y -qq git curl tar gzip jq ca-certificates libatomic1 python3 >/dev/null
  elif command -v dnf >/dev/null 2>&1; then
    dnf install -y -q git curl tar gzip jq ca-certificates libatomic python3
  elif command -v pacman >/dev/null 2>&1; then
    pacman -Sy --noconfirm --needed git curl tar gzip jq ca-certificates python >/dev/null
  else
    log "unknown package manager — install git curl tar gzip jq libatomic python3 yourself"; exit 1
  fi
}

create_user() {
  if ! id "$SERVICE_USER" >/dev/null 2>&1; then
    log "creating service user $SERVICE_USER"
    useradd -m -s /bin/bash "$SERVICE_USER"
  fi
  SERVICE_HOME="$(getent passwd "$SERVICE_USER" | cut -d: -f6)"
  loginctl enable-linger "$SERVICE_USER" >/dev/null 2>&1 || true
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

prepare_data_dir() {
  [[ -n "$KERUX_DATA_DIR" ]] || return 0
  log "data dir: $KERUX_DATA_DIR (filesystem checks run as $SERVICE_USER)"
  local parent; parent="$(dirname "$KERUX_DATA_DIR")"
  [[ -d "$parent" ]] || { log "$parent does not exist — mount the data disk there first (/etc/fstab with nofail)"; exit 1; }
  mkdir -p "$KERUX_DATA_DIR"
  chown "$SERVICE_USER:$SERVICE_USER" "$KERUX_DATA_DIR"
  chmod 700 "$KERUX_DATA_DIR"
  # Before Hermes exists, kerux's python helper falls back to the system python3 (stdlib only).
  as_user kerux data-dir set "$KERUX_DATA_DIR"
}

install_hermes() {
  log "installing Hermes Agent as $SERVICE_USER into $HERMES_HOME_TARGET (non-interactive)"
  as_user env KERUX_VERSION="$KERUX_VERSION" bash "$KERUX_DIR/install.sh"
  [[ -x "$SERVICE_HOME/.local/bin/hermes" ]] || { log "hermes launcher not found at $SERVICE_HOME/.local/bin/hermes"; exit 1; }
}

apply_profile() {
  log "applying the Kerux profile"
  as_user kerux apply-profile
}

import_slack_tokens() {
  [[ -n "$KERUX_SLACK_TOKENS" ]] || return 0
  [[ -f "$KERUX_SLACK_TOKENS" ]] || { log "KERUX_SLACK_TOKENS=$KERUX_SLACK_TOKENS not found"; exit 1; }
  log "importing Slack tokens from $KERUX_SLACK_TOKENS into the service user's .env"
  local envf="$HERMES_HOME_TARGET/.env"
  touch "$envf"; chown "$SERVICE_USER:$SERVICE_USER" "$envf"; chmod 600 "$envf"
  local key val
  for key in SLACK_BOT_TOKEN SLACK_APP_TOKEN SLACK_ALLOWED_USERS KERUX_SLACK_APP_ID KERUX_SLACK_TEAM_ID; do
    val="$(jq -r --arg k "$key" '.[$k] // empty' "$KERUX_SLACK_TOKENS")"
    [[ -n "$val" ]] || continue
    grep -v -E "^${key}=" "$envf" > "$envf.tmp" || true
    printf '%s=%s\n' "$key" "$val" >> "$envf.tmp"
    install -m 600 -o "$SERVICE_USER" -g "$SERVICE_USER" "$envf.tmp" "$envf"; rm -f "$envf.tmp"
  done
  shred -u "$KERUX_SLACK_TOKENS" 2>/dev/null || rm -f "$KERUX_SLACK_TOKENS"
  log "tokens imported; source file removed"
}

install_service() {
  log "installing the gateway as a boot-time system service running as $SERVICE_USER"
  local hermes="$SERVICE_HOME/.local/bin/hermes"
  HERMES_HOME="$HERMES_HOME_TARGET" "$hermes" gateway install --system --run-as-user "$SERVICE_USER" --no-start-now 2>/dev/null \
    || HERMES_HOME="$HERMES_HOME_TARGET" "$hermes" gateway install --system --run-as-user "$SERVICE_USER"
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
  if [[ -n "$KERUX_DATA_DIR" ]]; then
    # Do not start before the data disk is mounted; stop if it goes away (systemd mount unit name from the path).
    local mnt_unit; mnt_unit="$(systemd-escape -p --suffix=mount "$(df -P "$KERUX_DATA_DIR" | awk 'NR==2 {print $NF}')")"
    if [[ "$mnt_unit" != "-.mount" ]]; then
      printf '[Unit]\nRequiresMountsFor=%s\nBindsTo=%s\nAfter=%s\n' "$KERUX_DATA_DIR" "$mnt_unit" "$mnt_unit" > "/etc/systemd/system/$GATEWAY_UNIT.service.d/kerux-datadir.conf"
      log "gateway bound to the data disk mount unit $mnt_unit (RequiresMountsFor + BindsTo)"
    fi
  fi
  systemctl daemon-reload
  if grep -qE '^SLACK_BOT_TOKEN=.+' "$HERMES_HOME_TARGET/.env" 2>/dev/null; then
    systemctl enable --now "$GATEWAY_UNIT.service"
  else
    systemctl enable "$GATEWAY_UNIT.service"
    log "Slack tokens not present yet — the service is enabled but not started."
  fi
}

install_watchdog_and_backup() {
  log "installing the watchdog (system timer, every 2 minutes)"
  KERUX_RUN_AS_USER="$SERVICE_USER" HERMES_HOME="$HERMES_HOME_TARGET" KERUX_STATE_DIR="$SERVICE_HOME/.kerux" HOME="$SERVICE_HOME" \
    kerux watchdog install --system
  chown -R "$SERVICE_USER:$SERVICE_USER" "$SERVICE_HOME/.kerux"
  if [[ -n "$KERUX_BACKUP_DIR" ]]; then
    mkdir -p "$KERUX_BACKUP_DIR"; chown "$SERVICE_USER:$SERVICE_USER" "$KERUX_BACKUP_DIR"; chmod 700 "$KERUX_BACKUP_DIR"
    log "installing the nightly backup → $KERUX_BACKUP_DIR at $KERUX_BACKUP_AT"
    KERUX_RUN_AS_USER="$SERVICE_USER" HERMES_HOME="$HERMES_HOME_TARGET" KERUX_STATE_DIR="$SERVICE_HOME/.kerux" HOME="$SERVICE_HOME" \
      kerux backup install --to "$KERUX_BACKUP_DIR" --at "$KERUX_BACKUP_AT" --system
  fi
}

summary() {
  cat <<EOF

Kerux home-box bootstrap finished.
  service user   $SERVICE_USER      data dir  $HERMES_HOME_TARGET
  gateway        kerux status      logs: kerux logs -f
  watchdog       systemctl list-timers kerux-watchdog  state: $SERVICE_HOME/.kerux/watchdog.json
  backups        ${KERUX_BACKUP_DIR:-not configured (kerux backup install --to <dir> --system)}

Remaining human steps:
  1. Slack tokens (if not imported): on your laptop  kerux slack-bootstrap --out tokens.json , copy it here and re-run
     with KERUX_SLACK_TOKENS=/path/tokens.json  — or as $SERVICE_USER:  kerux init --manual
  2. Model provider:  sudo -u $SERVICE_USER -H env HERMES_HOME=$HERMES_HOME_TARGET kerux model
  3. Start / check:   sudo kerux restart && sudo -u $SERVICE_USER -H env HERMES_HOME=$HERMES_HOME_TARGET kerux doctor
EOF
}

install_packages
create_user
fetch_kerux
prepare_data_dir
install_hermes
apply_profile
import_slack_tokens
install_service
install_watchdog_and_backup
summary
