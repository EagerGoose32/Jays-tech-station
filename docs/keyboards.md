# Keyboards: lighting, shortcuts and key changes

The **Keyboard** page works with any keyboard. Here's what each part does and how to get an RGB
keyboard lit up.

## Lighting an RGB keyboard

Linux doesn't come with lighting apps from Razer, Corsair, Redragon and the rest, but **OpenRGB** (free,
open source) knows hundreds of keyboards. Tech Station uses it for you:

1. **Install OpenRGB (Flathub)** on the Keyboard page. It may ask for your password.
2. Press **Allow lighting access** next to your keyboard (under *Your keyboards*), type your password,
   then **unplug the keyboard and plug it back in**.
3. Press **Start it in the background**, wait a few seconds, then **Look again**.

Your keyboard shows up with its effects (static, breathing, wave…), colours, speed, brightness, and for
per-key keyboards a **paint-your-keys** editor: click or drag over keys to paint them, right-click a key
to pick up its colour. **Saved looks** keeps designs you like, and **Bring my lights back at login** puts
your lighting back after a restart. Effects marked as savable get a **Save to the keyboard** button, so
they stay even without Tech Station (and in Windows).

**Is OpenRGB safe on hotel Wi-Fi?** Tech Station only ever runs OpenRGB's remote-control server for this
PC (127.0.0.1). Older OpenRGB versions can't be told to do that, so with those Tech Station refuses to
start it unless your firewall is on (Network safety → *Turn on the firewall*).

**Not listed?** Check [OpenRGB's supported devices](https://openrgb.org/devices.html). If it's not
there, you (or someone) can write a driver; see below.

### Cheap "rainbow" keyboard stays dark?

Lots of budget keyboards with fixed rainbow lighting only light up when the **Scroll Lock** light is on.
Flip **Backlight trick (Scroll Lock)** and it's done; it comes back on at every login.

### Laptop keyboards

A laptop's built-in keyboard backlight shows up as *Built-in keyboard light* with a brightness slider
(no password needed).

## Shortcuts that run stuff

Make a key combo that opens an app, opens a website/folder, types text you use a lot, presses other keys
(`ctrl+c`, `super+e`…) or runs a command. These are your desktop's own custom shortcuts, so they also
show up in *System Settings → Keyboard*. Typing text and pressing keys need `xdotool`
(`install.sh` adds it). Tech Station warns you if a combo is already taken.

## Change what a key does

Pick the keyboard, press **Press the key to change…**, press the key, choose what it should become (or
*Nothing* to switch it off, handy for the Windows key while gaming), **Add**, then **Save changes**.

This uses the system's key database (*hwdb*), so it works everywhere: desktop, games, the login screen,
even a text console, and only for that keyboard. It's stored in
`/etc/udev/hwdb.d/70-jays-tech-station-keys.hwdb`; delete that file (and run
`sudo systemd-hwdb update`) to undo everything by hand. If a key isn't recognised, the dialog's
*read it straight from the keyboard* button reads its exact code (one key press, then it stops).

## Quick fixes

Caps Lock as Ctrl / Escape / off, Shift cancels Caps Lock, Right Alt for accents (é ü ñ), and a numpad
that always types numbers. These are desktop settings: no password, every keyboard.

---

## Writing a lighting driver

Only needed for keyboards OpenRGB doesn't know. A driver is one Python file:

```python
from keyboards.base import KeyboardDriver

class MyKeyboard(KeyboardDriver):
    name = "Acme K100 RGB"
    ids = [(0x1234, 0xABCD)]      # USB vendor:product (lsusb shows them)
    interface = 1                 # which USB interface takes lighting commands
    caps = {
        "effects": [(0, "Off"), (1, "Static"), (2, "Breathing"), (3, "Wave")],
        "color_effects": [1, 2],  # effects that use the colour you pick
        "speed": (0, 4),
        "brightness": (0, 4),
    }

    def read(self):
        return {}                 # or what's on the keyboard now, if it can tell you

    def apply(self, state):
        # state = {"effect": 1, "colors": [(255, 0, 0)], "speed": 2, "brightness": 4}
        self.send_feature([0x07, 0x01, state["effect"], *state.get("colors", [(0, 0, 0)])[0], 0, 0])

DRIVER = MyKeyboard
```

Copy [examples/keyboard_driver_template.py](examples/keyboard_driver_template.py), save it in
`~/.config/jays-tech-station/keyboards/`, press **Look again**. Tech Station draws the controls from
`caps` and calls `apply()` shortly after each change. For per-key keyboards, add
`"per_key": {"effect": 9, "keys": [("Esc", 0, 0, 0, 1), …]}` (label, LED number, column, row, width)
and the paint editor appears.

**Finding the bytes:** capture what the Windows app sends with Wireshark + USBPcap, change one thing at a
time, and compare. `send_feature()`, `get_feature()`, `write()` and `read_report()` talk to the keyboard
(see `app/hiddev.py`). Press **Allow lighting access** for your keyboard so this works without root.

Got it working? Open a pull request and put it in `app/keyboards/drivers/` so everyone with that keyboard
gets it.
