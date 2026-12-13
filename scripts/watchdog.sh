#!/data/data/ai.antigem/files/usr/bin/bash
# One health check for Aisha Studio. Safe to run as often as you like:
# if the server answers it does nothing; if it is down it (re)starts the supervisor.
# scripts/watchdog.sh --install-hooks adds the start-up hooks used after a reboot.
set -u
export PATH="/data/data/ai.antigem/files/usr/bin:/system/bin:/system/xbin:${PATH:-}"

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
LOGDIR="$ROOT/../.logs"
URL="${AISHA_WATCH_URL:-http://127.0.0.1:8765/}"
LOG="$LOGDIR/watchdog.log"
LOCK="$LOGDIR/watchdog.lock"
mkdir -p "$LOGDIR"

log() { printf '%s %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*" >> "$LOG"; }

# Only one check at a time (flock releases itself even if this script is killed).
exec 9> "$LOCK"
flock -n 9 || exit 0

healthy() { curl -fsS -o /dev/null --max-time 4 "$URL" >/dev/null 2>&1; }
supervisor_pid() {
    local p
    p="$(cat "$LOGDIR/supervisor.pid" 2>/dev/null || true)"
    case "$p" in ''|*[!0-9]*) return 1 ;; esac
    kill -0 "$p" 2>/dev/null || return 1
    echo "$p"
}

if healthy; then
    # If the server runs but nobody supervises it, adopt it on the next restart:
    # the watchdog only steps in when it is actually down, so a healthy server is never disturbed.
    if ! supervisor_pid >/dev/null; then
        log "ok (server ${URL} is up; no supervisor yet)"
    fi
    exit 0
fi

log "server is down; checking supervisor"
sup="$(supervisor_pid || true)"
if [ -n "$sup" ]; then
    # The supervisor is alive: give it a moment to finish restarting the server.
    sleep 5
    if healthy; then
        log "ok (supervisor $sup restarted the server)"
        exit 0
    fi
    log "supervisor $sup is alive but the server stayed down; restarting the supervisor"
    kill "$sup" 2>/dev/null
    sleep 1
    kill -9 "$sup" 2>/dev/null
fi

# Clear leftovers from earlier runs so the new server can take the port.
pkill -f "python3 -m studio.server" 2>/dev/null
sleep 1

setsid nohup "$ROOT/scripts/supervise.sh" >> "$LOGDIR/supervisor.log" 2>&1 < /dev/null &
sleep 7

if healthy; then
    log "ok (supervisor started, server up)"
else
    log "FAILED to bring the server up; see $LOGDIR/aisha-server.log"
fi

# Keep this log small too.
if [ -f "$LOG" ] && [ "$(wc -c < "$LOG")" -gt 1048576 ]; then
    tail -n 300 "$LOG" > "$LOG.tmp" && mv -f "$LOG.tmp" "$LOG"
fi
