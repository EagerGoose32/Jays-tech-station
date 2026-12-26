# 📡 Wi-Fi Hub (Tech Station add-on)

For PCs with **two Wi-Fi cards**: the built-in one and a USB Wi-Fi adapter. Swap between them with one click, see live signal for both, and fall back automatically when you unplug the adapter. It shows up as the **Connection** tab on Tech Station's Wi-Fi page, and works on its own too.

## Install
From the Tech Station folder:
```bash
bash install.sh --with wifi-hub
```
(or `bash install.sh` in this folder for Wi-Fi Hub on its own; it then has its own menu entry).

## What it does
- **Two live cards** (USB adapter + built-in): signal in dBm, quality bar, network, access point, band/channel, link speed, Wi-Fi generation and streams. Refreshes every 1.5 s, so it doubles as a "where should the adapter go" finder.
- **Switch to this** moves your saved network onto that card and parks the other one so it can't sneak back on. If the new card fails to connect, it rolls back automatically.
- **Nearby access points** the active card can see, with the one you're on marked ●. It scans again by itself when you change networks.
- **Background watcher** (starts at login): unplug the adapter and it drops you onto built-in Wi-Fi; plug it back in and it moves you back, with a notification each time.
- **Bluetooth:** many USB Wi-Fi adapters also have Bluetooth. Pick *Onboard only*, *USB adapter only* or *Both on*; the unused one is switched off with `rfkill` (not removed). If one goes off by itself while the other stays on, the watcher switches it on again.
- A card that's running your **hotspot** counts as busy, so the hub won't break it.

## Terminal / keybinds
```bash
wifi-hub --use usb        # or: --use onboard
wifi-hub --bt onboard     # or: usb | both
wifi-hub --status
```
Tip: bind those in your desktop's keyboard shortcuts.

## Notes
- A VPN kill switch blocks traffic for a few seconds during a swap while the VPN reconnects. That's normal.
- Settings: `~/.config/wifi-hub/config.json`. Watcher log: `~/.cache/wifi-hub/watch.log`.
- If it picks the wrong card, set `"usb_iface": "wlx…"` / `"onboard_iface": "wlo1"` in the config (`ip link` lists your cards).
- Bluetooth pairings belong to one adapter, so switching means pairing those devices again on the other one.
- Uninstall: `bash uninstall.sh` in this folder. It wakes both cards back up first.
