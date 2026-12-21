#!/usr/bin/env bash
# Phone Keys private hotspot (the same one Tech Station's Wi-Fi > Hotspot tab manages).
# Starts a small Wi-Fi network hosted by your PC, so the phone and PC can talk
# without going through someone else's network (public Wi-Fi, a dorm, a hotel…).
#
#   phonekeys-hotspot              start it on a free Wi-Fi card (a USB adapter if you have one), 2.4 GHz
#   phonekeys-hotspot --5g         5 GHz instead (needs your Wi-Fi region set: Tech Station does it)
#   phonekeys-hotspot --iface wlo1 use a specific card
#   phonekeys-hotspot --off        stop it
#   phonekeys-hotspot --qr         show the QR code again
#   phonekeys-hotspot --boot       also start it automatically at boot
set -euo pipefail

CON="tech-station-hotspot"
SSID="TechStation-$(tr -dc 'A-Z0-9' </dev/urandom | head -c 4 || true)"
IFACE=""
BAND="bg"
ACTION="up"
BOOT="no"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --5g) BAND="a" ;;
    --iface) IFACE="$2"; shift ;;
    --off) ACTION="off" ;;
    --qr) ACTION="qr" ;;
    --boot) BOOT="yes" ;;
    -h|--help) sed -n '2,13p' "$0"; exit 0 ;;
    *) echo "unknown option $1"; exit 1 ;;
  esac
  shift
done

if [[ "$ACTION" == "off" ]]; then
  HIF="$(nmcli -t -f DEVICE,CONNECTION dev | awk -F: -v c="$CON" '$2==c{print $1}')"
  if nmcli con down "$CON" >/dev/null 2>&1; then
    echo "Hotspot stopped."
    # Wi-Fi Hub keeps the spare card parked (unmanaged); put it back the way it was
    if [[ -n "$HIF" && -d "$HOME/.local/share/wifi-hub" ]]; then
      nmcli dev set "$HIF" managed no 2>/dev/null && echo "Parked $HIF again for Wi-Fi Hub."
    fi
  else
    echo "Hotspot wasn't running."
  fi
  exit 0
fi

# Pick the Wi-Fi card that ISN'T carrying your internet. Wi-Fi Hub "parks" the
# spare one as unmanaged; that's the one we borrow. If both are free, a USB adapter wins.
if [[ -z "$IFACE" ]]; then
  best=""; best_score=-1
  while IFS=: read -r dev type state conn; do
    [[ "$type" == "wifi" ]] || continue
    [[ "$dev" == p2p-* ]] && continue
    [[ "$state" == connected* && "$conn" != "$CON" ]] && continue   # busy with internet
    [[ "$state" == "unavailable" ]] && continue                      # switched off / rfkilled
    drv="$(basename "$(readlink -f "/sys/class/net/$dev/device/driver" 2>/dev/null)" 2>/dev/null || true)"
    bus="$(basename "$(readlink -f "/sys/class/net/$dev/device/subsystem" 2>/dev/null)" 2>/dev/null || true)"
    score=1; [[ "$bus" == "usb" ]] && score=2
    if (( score > best_score )); then best="$dev"; best_score=$score; fi
  done < <(nmcli -t -f DEVICE,TYPE,STATE,CONNECTION dev)
  IFACE="$best"
fi
if [[ -z "$IFACE" ]]; then
  echo "No free Wi-Fi radio: you need one for internet and one for the hotspot."
  echo "Make sure both radios are on (rfkill / Wi-Fi toggle), or pick one with --iface:"
  nmcli -t -f DEVICE,TYPE,STATE,CONNECTION dev | awk -F: '$2=="wifi"{print "  " $1 "  (" $3 ", " $4 ")"}'
  exit 1
fi
DRV="$(basename "$(readlink -f "/sys/class/net/$IFACE/device/driver" 2>/dev/null)" 2>/dev/null || echo "?")"
echo "Hotspot radio: $IFACE (${DRV:-?})"

# The card carrying your internet can't also be the hotspot card
STATE="$(nmcli -t -f DEVICE,STATE,CONNECTION dev | awk -F: -v i="$IFACE" '$1==i{print $2":"$3}')"
CUR="${STATE#*:}"
if [[ "$STATE" == connected* && "$CUR" != "$CON" ]]; then
  echo "$IFACE is currently connected to '$CUR'."
  echo "Put your internet on the other card first, or pick the other one with --iface."
  exit 1
fi

if [[ "$ACTION" == "qr" ]]; then
  nmcli dev wifi show-password ifname "$IFACE"; exit 0
fi

# Borrow a parked card (Wi-Fi Hub sets the spare one to unmanaged)
if [[ "$STATE" == unmanaged* ]]; then
  echo "Waking $IFACE (parked by Wi-Fi Hub)…"
  nmcli dev set "$IFACE" managed yes
  for _ in $(seq 1 20); do
    st="$(nmcli -t -f DEVICE,STATE dev | awk -F: -v i="$IFACE" '$1==i{print $2}')"
    [[ "$st" == disconnected* || "$st" == connected* ]] && break
    sleep 0.5
  done
fi

if [[ "$BAND" == "a" ]]; then
  # With no country set, Linux blocks starting a network on 5 GHz.
  if iw reg get 2>/dev/null | grep -q "country 00"; then
    echo "Your Wi-Fi region isn't set, so Linux blocks 5 GHz hotspots."
    echo "Set it once in Tech Station (Wi-Fi > Hotspot > Set my region), or: sudo iw reg set <your 2-letter country>"
  fi
fi

fail() {
  echo
  echo "Couldn't start the hotspot on $IFACE: $1"
  echo "  • Try the other card:  phonekeys-hotspot --iface <name>"
  echo "  • Or skip Wi-Fi: Bluetooth and USB modes don't need it."
  [[ -d "$HOME/.local/share/wifi-hub" ]] && nmcli dev set "$IFACE" managed no 2>/dev/null
  exit 1
}
if nmcli -t -f NAME con show | grep -qx "$CON"; then
  nmcli con modify "$CON" connection.interface-name "$IFACE" 802-11-wireless.band "$BAND" >/dev/null
  out="$(nmcli --wait 30 con up "$CON" 2>&1)" || fail "$out"
else
  PW="$(tr -dc 'A-Za-z0-9' </dev/urandom | head -c 16 || true)"
  out="$(nmcli dev wifi hotspot ifname "$IFACE" con-name "$CON" ssid "$SSID" band "$BAND" password "$PW" 2>&1)" \
    || fail "$out"
fi

if [[ "$BOOT" == "yes" ]]; then
  nmcli con modify "$CON" connection.autoconnect yes
else
  nmcli con modify "$CON" connection.autoconnect no
fi

IP="$(nmcli -g IP4.ADDRESS dev show "$IFACE" | head -n1 | cut -d/ -f1)"
echo
echo "Private hotspot up on $IFACE  →  PC address: ${IP:-10.42.0.1}"
echo "Join it on your phone by scanning this (Wi-Fi settings → QR icon):"
echo
nmcli dev wifi show-password ifname "$IFACE"
echo
echo "In the app: Wi-Fi mode, host ${IP:-10.42.0.1}."
echo "While the phone is on this network its internet goes through the PC."
echo "If the app can't reach the PC with Proton VPN on, enable 'Allow LAN connections' in Proton."
