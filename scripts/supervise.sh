#!/data/data/ai.antigem/files/usr/bin/bash
# Keeps Aisha Studio running: starts the server, and starts it again whenever it stops.
# Started by scripts/watchdog.sh (or by hand). Stop with scripts/stop.sh.
set -u
export PATH="/data/data/ai.antigem/files/usr/bin:/system/bin:/system/xbin:${PATH:-}"

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
LOGDIR="$ROOT/../.logs"
mkdir -p "$LOGDIR"

SRVLOG="$LOGDIR/aisha-server.log"
SUPLOG="$LOGDIR/supervisor.log"
PIDFILE="$LOGDIR/aisha.pid"
SUPPID="$LOGDIR/supervisor.pid"

log() { printf '%s %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*" >> "$SUPLOG"; }

echo "$$" > "$SUPPID"
log "supervisor started (pid $$)"

# Ask Android to keep the CPU awake while the server is meant to be live.
if command -v termux-wake-lock >/dev/null 2>&1; then
    termux-wake-lock >/dev/null 2>&1 || true
fi
server_pid=""

cleanup() {
    trap - TERM INT
    if [ -n "$server_pid" ] && kill -0 "$server_pid" 2>/dev/null; then
        kill "$server_pid" 2>/dev/null
        sleep 1
        kill -9 "$server_pid" 2>/dev/null
    fi
    log "supervisor stopped"
    rm -f "$SUPPID"
    exit 0
}
trap cleanup TERM INT

while :; do
    cd "$ROOT" || { log "cannot cd to $ROOT"; exit 1; }

    # Keep the server log from growing without limit (one old copy is enough).
    if [ -f "$SRVLOG" ] && [ "$(wc -c < "$SRVLOG")" -gt 8388608 ]; then
        mv -f "$SRVLOG" "$SRVLOG.1"
    fi

    python3 -m studio.server >> "$SRVLOG" 2>&1 &
    server_pid=$!
    echo "$server_pid" > "$PIDFILE"
    log "server started (pid $server_pid)"

    wait "$server_pid"
    code=$?
    server_pid=""
    log "server exited (code $code); restarting in 3s"
    sleep 3
done
