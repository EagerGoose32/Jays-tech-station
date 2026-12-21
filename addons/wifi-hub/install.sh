#!/usr/bin/env bash
# Wi-Fi Hub installer (Linux Mint / Ubuntu / Debian) — run from this folder:  bash install.sh
set -euo pipefail
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEST="$HOME/.local/share/wifi-hub"
BIN="$HOME/.local/bin"
APPS="$HOME/.local/share/applications"
AUTO="$HOME/.config/autostart"

echo "📡 Installing Wi-Fi Hub…"

missing=()
command -v nmcli >/dev/null       || missing+=(network-manager)
command -v iw >/dev/null          || missing+=(iw)
command -v notify-send >/dev/null || missing+=(libnotify-bin)
python3 -c 'import gi; gi.require_version("Gtk","3.0"); from gi.repository import Gtk' 2>/dev/null \
  || missing+=(python3-gi gir1.2-gtk-3.0)
if ((${#missing[@]})); then
  echo "Installing missing packages: ${missing[*]}"
  sudo apt install -y "${missing[@]}"
fi

mkdir -p "$DEST" "$BIN" "$APPS" "$AUTO"
install -m 644 "$SRC/hubcore.py" "$DEST/hubcore.py"
install -m 755 "$SRC/wifi-hub"   "$DEST/wifi-hub"
ln -sf "$DEST/wifi-hub" "$BIN/wifi-hub"

cat > "$APPS/wifi-hub.desktop" <<DESK
[Desktop Entry]
Type=Application
Name=Wi-Fi Hub
Comment=Swap between a USB Wi-Fi adapter and the built-in Wi-Fi
Exec=$DEST/wifi-hub
Icon=network-wireless
Terminal=false
Categories=Network;System;
Keywords=wifi;usb;wireless;adapter;
DESK

# Watcher at login: on for a fresh install; on reinstall, keep whatever you chose in the app.
if [[ ! -f "$HOME/.config/wifi-hub/config.json" || -f "$AUTO/wifi-hub-watch.desktop" ]]; then
cat > "$AUTO/wifi-hub-watch.desktop" <<DESK
[Desktop Entry]
Type=Application
Name=Wi-Fi Hub watcher
Comment=Keeps you on the USB adapter and falls back to onboard if it's unplugged
Exec=$DEST/wifi-hub --watch
Icon=network-wireless
NoDisplay=true
X-GNOME-Autostart-enabled=true
DESK
fi

# The old "lock onboard off forever" file from earlier would stop the hub swapping back.
OLD=/etc/NetworkManager/conf.d/99-no-onboard-wifi.conf
if [[ -f "$OLD" ]]; then
  echo
  echo "⚠️  Found $OLD — it locks the onboard card off, so the hub can't swap back to it."
  read -rp "Remove it? (Wi-Fi drops for a few seconds) [Y/n] " a
  if [[ "${a:-Y}" =~ ^[Yy]$ ]]; then
    sudo rm "$OLD"
    sudo systemctl restart NetworkManager
    echo "Removed."
  fi
fi

# (re)start the background watcher
pkill -f "wifi-hub --watch" 2>/dev/null || true
if [[ -f "$AUTO/wifi-hub-watch.desktop" ]]; then
  nohup "$DEST/wifi-hub" --watch >/dev/null 2>&1 &
  disown || true
fi

echo
echo "✅ Done. Open 'Wi-Fi Hub' from the menu, or run:  wifi-hub"
echo "   Terminal/keybind swaps:  wifi-hub --use usb   |   wifi-hub --use onboard"
