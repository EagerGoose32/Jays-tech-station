#!/usr/bin/env bash
# Jay's Tech Station installer. Run it as yourself (not with sudo) from this folder:
#
#   bash install.sh                  install or update (asks about the add-ons the first time)
#   bash install.sh --all            everything, add-ons included, no questions
#   bash install.sh --with ds4-hub   also install an add-on: wifi-hub, ds4-hub, phone-keys,
#                                    scan-lab (repeat it for more)
#   bash install.sh --yes            no questions: core app, plus add-ons you already have get updated
#   bash install.sh --import FILE    pre-fill settings from a JSON file (only keys you haven't set yet)
#
# Safe to run again any time to update. Your settings (~/.config/jays-tech-station) are kept.
set -uo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
APP="$HOME/.local/share/jays-tech-station/app"
CONF="$HOME/.config/jays-tech-station"
BIN="$HOME/.local/bin"
MENU="$HOME/.local/share/applications/jays-tech-station.desktop"
AUTO="$HOME/.config/autostart"
PARKED="$CONF/parked-autostart"
HELPER=/usr/local/libexec/jays-tech-station-helper

say() { printf '\n\033[1;31m▶\033[0m %s\n' "$*"; }
[[ $EUID -eq 0 ]] && { echo "Run this as yourself, not with sudo (it asks for your password when it needs it)."; exit 1; }

WANT=(); ALL=no; YES=no; IMPORT=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --all) ALL=yes ;;
    --yes|-y) YES=yes ;;
    --with) WANT+=("${2:-}"); shift ;;
    --import) IMPORT="${2:-}"; shift ;;
    -h|--help) sed -n '2,11p' "$0"; exit 0 ;;
    *) echo "Unknown option: $1 (try --help)"; exit 1 ;;
  esac
  shift
done
for w in "${WANT[@]}"; do
  [[ "$w" =~ ^(wifi-hub|ds4-hub|phone-keys|scan-lab)$ ]] || { echo "Unknown add-on '$w'. Pick from: wifi-hub ds4-hub phone-keys scan-lab"; exit 1; }
done

# ---------------------------------------------------------------- 1. packages
say "1/6  Checking packages"
NEED=()
/usr/bin/python3 -c 'import gi; gi.require_version("Gtk","3.0"); from gi.repository import Gtk' 2>/dev/null || NEED+=(python3-gi gir1.2-gtk-3.0)
/usr/bin/python3 -c 'import gi; gi.require_foreign("cairo")' 2>/dev/null || NEED+=(python3-gi-cairo)
/usr/bin/python3 -c 'import psutil' 2>/dev/null || NEED+=(python3-psutil)
/usr/bin/python3 -c 'import gi; gi.require_version("XApp","1.0")' 2>/dev/null || NEED+=(gir1.2-xapp-1.0)  # tray icon
command -v xrandr >/dev/null || NEED+=(x11-xserver-utils)
command -v pkexec >/dev/null || NEED+=(pkexec)
command -v nmcli >/dev/null || NEED+=(network-manager)
command -v smartctl >/dev/null || NEED+=(smartmontools)       # drive health
command -v f3probe >/dev/null || NEED+=(f3)                   # fake USB stick check
command -v scrcpy >/dev/null || NEED+=(scrcpy)                # phone / watch / headset mirroring
PIP_WANT=()
command -v adb >/dev/null || NEED+=(adb)
command -v mkfs.exfat >/dev/null || NEED+=(exfatprogs)
command -v mkfs.ntfs >/dev/null || NEED+=(ntfs-3g)
command -v parted >/dev/null || NEED+=(parted)
command -v iw >/dev/null || NEED+=(iw)                        # Wi-Fi details, hotspot, wardriving
[[ -f /usr/share/ieee-data/oui.csv ]] || NEED+=(ieee-data)    # who made each Wi-Fi box
command -v v4l2-ctl >/dev/null || NEED+=(v4l-utils)           # capture cards
command -v mpv >/dev/null || NEED+=(mpv)
command -v ffmpeg >/dev/null || NEED+=(ffmpeg)
command -v rsync >/dev/null || NEED+=(rsync)                  # backups
command -v efibootmgr >/dev/null || NEED+=(efibootmgr)        # restart into Windows once
/usr/bin/python3 -c 'import hivex' 2>/dev/null || NEED+=(python3-hivex)   # Windows Safe Mode switch
command -v ddrescue >/dev/null || NEED+=(gddrescue)           # rescue a dying drive
command -v qrencode >/dev/null || NEED+=(qrencode)            # hotspot QR code
command -v xdotool >/dev/null || NEED+=(xdotool)              # keyboard shortcuts that type text
command -v xset >/dev/null || NEED+=(x11-xserver-utils)       # Scroll Lock backlight trick
command -v tcpdump >/dev/null || NEED+=(tcpdump)              # save .pcap captures for Wireshark
command -v fping >/dev/null || NEED+=(fping)                  # fast "who is on my network" scan
command -v Xvfb >/dev/null || NEED+=(xvfb)                    # the screen Kodi hides on while it updates its library
command -v xauth >/dev/null || NEED+=(xauth)
/usr/bin/python3 -c 'import bip_utils' 2>/dev/null || PIP_WANT+=(bip-utils)   # Wallet tab (key math)
if ((${#NEED[@]})); then
  if command -v apt-get >/dev/null; then
    echo "     Installing: ${NEED[*]}"
    sudo apt-get install -y "${NEED[@]}" || echo "     (apt complained about something; checking what really matters…)"
  else
    echo "     This isn't an apt-based system (Mint/Ubuntu/Debian). Please install these yourself"
    echo "     (names may differ on your distro): ${NEED[*]}"
  fi
fi
/usr/bin/python3 -c 'import gi; gi.require_version("Gtk","3.0"); from gi.repository import Gtk; import cairo' \
  || { echo "GTK for Python is missing, so the app can't open. Fix that (see above), then run this again."; exit 1; }
# the TV tab plays through this. It has another name on older ones, and apt installs nothing at all if it doesn't know a name: so on its own
if ! ldconfig -p | grep -qE 'libmpv\.so\.[12]' && command -v apt-get >/dev/null; then
  sudo apt-get install -y libmpv2 2>/dev/null || sudo apt-get install -y libmpv1 2>/dev/null || echo "     (no libmpv, so the TV tab stays dark)"
fi
# Kodi: movies, shows and TV channels need it. Also on its own, and from Flathub if your distro doesn't have it. One you have already stays
have_kodi() { command -v kodi >/dev/null || { command -v flatpak >/dev/null && flatpak info tv.kodi.Kodi >/dev/null 2>&1; }; }
if ! have_kodi; then
  echo "     Installing: kodi"
  command -v apt-get >/dev/null && sudo apt-get install -y kodi
  have_kodi || { command -v flatpak >/dev/null && flatpak install -y --noninteractive --system flathub tv.kodi.Kodi; }
fi
have_kodi && KODI=yes || KODI=no
if ((${#PIP_WANT[@]})); then
  echo "     Wallet library: ${PIP_WANT[*]} (pip, user space — optional)"
  /usr/bin/python3 -m pip install --user --break-system-packages "${PIP_WANT[@]}" 2>/dev/null \
    || echo "     (couldn't install ${PIP_WANT[*]}; the Wallet tab will offer a button to install it later)"
fi
echo "     ✔ ready (anything still missing only switches off the feature that needs it)"

# ---------------------------------------------------------------- 2. root helper
say "2/6  Root helper and permissions (asks for your password)"
sudo install -d -o root -g root -m 755 /usr/local/libexec
sudo install -o root -g root -m 755 "$HERE/root/jays-tech-station-helper" "$HELPER" \
  || { echo "     ✗ Couldn't install the root helper (wrong password?). Run this again."; exit 1; }
sudo install -o root -g root -m 755 "$HERE/root/jays-tech-station-everyday" /usr/local/libexec/jays-tech-station-everyday
sudo install -o root -g root -m 755 "$HERE/root/jays-tech-station-netmon" /usr/local/libexec/jays-tech-station-netmon \
  || echo "     (couldn't install the network engine; the sniffer and Network watch won't work)"
sudo install -o root -g root -m 644 "$HERE/root/io.github.eagergoose32.jaystechstation.policy" \
  /usr/share/polkit-1/actions/io.github.eagergoose32.jaystechstation.policy
sudo install -o root -g root -m 644 "$HERE/root/jays-tech-station-restore.service" /etc/systemd/system/jays-tech-station-restore.service
# the daily drive-wear note: only put in place here. It stays off until you switch it on (Health → Over time)
sudo install -o root -g root -m 755 "$HERE/root/jays-tech-station-drivelog" /usr/local/libexec/jays-tech-station-drivelog
sudo install -o root -g root -m 644 "$HERE/root/jays-tech-station-drivelog.service" "$HERE/root/jays-tech-station-drivelog.timer" /etc/systemd/system/
sudo systemctl daemon-reload
# let you change the settings of the mice Tech Station has drivers for
IDS="$(/usr/bin/python3 - "$HERE/app" <<'PY' 2>/dev/null
import sys
sys.path.insert(0, sys.argv[1])
import mice
print(" ".join(f"{v:04x}:{p:04x}" for cls, _src in mice.drivers() for v, p in cls.ids))
PY
)"
[[ -n "$IDS" ]] && sudo "$HELPER" mouse-access $IDS >/dev/null
echo "     ✔ done"

say "3/6  Ventoy (makes USB sticks that boot any ISO you copy on)"
bash "$HERE/get-ventoy.sh" || echo "     (Ventoy skipped; everything else still works. Try again any time: bash get-ventoy.sh)"

# ---------------------------------------------------------------- 4. the app
say "4/6  Installing Jay's Tech Station"
mkdir -p "$APP" "$BIN" "$(dirname "$MENU")" "$AUTO" "$PARKED"
rm -rf "$APP"
mkdir -p "$APP"
cp -r "$HERE/app/." "$APP/"
cp "$HERE/CHANGELOG.md" "$APP/" || true   # Settings → Updates shows the last few from it
find "$APP" -name __pycache__ -prune -exec rm -rf {} +
chmod 755 "$APP/techstation.py"
ln -sf "$APP/techstation.py" "$BIN/tech-station"
cat > "$MENU" <<EOF
[Desktop Entry]
Type=Application
Name=Jay's Tech Station
Comment=Your PC's hardware in one place: drives, Wi-Fi, Bluetooth, graphics, power, phone and more
Exec=$APP/techstation.py
Icon=applications-system
Categories=Settings;HardwareSettings;System;
Keywords=wifi;bluetooth;mouse;gpu;nvidia;display;power;drives;hotspot;phone;
StartupWMClass=techstation.py
EOF
AUTOON=true   # keep "Start at login" off if you switched it off in Settings
grep -q 'X-GNOME-Autostart-enabled=false' "$AUTO/jays-tech-station.desktop" 2>/dev/null && AUTOON=false
cat > "$AUTO/jays-tech-station.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Jay's Tech Station (tray)
Exec=$APP/techstation.py --tray
Icon=applications-system
X-GNOME-Autostart-enabled=$AUTOON
EOF
# remember where this folder is (Settings → Tools & add-ons installs from here), and pre-fill settings
# (through the app's own code, so settings that can't be read or are damaged are never written over)
/usr/bin/python3 - "$HERE" "$IMPORT" "$HERE/personal-settings.json" <<'PY'
import json, os, sys
here = sys.argv[1]
sys.path.insert(0, os.path.join(here, "app"))
import sysutil as su
cfg = {}
try:
    cfg = su.load_conf() if su.conf_file() else {}
except OSError as e:
    sys.exit(f"     ✗ Couldn't read your settings, so they're left as they are: {e}")
except ValueError:
    pass  # damaged: save_conf keeps a copy
cfg["source_dir"] = here
for extra in sys.argv[2:]:
    if extra and os.path.isfile(extra):
        try:
            with open(extra) as f:
                new = json.load(f)
            if not isinstance(new, dict):
                raise ValueError("not a settings file")
        except (OSError, ValueError) as e:
            print(f"     skipped {extra}: {e}")
            continue
        for k, v in new.items():
            if k.startswith("_"):
                continue
            if k not in cfg:
                cfg[k] = v
            elif isinstance(v, dict) and isinstance(cfg[k], dict):  # new sub-settings in a newer version
                for kk, vv in v.items():
                    cfg[k].setdefault(kk, vv)
        print(f"     pre-filled settings from {os.path.basename(extra)}")
try:
    su.save_conf(cfg)
except OSError as e:
    sys.exit(f"     ✗ Couldn't save your settings, so they're left as they are: {e}")
for text in su.conf_check():
    print("     " + text)
PY
echo "     ✔ installed (menu: Jay's Tech Station · terminal: tech-station)"

# ---------------------------------------------------------------- 5. add-ons
say "5/6  Add-ons"
have_addon() {
  case "$1" in
    wifi-hub) [[ -f "$HOME/.local/share/wifi-hub/wifi-hub" ]] ;;
    ds4-hub) [[ -f "$HOME/.local/share/ds4-hub/app/hub.py" ]] ;;
    phone-keys) [[ -f "$HOME/.local/share/phone-keys/phonekeys.py" ]] ;;
    scan-lab) [[ -f "$HOME/.local/share/scan-lab/scanlab/page.py" ]] ;;
  esac
}
want_addon() {  # $1 name, $2 question
  local w
  [[ $ALL == yes ]] && return 0
  for w in "${WANT[@]}"; do [[ "$w" == "$1" ]] && return 0; done
  have_addon "$1" && { echo "     $1: already installed, updating it"; return 0; }
  [[ $YES == yes || ! -t 0 ]] && return 1
  read -rp "     $2 [y/N] " a
  [[ "${a:-n}" =~ ^[Yy] ]]
}
if want_addon wifi-hub "Wi-Fi Hub: swap between built-in Wi-Fi and a USB Wi-Fi adapter, live signal meters. Install?"; then
  (cd "$HERE/addons/wifi-hub" && bash install.sh) || echo "     ✗ Wi-Fi Hub didn't install (see above)"
fi
if want_addon ds4-hub "DS4 Hub: PlayStation 4 controller sounds, lights, keybinds and mouse mode. Install?"; then
  (cd "$HERE/addons/ds4-hub" && bash install.sh) || echo "     ✗ DS4 Hub didn't install (see above)"
  # Tech Station's Controller page replaces DS4 Hub's own tray icon
  if [[ -f "$AUTO/ds4hub.desktop" ]]; then mv "$AUTO/ds4hub.desktop" "$PARKED/ds4hub.desktop"; fi
  pkill -u "$(id -u)" -f '/ds4-hub/app/hub\.py' 2>/dev/null || true
fi
if want_addon phone-keys "Phone Keys: use your Android phone as a keyboard + touchpad for this PC. Install?"; then
  (cd "$HERE/addons/phone-keys/receiver" && bash install.sh) || echo "     ✗ Phone Keys didn't install (see above)"
  echo "     The phone app: install PhoneKeys.apk from the GitHub Releases page (or build it: addons/phone-keys)."
fi
if want_addon scan-lab "Scan Lab: flags police, surveillance, drone and tracker signals nearby, and shows planes overhead. Install?"; then
  (cd "$HERE/addons/scan-lab" && bash install.sh) || echo "     ✗ Scan Lab didn't install (see above)"
fi

# ---------------------------------------------------------------- 6. start
say "6/6  Starting Jay's Tech Station"
pkill -u "$(id -u)" -f 'jays-tech-station/app/techstation\.py' 2>/dev/null || true
sleep 0.5
nohup "$APP/techstation.py" --tray >/dev/null 2>&1 &
sleep 1
"$APP/techstation.py" --page home >/dev/null 2>&1 &
cat <<'EOF'

Done! Jay's Tech Station is in your app menu, and its icon sits in the tray (click it to open).
  • The first time something needs admin rights you get one password prompt.
  • Add-ons later: Settings → Tools & add-ons, or  bash install.sh --with ds4-hub
  • Update: Settings → Updates & about (it can also check once a day).  Remove:  bash uninstall.sh
EOF
[[ $KODI == yes ]] || printf '\n\033[1;31m✗ Kodi is missing\033[0m and it could not be installed. Movies, shows and the TV need it.\n  Try:  sudo apt update && sudo apt install kodi    and then run this again.\n'
