#!/usr/bin/env bash
# Removes the Phone Keys receiver. Keeps your config (PIN) unless you pass --all.
set -uo pipefail
"$HOME/.local/bin/phonekeys" stop 2>/dev/null || true
rm -f "$HOME/.local/bin/phonekeys" "$HOME/.local/bin/phonekeys-hotspot" \
      "$HOME/.config/autostart/phone-keys.desktop"
rm -rf "$HOME/.local/share/phone-keys" "$HOME/.cache/phone-keys"
sudo rm -f /etc/udev/rules.d/70-phone-keys-uinput.rules /etc/modules-load.d/phone-keys.conf
sudo udevadm control --reload-rules
[[ "${1:-}" == "--all" ]] && rm -rf "$HOME/.config/phone-keys"
echo "Phone Keys receiver removed. (Packages like adb/xdotool were left installed; the hotspot connection is kept.)"
