#!/data/data/ai.antigem/files/usr/bin/bash
# Starts Aisha Studio (and its supervisor) if it is not already up.
set -u
export PATH="/data/data/ai.antigem/files/usr/bin:/system/bin:/system/xbin:${PATH:-}"
DIR="$(cd "$(dirname "$0")" && pwd)"
"$DIR/watchdog.sh"
"$DIR/status.sh"
