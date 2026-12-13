#!/data/data/ai.antigem/files/usr/bin/bash
# Stops Aisha Studio and its supervisor.
set -u
export PATH="/data/data/ai.antigem/files/usr/bin:/system/bin:/system/xbin:${PATH:-}"
DIR="$(cd "$(dirname "$0")" && pwd)"
LOGDIR="$DIR/../../.logs"

for f in supervisor.pid aisha.pid; do
    p="$(cat "$LOGDIR/$f" 2>/dev/null || true)"
    case "$p" in
        ''|*[!0-9]*) ;;
        *) kill "$p" 2>/dev/null ;;
    esac
done
sleep 2
pkill -f "python3 -m studio.server" 2>/dev/null
pkill -f "scripts/supervise.sh" 2>/dev/null
rm -f "$LOGDIR/supervisor.pid" "$LOGDIR/aisha.pid"

if curl -fsS -o /dev/null --max-time 3 http://127.0.0.1:8765/ 2>/dev/null; then
    echo "still up; run scripts/stop.sh again or kill it by hand"
    exit 1
fi
echo "Aisha Studio is stopped."
