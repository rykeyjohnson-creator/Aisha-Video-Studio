#!/data/data/ai.antigem/files/usr/bin/bash
# Shows whether Aisha Studio is up, and what is supervising it.
set -u
export PATH="/data/data/ai.antigem/files/usr/bin:/system/bin:/system/xbin:${PATH:-}"
DIR="$(cd "$(dirname "$0")" && pwd)"
LOGDIR="$DIR/../../.logs"

code="$(curl -s -o /dev/null -w '%{http_code}' --max-time 4 http://127.0.0.1:8765/ 2>/dev/null)"
code="${code:-000}"
echo "URL:        http://127.0.0.1:8765/app"
echo "HTTP:       $code"
echo "server pid: $(cat "$LOGDIR/aisha.pid" 2>/dev/null || echo none)"
echo "supervisor: $(cat "$LOGDIR/supervisor.pid" 2>/dev/null || echo none)"
if [ "$code" = "200" ]; then
    echo "status:     up"
else
    echo "status:     DOWN - run scripts/start.sh"
fi
