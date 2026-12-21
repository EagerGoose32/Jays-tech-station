# Phone Keys ⌨️ (Tech Station add-on)

Your Android phone as a keyboard, touchpad and media remote for your Linux PC.

- **The phone app** (Android 8+): `PhoneKeys.apk` from the [Releases page](https://github.com/EagerGoose32/Jays-tech-station/releases), or build it from `android/` (see the end of this page).
- **`receiver/`**: the PC side, a small background service that turns the phone's input into real keystrokes and mouse movement.

## Install on the PC

From the Tech Station folder:

```bash
bash install.sh --with phone-keys
```

The installer asks for your password once. It installs a few packages (`python3-evdev`, `xdotool`, `adb`…), gives your desktop session access to `/dev/uinput`, and sets the receiver to start at login. At the end it prints your **6-digit PIN**; Tech Station's Phone Keys page shows it too (or run `phonekeys status`).

If it says `/dev/uinput` isn't writable yet, log out and back in, then run `phonekeys restart`.

## Connect the phone (pick one)

| Mode | Setup | Goes through someone else's Wi-Fi? |
|---|---|---|
| **Bluetooth** (default) | Pair the phone with the PC once in Bluetooth settings, then pick the PC in the app | No |
| **USB** | USB debugging on, plug in, accept the prompt. The receiver runs `adb reverse` for you | No |
| **Private Wi-Fi** | Start your hotspot (Tech Station: Wi-Fi → Hotspot, or `phonekeys-hotspot`), scan its QR on the phone, host `10.42.0.1` in the app | No, it's your own network |

Enter the PIN in the app and tap **Connect**. The app remembers it and reconnects when you reopen it.

- **Drops fix themselves.** If the link drops, the app retries by itself (up to 8 times, backing off to 15s). It never retries after a wrong PIN, so it can't lock itself out.
- **App switching is fine.** Leaving the app keeps the connection up for 60 seconds, so replying to a message doesn't kill it. After that it lets go and reconnects when you come back.

### Private Wi-Fi

A hotspot needs a Wi-Fi card that isn't busy carrying your internet: a second card (e.g. a USB adapter next to the built-in one) or a wired connection. Tech Station's **Wi-Fi → Hotspot** tab handles it all and shows a QR code; `phonekeys-hotspot` does the same from a terminal (`--5g`, `--boot`, `--off`, `--qr`, `--iface wlo1`).

If your VPN has a kill switch, allow LAN connections in it if the app can't reach `10.42.0.1`.

### Bluetooth

The receiver listens on every Bluetooth adapter, so just pair the phone with whichever one stays on.

## Using the app

- **Touchpad**: 1 finger moves, tap clicks, double-tap double-clicks, tap then hold to drag. 2 fingers scroll (smooth) or tap for right-click. 3-finger tap is middle-click.
- **L • R**: real mouse buttons (hold works).
- **Key row** (swipe it): Esc, Tab, Ctrl/Alt/Super/Shift, arrows, Home/End, PgUp/PgDn, Del, ⌫, ↵, Ins, F1–F12. Arrows and delete repeat while held.
  - Modifiers: **tap** = next key only (red outline), **long-press** = locked on (solid red). Tap Ctrl then type `c` to send Ctrl+C.
- **Media row**: previous, play/pause, next, volume down, mute, volume up.
- **⌨ Keyboard**: opens your phone keyboard (tap again to hide it). Everything you type goes to the PC. Emoji and accents work too (through xdotool).
- **📋**: types whatever's on your phone's clipboard onto the PC. Copy a link on the phone, tap 📋, done.
- **Phone volume buttons** control the PC's volume while connected. Turn that off in ⚙ if you'd rather they stay on the phone.
- **⚙**: connection settings and pointer speed.

## Security

- 6-digit PIN on every connection. 5 wrong tries locks that phone/address out for 5 minutes, and 20 wrong tries from anywhere locks everyone out for 10 minutes.
- Over TCP it listens **only** on `127.0.0.1` (USB) and the 10.42.x private hotspot. Never on public Wi-Fi, never on a VPN tunnel.
- `phonekeys wifi lan` listens on every network: only use it on Wi-Fi you trust (your home).
- Bluetooth needs a paired phone **and** the PIN.
- Only keyboard, mouse and media keys are allowed. There are no power/sleep keys, so the phone can't shut the PC down.
- `phonekeys new-pin` rotates the PIN.

## Commands

```
phonekeys status | pin | new-pin | restart | stop
phonekeys wifi off|hotspot|lan     phonekeys bt on|off     phonekeys usb on|off
phonekeys-hotspot [--5g] [--boot] [--off] [--qr] [--iface wlo1]
```

Log: `~/.cache/phone-keys/receiver.log`. Config: `~/.config/phone-keys/config.json`.
Uninstall: `bash receiver/uninstall.sh` (add `--all` to also drop the PIN/config).

## Building the phone app

Open `android/` in Android Studio and press Run, or from a terminal with the Android SDK installed:

```bash
cd android && ./gradlew assembleRelease     # or: gradle assembleRelease
```

Without a `keystore.properties` file the release APK is signed with the debug key, which is fine for your own phone. To sign with your own key, create `android/keystore.properties` (never commit it):

```
storeFile=/path/to/your.jks
storePassword=…
keyAlias=…
keyPassword=…
```
