#!/data/data/ai.antigem/files/usr/bin/bash
# Adds the small start-up hooks that bring Aisha Studio back after a restart.
# Safe to run more than once: it never adds the same line twice.
set -u
export PATH="/data/data/ai.antigem/files/usr/bin:/system/bin:/system/xbin:${PATH:-}"
DIR="$(cd "$(dirname "$0")" && pwd)"

start="if [ -x \"\$HOME/projects/aisha-studio/scripts/watchdog.sh\" ]; then ( \"\$HOME/projects/aisha-studio/scripts/watchdog.sh\" >/dev/null 2>&1 & ); fi"
begin="# >>> aisha-studio keepalive >>>"
end="# <<< aisha-studio keepalive <<<"

for rc in "$HOME/.profile" "$HOME/.bashrc" "$HOME/.zshrc"; do
    [ -f "$rc" ] || continue
    if grep -qF "$begin" "$rc" 2>/dev/null; then
        echo "already hooked: $rc"
        continue
    fi
    {
        printf '\n%s\n' "$begin"
        printf '%s\n' "$start"
        printf '%s\n' "$end"
    } >> "$rc"
    echo "hooked: $rc"
done

# Termux:Boot runs scripts in this folder after the phone starts (only if Termux:Boot is installed).
mkdir -p "$HOME/.termux/boot"
cat > "$HOME/.termux/boot/10-aisha.sh" <<'EOF'
#!/data/data/ai.antigem/files/usr/bin/bash
command -v termux-wake-lock >/dev/null 2>&1 && termux-wake-lock
exec "$HOME/projects/aisha-studio/scripts/start.sh"
EOF
chmod +x "$HOME/.termux/boot/10-aisha.sh"
echo "boot hook: $HOME/.termux/boot/10-aisha.sh"
