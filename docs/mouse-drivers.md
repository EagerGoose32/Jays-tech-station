# Writing a mouse driver

Lots of gaming mice only come with a Windows app for DPI, buttons and lighting. On Linux the mouse still *works*, but you can't change those extras. A Tech Station mouse driver fixes that for one model, and once it's in this repo, everyone with that mouse gets it.

You don't need to be an expert. If you can read a bit of Python and are patient, you can do this.

## 1. Find your mouse's IDs

Plug the mouse in and run:

```bash
lsusb
```

Find its line, e.g. `Bus 003 Device 007: ID 04d9:fc55 Holtek Semiconductor, Inc. USB Gaming Mouse`. The two numbers after `ID` are the **vendor** and **product** IDs (`0x04D9`, `0xFC55`).

The Mouse page also lists mice it has no driver for, with their IDs.

## 2. Find out what it speaks

Most mice take their settings as small **HID reports** (a few bytes each). Three ways to learn them, easiest first:

1. **Someone already did it.** Search GitHub for your mouse's name plus "linux" or "protocol", or check [libratbag](https://github.com/libratbag/libratbag) / [OpenRGB](https://gitlab.com/CalcProgrammer1/OpenRGB): if your mouse is supported there, the bytes are in their source. (Mind the licenses: copy the *facts* — which bytes mean what — and write your own code.)
2. **Watch the Windows app.** In a Windows VM or on a Windows PC, capture USB traffic with Wireshark + USBPcap while you change one setting at a time in the official app. Each change shows up as a `SET_REPORT` with a few bytes; note which byte changes.
3. **Read the HID descriptor.** `sudo usbhid-dump -d 04d9:fc55` shows which report IDs and sizes the mouse accepts.

Change **one thing at a time** and write it down. Most mice keep settings in flash memory; don't spam writes in a loop.

## 3. Write the driver

Copy the template and fill in the TODOs:

```bash
mkdir -p ~/.config/jays-tech-station/mice
cp docs/examples/mouse_driver_template.py ~/.config/jays-tech-station/mice/my_mouse.py
```

A driver is a class based on `MouseDriver` (see [`app/mice/base.py`](../app/mice/base.py)) plus one line, `DRIVER = YourClass`.

| Part | What it's for |
|---|---|
| `name`, `ids`, `interface` | How Tech Station recognizes the mouse. `interface` is the USB interface number that takes settings (many mice have 2–3; try each). |
| `caps` | What the mouse can do. Each key turns on a section of the automatic page: `dpi`, `polling`, `led`, `buttons`. Put settings that apply instantly in `live`. |
| `read()` | Ask the mouse what it's set to, return a dict shaped like `caps`. Return `{}` if your mouse can't be read back; the page starts from defaults. |
| `apply(changes)` | Write the changed parts to the mouse. |
| `panel(page)` *(optional)* | Return your own page instead of the automatic one. See [`app/mice/venus/`](../app/mice/venus/) for a full example with a clickable drawing of the mouse. |

Inside `read()`/`apply()` the mouse is already open. Helpers:

* `self.send_feature(bytes)` — HID feature report (first byte = report ID)
* `self.get_feature(report_id, size)` — read a feature report back
* `self.write(bytes)` / `self.read_report(size)` — plain output / input reports

## 4. Try it

Open Tech Station → **Mouse** → **Look again**. Your mouse should show up with a settings card.

* **"Allow access"** button? Press it (adds a permission rule for your mouse's IDs), then unplug and replug the mouse.
* Nothing shows? Run Tech Station from a terminal (`tech-station`) and look for `your mouse driver … failed to load:` with the error.

## 5. Share it

Move your file into `app/mice/` (single file, or a folder with `__init__.py` for bigger ones), add your mouse to the "Supported so far" line in the README, and open a pull request. Please mention what you tested (which settings, which firmware) and anything that didn't work yet.

**Golden rule:** never write something you haven't confirmed. A wrong byte to the wrong address can confuse the mouse until you reset it with the official app. If you're not sure about a setting, leave it out of `caps`.
