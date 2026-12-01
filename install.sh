#!/usr/bin/env bash
# =============================================================================
# install.sh — Install update-all-clis and optionally set up a LaunchAgent
# Usage: ./install.sh [--launchd | --systemd] [--dir <path>]
#
# Options:
#   --launchd        Set up a macOS LaunchAgent (interactive frequency prompt)
#   --dir <path>     Custom install directory (default: ~/update-all-clis)
# =============================================================================

set -eu

INSTALL_DIR="${INSTALL_DIR:-$HOME/update-all-clis}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CONFIG_HOME="${XDG_CONFIG_HOME:-$HOME/.config}"
LOG_DIR="$CONFIG_HOME/update-all-clis/logs"

info() { echo -e "==> $*"; }
warn() { echo -e "!! $*"; }

install_script() {
  info "Installing to $INSTALL_DIR..."
  mkdir -p "$INSTALL_DIR"
  INSTALL_DIR="$(cd "$INSTALL_DIR" && pwd)"
  python3 - "$SCRIPT_DIR" "$INSTALL_DIR" "$CONFIG_HOME/update-all-clis/locks" <<'PY'
import fcntl
import os
import shutil
import sys
import tempfile
from pathlib import Path

source, dest, lock_dir = map(Path, sys.argv[1:])
lock_dir.mkdir(parents=True, exist_ok=True)
with (lock_dir / "run.lock").open("a") as lock:
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        sys.exit("An update is in progress. Run the installer again after it finishes.")
    if not source.samefile(dest):
        helpers = sorted((source / "scripts").glob("*.sh")) + sorted((source / "scripts").glob("update_*.py"))
        files = helpers + [source / name for name in (
            "lib_update_all_clis.py", "tui_update_all_clis.py", "tool_config.json", "update_all_clis.sh",
        )]
        with tempfile.TemporaryDirectory(dir=dest) as tmp:
            staged = Path(tmp)
            for file in files:
                rel = file.relative_to(source)
                (staged / rel.parent).mkdir(exist_ok=True)
                shutil.copy(file, staged / rel)
                if file in helpers or file.suffix == ".sh":
                    (staged / rel).chmod((staged / rel).stat().st_mode | 0o111)
            (dest / "scripts").mkdir(exist_ok=True)
            for file in files:
                rel = file.relative_to(source)
                os.replace(staged / rel, dest / rel)
PY
  info "Installed. Run with: $INSTALL_DIR/update_all_clis.sh"
}

setup_launchd() (
  local user="${USER:-$(whoami)}"
  local domain label target plist_dst
  domain="gui/$(id -u)"
  label="com.${user}.update-all-clis"
  target="$domain/$label"
  plist_dst="$HOME/Library/LaunchAgents/$label.plist"

  local default=1 choice
  [[ ! -f "$plist_dst" ]] || default=keep
  if [[ -t 0 ]]; then
    echo "How often should the updater run?"
    echo "  [1] Daily at 8:00 AM"
    echo "  [2] Every 6 hours"
    echo "  [3] Every 12 hours"
    echo "  [4] Weekly (Sunday at 8:00 AM)"
    echo "  [5] Just install the updater files"
    if [[ "$default" == keep ]]; then echo "  [Enter] Keep the existing schedule"; fi
  fi
  read -r -p "Enter choice [1-5, default $default]: " choice || choice=""
  choice="${choice:-$default}"
  case "$choice" in
    1|2|3|4|keep) ;;
    5) info "Skipping LaunchAgent setup."; return 0 ;;
    *) warn "Unrecognized schedule: $choice" >&2; return 1 ;;
  esac

  mkdir -p "$LOG_DIR" "$(dirname "$plist_dst")"
  local stage
  stage="$(mktemp -d "$(dirname "$plist_dst")/.update-all-clis.XXXXXX")"
  trap 'rm -rf "$stage"' EXIT
  python3 - "$plist_dst" "$stage/new.plist" "$choice" "$label" "$INSTALL_DIR" "$CONFIG_HOME" <<'PY'
import os
import plistlib
import sys
from pathlib import Path

dst, temp, choice, label, install, config_home = sys.argv[1:]
job = {}
if Path(dst).exists():
    with open(dst, "rb") as stream:
        job = plistlib.load(stream)
    if job.get("Label") != label:
        sys.exit(f"Unexpected LaunchAgent label in {dst}")
if choice != "keep":
    job.pop("StartInterval", None)
    job.pop("StartCalendarInterval", None)
    if choice in ("1", "4"):
        calendar = {"Hour": 8, "Minute": 0}
        if choice == "4":
            calendar["Weekday"] = 0
        job["StartCalendarInterval"] = calendar
    else:
        job["StartInterval"] = int({"2": 6, "3": 12}[choice]) * 3600
    job["RunAtLoad"] = choice in ("2", "3")
elif not (job.get("StartInterval") or job.get("StartCalendarInterval")):
    sys.exit("Existing LaunchAgent has no recurring schedule. Select a frequency to install one.")

env = job.setdefault("EnvironmentVariables", {})
env.setdefault("PATH", os.environ["PATH"])
env.setdefault("UPDATE_ALL_CLIS_NO_NOTIFY", "1")
if "XDG_CONFIG_HOME" in os.environ:
    env["XDG_CONFIG_HOME"] = config_home
state = Path(env.get("XDG_CONFIG_HOME", config_home)) / "update-all-clis"
args = job.get("ProgramArguments") or [""]
args[0] = str(Path(install) / "update_all_clis.sh")
job.update(Label=label, ProgramArguments=args)
job.setdefault("KeepAlive", False)
job.setdefault("StandardOutPath", str(state / "logs" / "update-all-clis.log"))
job.setdefault("StandardErrorPath", str(state / "logs" / "update-all-clis.err"))
env.setdefault("UPDATE_ALL_CLIS_SUMMARY_FILE", str(state / "last-run-summary.txt"))
for path in (job["StandardOutPath"], job["StandardErrorPath"], env["UPDATE_ALL_CLIS_SUMMARY_FILE"]):
    if path:
        Path(path).parent.mkdir(parents=True, exist_ok=True)

with open(temp, "wb") as stream:
    plistlib.dump(job, stream)
PY

  local loaded=false
  if launchctl print "$target" > "$stage/service" 2>/dev/null; then
    loaded=true
  fi
  launchctl enable "$target"
  if ! $loaded || ! cmp -s "$stage/new.plist" "$plist_dst"; then
    if $loaded && grep -Eq '^[[:space:]]*pid = [0-9]+' "$stage/service"; then
      warn "LaunchAgent is running. Retry after this run finishes." >&2
      return 1
    fi
    if [[ -f "$plist_dst" ]]; then cp -p "$plist_dst" "$stage/previous.plist"; fi
    mv -f "$stage/new.plist" "$plist_dst"
    if $loaded && ! launchctl bootout "$target"; then
      if [[ -f "$stage/previous.plist" ]]; then mv -f "$stage/previous.plist" "$plist_dst"; else rm -f "$plist_dst"; fi
      return 1
    fi
    if ! launchctl bootstrap "$domain" "$plist_dst"; then
      if [[ -f "$stage/previous.plist" ]]; then
        mv -f "$stage/previous.plist" "$plist_dst"
        if $loaded; then launchctl bootstrap "$domain" "$plist_dst"; fi
      else
        rm -f "$plist_dst"
      fi
      return 1
    fi
  fi
  launchctl print "$target" > /dev/null
  info "LaunchAgent installed and loaded."
  info "  Inspect: launchctl print $target"
)

# Systemd splits Environment and ExecStart on whitespace and expands % specifiers.
unit_quote() {
  local value="$1"
  value="${value//\\/\\\\}"
  value="${value//\"/\\\"}"
  printf '"%s"' "${value//%/%%}"
}

setup_systemd() {
  local script_path="$INSTALL_DIR/update_all_clis.sh"
  local unit_dir="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
  local service_file="$unit_dir/update-all-clis.service"
  local timer_file="$unit_dir/update-all-clis.timer"

  mkdir -p "$LOG_DIR"
  mkdir -p "$unit_dir"

  cat > "$service_file" << EOF
[Unit]
Description=update-all-clis — update installed CLIs and package managers

[Service]
Type=oneshot
Environment=UPDATE_ALL_CLIS_NO_NOTIFY=1
Environment=$(unit_quote "PATH=$PATH")
Environment=$(unit_quote "XDG_CONFIG_HOME=$CONFIG_HOME")
Environment=$(unit_quote "UPDATE_ALL_CLIS_SUMMARY_FILE=$CONFIG_HOME/update-all-clis/last-run-summary.txt")
ExecStart=$(unit_quote "$script_path")
StandardOutput=append:${LOG_DIR//%/%%}/update-all-clis.log
StandardError=append:${LOG_DIR//%/%%}/update-all-clis.err

[Install]
WantedBy=default.target
EOF

  cat > "$timer_file" << EOF
[Unit]
Description=Daily update-all-clis run at 8:00 AM

[Timer]
OnCalendar=*-*-* 08:00:00
Persistent=true

[Install]
WantedBy=timers.target
EOF

  if command -v systemctl >/dev/null 2>&1; then
    systemctl --user daemon-reload
    systemctl --user enable --now update-all-clis.timer
    systemctl --user is-enabled --quiet update-all-clis.timer
    systemctl --user is-active --quiet update-all-clis.timer
    info "systemd user timer installed (daily 8:00 AM)."
    info "  systemctl --user status update-all-clis.timer"
    info "  journalctl --user -u update-all-clis.service"
  else
    warn "systemctl not found — unit files written to $unit_dir"
    warn "Enable with: systemctl --user enable --now update-all-clis.timer"
    return 1
  fi
}

usage() {
  echo "Usage: $0 [--launchd] [--systemd] [--dir <path>]"
  echo ""
  echo "  --launchd    Set up a macOS LaunchAgent (interactive)"
  echo "  --systemd    Set up a Linux systemd user timer (daily 8:00 AM)"
  echo "  --dir <path> Install to a custom directory"
  exit 1
}

main() {
  local do_launchd=false
  local do_systemd=false

  while [[ $# -gt 0 ]]; do
    case "$1" in
      --launchd|-l) do_launchd=true; shift ;;
      --systemd|-s) do_systemd=true; shift ;;
      --dir) INSTALL_DIR="$2"; shift 2 ;;
      --help|-h) usage ;;
      *)
        echo "Unknown option: $1" >&2
        usage
        ;;
    esac
  done

  install_script

  if $do_launchd; then
    if [[ "$(uname)" != "Darwin" ]]; then
      warn "LaunchAgent requires macOS." >&2
      return 1
    else
      setup_launchd
    fi
  fi

  if $do_systemd; then
    if [[ "$(uname)" != "Linux" ]]; then
      warn "systemd timer requires Linux." >&2
      return 1
    else
      setup_systemd
    fi
  fi

  if ! $do_launchd && ! $do_systemd; then
    echo ""
    echo "To schedule automatic runs:"
    echo "  macOS:  ./install.sh --launchd"
    echo "  Linux:  ./install.sh --systemd"
  fi
}

main "$@"
