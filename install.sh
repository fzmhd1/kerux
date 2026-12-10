#!/usr/bin/env bash
# Kerux installer — installs Hermes Agent (pinned channel) and the `kerux` CLI for the current user.
#
#   curl -fsSL https://raw.githubusercontent.com/fzmhd1/kerux/main/install.sh | bash
#
# Environment overrides:
#   KERUX_REPO=owner/repo      source repository (default fzmhd1/kerux)
#   KERUX_VERSION=<tag|branch> Kerux version to install (default: the latest GitHub release; `main` when none is published)
#   KERUX_HOME=<dir>           Kerux checkout location (default: ~/.kerux)
#   HERMES_HOME=<dir>          Hermes data directory (default: ~/.hermes)
#   KERUX_BIN_DIR=<dir>        where the `kerux` launcher goes (default: ~/.local/bin)
#   KERUX_WITH_BROWSER=1       keep Hermes' browser + computer-use tools (skipped by default on servers)
#   KERUX_ALLOW_ROOT=1         allow running as root (not recommended; create a service user instead)
#
# The script is idempotent: re-running updates the Kerux checkout and leaves an existing Hermes install alone.
set -euo pipefail

KERUX_REPO="${KERUX_REPO:-fzmhd1/kerux}"
latest_release() {  # highest vX.Y.Z tag on the remote (plain git, no API rate limit); empty when offline, private or untagged
  GIT_TERMINAL_PROMPT=0 git ls-remote --tags --refs --sort=-v:refname "https://github.com/$KERUX_REPO" 'v[0-9]*' 2>/dev/null \
    | sed -n 's|.*refs/tags/\(v[0-9][0-9]*\.[0-9][0-9]*\.[0-9][0-9]*\)$|\1|p' | head -n 1
}
if [[ -z "${KERUX_VERSION:-}" ]]; then
  KERUX_VERSION="$(latest_release || true)"
  KERUX_VERSION="${KERUX_VERSION:-main}"
fi
KERUX_HOME="${KERUX_HOME:-$HOME/.kerux}"
HERMES_HOME="${HERMES_HOME:-$HOME/.hermes}"
BIN_DIR="${KERUX_BIN_DIR:-$HOME/.local/bin}"

log()  { printf '\033[1;34m[kerux]\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m[kerux] warning:\033[0m %s\n' "$*" >&2; }
die()  { printf '\033[1;31m[kerux] error:\033[0m %s\n' "$*" >&2; exit 1; }
need() { command -v "$1" >/dev/null 2>&1 || die "missing prerequisite: $1"; }

check_user() {
  if [[ "$(id -u)" -eq 0 && -z "${KERUX_ALLOW_ROOT:-}" ]]; then
    die "Run this as the user that will own the agent, not root. On a server create a service user first (docs/aws-deployment.md) or set KERUX_ALLOW_ROOT=1."
  fi
}

check_prereqs() {
  for c in git curl tar; do need "$c"; done
  if [[ "$(uname -s)" == "Linux" ]] && ! ldconfig -p 2>/dev/null | grep -q 'libatomic\.so\.1'; then
    warn "libatomic.so.1 not found. Hermes' managed Node.js needs it; the Hermes installer will try to install it (may need sudo)."
  fi
}

fetch_kerux() {
  if [[ -d "$KERUX_HOME/.git" ]]; then
    log "Updating Kerux checkout in $KERUX_HOME ($KERUX_VERSION)"
    git -C "$KERUX_HOME" fetch -q --tags origin
    git -C "$KERUX_HOME" checkout -q "$KERUX_VERSION"
    if git -C "$KERUX_HOME" symbolic-ref -q HEAD >/dev/null; then
      git -C "$KERUX_HOME" pull -q --ff-only
    fi
  else
    log "Cloning Kerux ($KERUX_VERSION) into $KERUX_HOME"
    git clone -q --depth 1 --branch "$KERUX_VERSION" "https://github.com/$KERUX_REPO" "$KERUX_HOME"
  fi
  # shellcheck source=kerux.lock disable=SC1091
  source "$KERUX_HOME/kerux.lock"
}

hermes_present() {
  command -v hermes >/dev/null 2>&1 || [[ -x "$HOME/.local/bin/hermes" ]]
}

install_hermes() {
  if hermes_present; then
    log "Hermes Agent already installed — leaving it alone (pin: $HERMES_VERSION; run 'kerux doctor' to compare)."
    return
  fi
  log "Installing Hermes Agent from $HERMES_INSTALL_URL (channel: $HERMES_CHANNEL${HERMES_COMMIT:+, commit $HERMES_COMMIT})"
  local args=(--non-interactive --hermes-home "$HERMES_HOME")
  [[ "$HERMES_CHANNEL" != "stable" ]] && args+=(--channel "$HERMES_CHANNEL")
  [[ -n "${HERMES_COMMIT:-}" ]] && args+=(--commit "$HERMES_COMMIT")
  if [[ -z "${KERUX_WITH_BROWSER:-}" ]]; then
    args+=(--skip-browser --skip-computer-use)
  fi
  curl -fsSL "$HERMES_INSTALL_URL" | bash -s -- "${args[@]}"
}

link_cli() {
  mkdir -p "$BIN_DIR"
  chmod +x "$KERUX_HOME/bin/kerux"
  ln -sf "$KERUX_HOME/bin/kerux" "$BIN_DIR/kerux"
  log "Installed kerux CLI → $BIN_DIR/kerux"
  case ":$PATH:" in
    *":$BIN_DIR:"*) ;;
    *) warn "$BIN_DIR is not on your PATH. Add: export PATH=\"$BIN_DIR:\$PATH\"" ;;
  esac
}

record_versions() {
  mkdir -p "$HERMES_HOME"
  case ":$PATH:" in *":$BIN_DIR:"*) ;; *) export PATH="$PATH:$BIN_DIR" ;; esac
  local v
  v="$(hermes --version 2>/dev/null | head -n 1 || true)"
  {
    echo "HERMES_INSTALLED=\"${v:-unknown}\""
    echo "HERMES_PIN=$HERMES_VERSION"
    echo "KERUX_VERSION=$KERUX_VERSION"
    echo "INSTALLED_AT=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  } > "$HERMES_HOME/kerux-installed.lock"
}

main() {
  check_user
  check_prereqs
  fetch_kerux
  install_hermes
  link_cli
  record_versions
  log "Done. Next step:  kerux init"
}

main "$@"
