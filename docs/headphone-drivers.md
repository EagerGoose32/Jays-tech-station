# Writing a headphone driver

Most Bluetooth headphones keep noise cancelling, EQ and the rest behind a phone app. On Linux they still *play*, but you can't change those extras. A driver fixes that for one maker or family. It's one Python file, and Tech Station does the rest: it opens the Bluetooth channel, builds the settings page, and handles the battery, multipoint and firmware parts.

The driver to learn from is [`app/headphones/sennheiser.py`](../app/headphones/sennheiser.py) (ACCENTUM Plus and relatives).

## 1. Find the service that takes settings

Pair your headphones, then:

```bash
bluetoothctl devices                      # find the address
bluetoothctl info AA:BB:CC:DD:EE:FF       # lists the services as UUIDs
```

Ordinary audio services have names (`Audio Sink`, `Handsfree`…). The one you want usually says `Vendor specific`. That's your driver's `uuid`.

This works for headphones that use a classic Bluetooth serial channel (RFCOMM), which is most over-ear ones. Bluetooth LE-only models aren't supported yet.

## 2. Find out what it speaks

1. **Someone already did it.** Search GitHub for your model plus "protocol", or look at [Gadgetbridge](https://gadgetbridge.org), which supports many. Mind the licenses: copy the *facts* (which bytes mean what) and write your own code.
2. **Watch the phone app.** On Android: Developer options → *Enable Bluetooth HCI snoop log*, change **one** setting in the app, take a bug report, and open the log in Wireshark.

If messages start with `FF 03`, it's **GAIA**, used by many headphones with a Qualcomm chip. `headphones/gaia.py` already speaks it, so you only need your maker's command numbers.

## 3. Write the driver

```bash
mkdir -p ~/.config/jays-tech-station/headphones
cp docs/examples/headphone_driver_template.py ~/.config/jays-tech-station/headphones/my_headphones.py
```

| Part | What it's for |
|---|---|
| `name`, `uuid` | How Tech Station recognizes them. Override `matches(d)` if several makers share the UUID. |
| `controls` | What the page can show: `switch`, `choice`, `buttons`, `level` or `eq`. List everything the family can do. |
| `on_data(bytes)` | Whatever the headphones send, in pieces of any size. |
| `read()` | Ask for everything, return a dict like `{"battery": 80, "noise": "anc"}`. **Settings you leave out don't show up**, so one driver can cover several models. |
| `set(key, value)` | Change one thing, **read it back**, return the new state. `raise Trouble("why")` in plain English if it didn't take. |
| `eq_bands`, `eq_presets` | Names for the sliders, and ready-made sounds. |
| `connect_device`, `disconnect_device` *(optional)* | Multipoint. See [`base.py`](../app/headphones/base.py). |
| `who` *(optional)* | The devices they know, for the line on Home. Only if your `glance` leaves them out. |
| `firmware_help`, `firmware_links` | How people update them. Tech Station doesn't install headphone firmware: a failed one can kill them. |

If the headphones report changes by themselves (you tapped the ear cup), call `self.changed(new_state)` and the page follows along.

## 4. Try it

Open Tech Station → **Audio** → **Headphones** → **Look again**. Run `tech-station` from a terminal to see errors. Close the phone app first: most headphones allow only one controller at a time.

## 5. Share it

Put your file in `app/headphones/`, add a line to the README, and open a pull request. Say which model and firmware you tested, and what doesn't work yet.

**Golden rules**

* **Never try commands at random.** On some headphones a single wrong one switches them off, wipes every pairing or resets them. Only send what's been documented or recorded.
* **Keep a list of what you may send** (see `ORDERS` in the Sennheiser driver), so a typo can't reach the headphones. Leave factory reset, firmware and power commands off it.
