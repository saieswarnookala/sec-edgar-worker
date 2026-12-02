#!/usr/bin/env bash
# Phone commands (cmd-listen.mjs) as an always-on systemd user service. Safe to re-run.
# Needs in ~/.sentinel-live/config.env:  NTFY_CMD_TOPIC=<new random name>   CMD_CODE=<6+ characters>
set -euo pipefail
cd "$(dirname "$0")"
CFG="$HOME/.sentinel-live/config.env"
grep -q '^NTFY_CMD_TOPIC=.\+' "$CFG" || { echo "Add NTFY_CMD_TOPIC=<new random name> to $CFG first"; exit 1; }
grep -q '^CMD_CODE=.\{6,\}' "$CFG" || { echo "Add CMD_CODE=<6+ characters> to $CFG first"; exit 1; }
node test-live.mjs | tail -1
mkdir -p "$HOME/.config/systemd/user"
cat > "$HOME/.config/systemd/user/dip-cmd.service" <<UNIT
[Unit]
Description=Sentinel dip bot phone commands (ntfy, read-only + halt)
After=network-online.target

[Service]
WorkingDirectory=$PWD
ExecStart=/usr/bin/node cmd-listen.mjs
Restart=always
RestartSec=30

[Install]
WantedBy=default.target
UNIT
systemctl --user daemon-reload
systemctl --user enable dip-cmd.service >/dev/null
systemctl --user restart dip-cmd.service
sleep 3; systemctl --user --no-pager status dip-cmd.service | head -5
echo "Now send '<CMD_CODE> help' to your command topic. Logs: journalctl --user -u dip-cmd -n 20 --no-pager"
