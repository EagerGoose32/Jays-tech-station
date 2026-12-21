#!/usr/bin/env bash
# Removes Wi-Fi Hub and wakes every Wi-Fi card back up so you're not left offline.
set -uo pipefail
pkill -f "wifi-hub --watch" 2>/dev/null
for d in /sys/class/net/*; do
  [[ -e "$d/wireless" || -e "$d/phy80211" ]] && nmcli device set "$(basename "$d")" managed yes 2>/dev/null
done
rm -rf "$HOME/.local/share/wifi-hub" "$HOME/.config/wifi-hub" "$HOME/.cache/wifi-hub"
rm -f "$HOME/.local/bin/wifi-hub" "$HOME/.local/share/applications/wifi-hub.desktop" \
      "$HOME/.config/autostart/wifi-hub-watch.desktop"
echo "🧹 Wi-Fi Hub removed. Both adapters are back under NetworkManager's control."
