#!/usr/bin/env bash
# Removes Jay's Tech Station. Your settings stay unless you pass --all; your files (reports, captures,
# the wardriving database) and saved wallets are never touched. Add-ons have their own uninstallers:
#   addons/wifi-hub/uninstall.sh · addons/ds4-hub/install.sh --remove · addons/phone-keys/receiver/uninstall.sh ·
#   addons/scan-lab/uninstall.sh
# zram / earlyoom / saved CPU settings: switch them off in the app first if you don't want them.
set -uo pipefail
CONF="$HOME/.config/jays-tech-station"
PARKED="$CONF/parked-autostart"
pkill -u "$(id -u)" -f 'jays-tech-station/app/techstation\.py' 2>/dev/null || true
rm -rf "$HOME/.local/share/jays-tech-station/app"   # the wardriving database next to it is kept
rm -f "$HOME/.local/bin/tech-station" "$HOME/.local/share/applications/jays-tech-station.desktop" \
      "$HOME/.config/autostart/jays-tech-station.desktop" "$HOME/.config/autostart/jays-tech-station-drive-"*.desktop
if [[ -f "$PARKED/ds4hub.desktop" ]]; then
  mv "$PARKED/ds4hub.desktop" "$HOME/.config/autostart/ds4hub.desktop"
  echo "DS4 Hub's own tray icon will start at login again."
fi
if [[ -f /etc/jays-tech-station/windows-safeboot.json ]]; then   # don't leave Windows stuck in Safe Mode
  sudo /usr/local/libexec/jays-tech-station-helper windows-safeboot-clear || \
    echo "!! Couldn't take Windows out of Safe Mode. In Windows: msconfig > Boot > untick Safe boot."
  sudo efibootmgr --delete-bootnext >/dev/null 2>&1 || true
fi
rm -f "${XDG_CONFIG_HOME:-$HOME/.config}/pipewire/pipewire.conf.d/60-jays-tech-station-rates.conf"   # Audio: match the music's sample rate
PIDF="$HOME/.cache/jays-tech-station/openrgb.pid"   # the OpenRGB Tech Station started (OpenRGB itself stays installed)
[[ -f "$PIDF" ]] && kill -- -"$(cat "$PIDF")" 2>/dev/null; rm -f "$PIDF"
sudo rm -f /etc/polkit-1/rules.d/49-jays-tech-station-everyday.rules \
           /etc/polkit-1/localauthority/50-local.d/49-jays-tech-station-everyday.pkla \
           /etc/jays-tech-station/everyday /usr/local/libexec/jays-tech-station-everyday
if ls /etc/NetworkManager/conf.d/90-jays-tech-station-*.conf >/dev/null 2>&1; then   # network settings from the Privacy page
  sudo rm -f /etc/NetworkManager/conf.d/90-jays-tech-station-*.conf
  sudo nmcli general reload conf || true
fi
sudo rm -f /usr/local/libexec/jays-tech-station-helper \
           /usr/local/libexec/jays-tech-station-netmon \
           /usr/share/polkit-1/actions/io.github.eagergoose32.jaystechstation.policy \
           /etc/udev/rules.d/70-jays-tech-station-mice.rules \
           /etc/udev/rules.d/70-jays-tech-station-flipper.rules \
           /etc/udev/rules.d/90-jays-tech-station-listen-only.rules \
           /etc/NetworkManager/conf.d/90-jays-tech-station-listen-only.conf \
           /etc/udev/rules.d/70-jays-tech-station-keyboards.rules
if [[ -f /etc/udev/hwdb.d/70-jays-tech-station-keys.hwdb ]]; then   # key changes made on the Keyboard page
  sudo rm -f /etc/udev/hwdb.d/70-jays-tech-station-keys.hwdb /etc/jays-tech-station/keymaps.json
  sudo systemd-hwdb update && sudo udevadm trigger --subsystem-match=input --action=change || true
  echo "Your keys are back to normal."
fi
sudo systemctl disable jays-tech-station-restore.service 2>/dev/null || true
sudo systemctl disable --now jays-tech-station-drivelog.timer 2>/dev/null || true
sudo rm -f /etc/systemd/system/jays-tech-station-restore.service /etc/jays-tech-station/power.json \
           /etc/systemd/system/jays-tech-station-drivelog.{service,timer} /usr/local/libexec/jays-tech-station-drivelog
sudo rm -rf /var/lib/jays-tech-station
sudo systemctl daemon-reload
sudo rm -rf /run/jays-tech-station
sudo udevadm control --reload-rules
if [[ "${1:-}" == "--all" ]]; then
  rm -rf "$HOME/.local/share/jays-tech-station/health.json" "$HOME/.local/share/jays-tech-station/checkups"
  if [[ -d "$CONF" ]]; then   # everything but the wallets: one of those can be the only copy of someone's coins
    find "$CONF/" -mindepth 1 -maxdepth 1 ! -name wallets -exec rm -rf {} +
    rmdir "$CONF/wallets" "$CONF" 2>/dev/null || true   # only goes if it's empty
  fi
fi
if [[ -n "$(ls -A "$CONF/wallets" 2>/dev/null)" ]]; then
  echo "Your saved wallets are still in $CONF/wallets"
  echo "Only delete that folder if you have every recovery phrase on paper."
fi
echo "Jay's Tech Station removed."
