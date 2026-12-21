#!/usr/bin/env bash
# Phone Keys receiver installer (Linux Mint / Ubuntu / Debian).
# Run from this folder:  bash install.sh
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
DEST="$HOME/.local/share/phone-keys"
BIN="$HOME/.local/bin"

say() { printf '\n\033[1;31m▶\033[0m %s\n' "$*"; }

if [[ $EUID -eq 0 ]]; then
  echo "Run this as yourself, not with sudo (it asks for sudo when it needs it)."; exit 1
fi

say "Installing packages (evdev, D-Bus/GLib bindings, xdotool, adb, notify-send)"
sudo apt-get update -qq || true
# apt can return an error because of some OTHER broken package (e.g. an old
# virtualbox-dkms that won't build). Don't stop for that, just check what we need.
if ! sudo apt-get install -y python3-evdev python3-dbus python3-gi xdotool adb libnotify-bin iproute2; then
  echo "   (apt reported an error, probably from another package. Checking what we need…)"
fi
if ! python3 -c "import evdev, dbus, gi" 2>/dev/null; then
  echo "Missing Python modules (python3-evdev / python3-dbus / python3-gi). Fix apt first, then rerun."; exit 1
fi
for c in ip; do command -v "$c" >/dev/null || { echo "Missing '$c'. Fix apt first, then rerun."; exit 1; }; done
for c in xdotool adb notify-send; do
  command -v "$c" >/dev/null || echo "   note: '$c' missing. Works without it, but that feature is off."
done
echo "   ✔ everything the receiver needs is installed"

say "Letting your login session use /dev/uinput (virtual keyboard + touchpad)"
echo uinput | sudo tee /etc/modules-load.d/phone-keys.conf >/dev/null
sudo modprobe uinput
sudo tee /etc/udev/rules.d/70-phone-keys-uinput.rules >/dev/null <<'EOF'
# Phone Keys: give the logged-in desktop user access to uinput
KERNEL=="uinput", SUBSYSTEM=="misc", TAG+="uaccess", OPTIONS+="static_node=uinput"
EOF
sudo udevadm control --reload-rules
sudo udevadm trigger --name-match=uinput || sudo udevadm trigger /dev/uinput || true
sleep 1

say "Copying the receiver to $DEST"
mkdir -p "$DEST" "$BIN" "$HOME/.config/autostart"
install -m 755 "$HERE/phonekeys.py" "$DEST/phonekeys.py"
install -m 755 "$HERE/hotspot.sh" "$DEST/hotspot.sh"
ln -sf "$DEST/phonekeys.py" "$BIN/phonekeys"
ln -sf "$DEST/hotspot.sh" "$BIN/phonekeys-hotspot"

cat > "$HOME/.config/autostart/phone-keys.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Phone Keys receiver
Comment=Phone keyboard + touchpad for this PC
Exec=$BIN/phonekeys run
Icon=input-keyboard
X-GNOME-Autostart-enabled=true
NoDisplay=false
EOF

if [[ ! -w /dev/uinput ]]; then
  say "Almost: /dev/uinput isn't writable for you yet."
  echo "   Log out and back in (or reboot), then run:  phonekeys restart"
  echo "   Everything else is installed."
  exit 0
fi

say "Starting the receiver"
"$BIN/phonekeys" restart

case ":$PATH:" in *":$BIN:"*) ;; *) echo; echo "Note: $BIN isn't on your PATH in this terminal yet. Open a new terminal for the 'phonekeys' command.";; esac

cat <<EOF

Done. Next:
  • Bluetooth: pair your phone with the PC once (Bluetooth settings), then pick the PC in the app.
  • USB: turn on USB debugging on the phone, plug in, accept the prompt. The receiver sets up adb reverse itself.
  • Private Wi-Fi: start the hotspot (Tech Station: Wi-Fi > Hotspot, or run  phonekeys-hotspot), then scan the QR with the phone.

Type the PIN above into the app. 'phonekeys status' shows it any time.
EOF
