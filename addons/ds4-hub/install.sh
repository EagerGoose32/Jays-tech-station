#!/usr/bin/env bash
# DS4 Hub setup. Safe to run again any time: your settings and sounds are kept.
#   ./install.sh             install or update
#   ./install.sh --remove    uninstall (asks nothing, leaves your settings alone)
set -euo pipefail
SRC="$(cd "$(dirname "$0")" && pwd)/ds4hub"
APP="$HOME/.local/share/ds4-hub/app"
UNIT="$HOME/.config/systemd/user/ds4-hub.service"
MENU="$HOME/.local/share/applications/ds4hub.desktop"
LOGIN="$HOME/.config/autostart/ds4hub.desktop"
RULES=/etc/udev/rules.d/70-ds4-hub.rules

if [ "$(id -u)" = 0 ]; then
  echo "Run this as yourself, without sudo. It asks for your password if it needs it."; exit 1
fi

close_window() { pkill -u "$(id -u)" -f '^/usr/bin/python3 .*/hub\.py( --tray)?$' 2>/dev/null || true; }

if [ "${1:-}" = "--remove" ]; then
  systemctl --user disable --now ds4-hub.service 2>/dev/null || true
  close_window
  rm -f "$UNIT" "$MENU" "$LOGIN"
  rm -rf "$APP"
  systemctl --user daemon-reload
  if [ -f "$RULES" ]; then sudo rm -f "$RULES"; fi
  echo "DS4 Hub is removed. Your settings and sounds are still here, delete them if you're done with them:"
  echo "  ~/.config/ds4-hub  ~/.local/share/ds4-hub"
  exit 0
elif [ $# -gt 0 ]; then
  echo "I only know --remove"; exit 1
fi

echo "1/4  Checking what's installed"
missing() {
  local pair
  for pair in ffmpeg:ffmpeg sox:sox sbcenc:sbc-tools espeak-ng:espeak-ng gcc:gcc xdotool:xdotool \
              notify-send:libnotify-bin paplay:pulseaudio-utils pactl:pulseaudio-utils aplay:alsa-utils bluetoothctl:bluez; do
    command -v "${pair%%:*}" >/dev/null || echo "${pair##*:}"
  done
  [ -e /usr/include/stdio.h ] || echo libc6-dev
  /usr/bin/python3 - >/dev/null 2>&1 <<'PY' || printf '%s\n' python3-gi python3-gi-cairo gir1.2-gtk-3.0
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk
gi.require_foreign("cairo")
PY
}
mapfile -t NEED < <(missing | sort -u)
if [ ${#NEED[@]} -gt 0 ]; then
  if ! command -v apt-get >/dev/null; then
    echo "     Please install these first (names are from Debian/Ubuntu, yours may differ):"
    echo "     ${NEED[*]}"; exit 1
  fi
  echo "     Installing: ${NEED[*]}"
  sudo apt-get install -y "${NEED[@]}" || true
  mapfile -t NEED < <(missing | sort -u)
  if [ ${#NEED[@]} -gt 0 ]; then
    echo "Still missing: ${NEED[*]}. Have a look at what apt said above."
    echo "If apt says they're already installed, /usr/bin/python3 isn't the version your system came with."
    exit 1
  fi
fi

echo "2/4  Letting you use the controller without root"
if grep -qsiE '054C.*(05C4|09CC)' /etc/udev/rules.d/*.rules /usr/lib/udev/rules.d/*.rules /lib/udev/rules.d/*.rules; then
  echo "     Already set up"
else
  sudo install -m 644 "$SRC/70-ds4-hub.rules" "$RULES"
  sudo udevadm control --reload-rules
  sudo udevadm trigger --subsystem-match=hidraw
  echo "     Done. If your pad is on, turn it off and on again"
fi

echo "3/4  Installing"
gcc -O2 -Wall -o "$SRC/ds4speak" "$SRC/ds4speak.c"
"$SRC/ds4speak" --selftest >/dev/null
close_window
mkdir -p "$APP" "$(dirname "$UNIT")" "$(dirname "$MENU")" "$(dirname "$LOGIN")"
install -m 755 "$SRC/ds4speak" "$SRC/hub.py" "$SRC/hubd.py" "$APP/"
install -m 644 "$SRC/hubcore.py" "$SRC/desk.py" "$SRC/amx.py" "$SRC/default-config.json" "$SRC/default-lines.txt" "$APP/"

echo "4/4  Starting it"
cat > "$UNIT" <<SERVICE
[Unit]
Description=DS4 Hub engine

[Service]
ExecStart=/usr/bin/python3 "$APP/hubd.py"
Restart=always
RestartSec=3
KillMode=process

[Install]
WantedBy=default.target
SERVICE
cat > "$MENU" <<DESK
[Desktop Entry]
Type=Application
Name=DS4 Hub
Comment=Sounds, lights, keybinds and mouse control for the DualShock 4
Exec=/usr/bin/python3 "$APP/hub.py"
Icon=input-gaming
Categories=Settings;HardwareSettings;
Keywords=controller;ps4;dualshock;gamepad;soundboard;
DESK
# same thing again for login, but starting quietly in the tray
sed 's|hub.py"$|hub.py" --tray|' "$MENU" > "$LOGIN"
systemctl --user daemon-reload
systemctl --user enable ds4-hub.service >/dev/null 2>&1
systemctl --user restart ds4-hub.service
sleep 1.5
echo "     Engine: $(systemctl --user is-active ds4-hub.service || true)"
if [ "${XDG_SESSION_TYPE:-}" = wayland ]; then
  echo "     Heads up: you're on Wayland, so mouse control and key presses won't work everywhere. X11 is fine."
fi
setsid -f /usr/bin/python3 "$APP/hub.py" >/dev/null 2>&1 || true
echo "Done. DS4 Hub is in your app menu, and in the tray when you log in."
