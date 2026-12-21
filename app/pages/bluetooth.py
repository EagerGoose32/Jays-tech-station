"""Bluetooth page: which adapter (built-in / USB), paired devices, battery, connect."""
from gi.repository import Gio, GLib, Gtk

import sysutil as su
import ui

ICONS = {"audio-headset": "🎧", "audio-headphones": "🎧", "audio-card": "🔊", "phone": "📱",
         "input-gaming": "🎮", "input-mouse": "🖱", "input-keyboard": "⌨", "computer": "💻", "watch": "⌚"}


def known(d):
    """Paired in any sense. Newer BlueZ (5.70+) can report a bonded watch or LE device as
    Paired: no / Bonded: yes after a reboot, so 'Paired' alone hides it."""
    return bool(d.get("Paired") or d.get("Bonded") or d.get("Trusted") or d.get("Connected"))


def icon_of(d):
    name = (d.get("Alias") or d.get("Name") or "").lower()
    if d.get("Icon") in ICONS:
        return ICONS[d["Icon"]]
    cls, app = d.get("Class") or 0, d.get("Appearance") or 0
    if (cls >> 8) & 0x1F == 7 or 0x00C0 <= app <= 0x00C7 or "watch" in name:  # wearable / watch
        return "⌚"
    if (cls >> 8) & 0x1F == 2:
        return "📱"
    return "•"


def bluez_objects():
    if su.FAKE:
        import json
        import os
        try:
            with open(os.path.join(su.FAKE, "bluez.json")) as f:
                return json.load(f)
        except OSError:
            return {}
    bus = Gio.bus_get_sync(Gio.BusType.SYSTEM)
    r = bus.call_sync("org.bluez", "/", "org.freedesktop.DBus.ObjectManager", "GetManagedObjects",
                      None, GLib.VariantType("(a{oa{sa{sv}}})"), Gio.DBusCallFlags.NONE, 3000, None)
    return r.unpack()[0]


def call(path, iface, method, timeout=20000):
    bus = Gio.bus_get_sync(Gio.BusType.SYSTEM)
    bus.call_sync("org.bluez", path, iface, method, None, None, Gio.DBusCallFlags.NONE, timeout, None)


def set_prop(path, iface, prop, variant):
    bus = Gio.bus_get_sync(Gio.BusType.SYSTEM)
    bus.call_sync("org.bluez", path, "org.freedesktop.DBus.Properties", "Set",
                  GLib.Variant("(ssv)", (iface, prop, variant)), None, Gio.DBusCallFlags.NONE, 5000, None)


def ds4_battery(mac):
    """hid-sony / hid-playstation expose the pad's battery as a power_supply."""
    m = mac.lower()
    for d in su.listdir("/sys/class/power_supply"):
        if m in d.lower() or m.replace(":", "") in d.lower():
            cap = su.read(f"/sys/class/power_supply/{d}/capacity")
            st = su.read(f"/sys/class/power_supply/{d}/status")
            if cap:
                return int(cap), st
    return None


class BluetoothPage(ui.Page):
    id = "bluetooth"
    title = "Bluetooth"
    icon = "bluetooth"
    poll_ms = 4000

    def __init__(self, app):
        super().__init__(app)
        self.header("Bluetooth", "Your two Bluetooth radios and everything paired to them.")
        self.wifi_core = app.embeds.get("wifi_core")

        c, b = ui.card("Which radio", "If you have a USB Bluetooth (or Wi-Fi + Bluetooth) adapter as well as the "
                                      "built-in one, pick which to use. "
                                      "Devices are paired to one radio, so if you switch, pair them again.")
        if self.wifi_core and hasattr(self.wifi_core, "bt_apply"):
            cur = self.wifi_core.load_config().get("bt_mode", "both")
            self.mode = ui.combo([("onboard", "Built-in only (most reliable)"), ("usb", "USB adapter only"),
                                  ("both", "Both on")], cur, self.set_mode)
            b.pack_start(ui.setting_row("Use", self.mode, "Same setting as Wi-Fi Hub's Bluetooth switch."),
                         False, False, 0)
        else:
            b.pack_start(ui.label("Install the Wi-Fi Hub add-on (bash install.sh --with wifi-hub) to switch radios from here.", "dim", "small"), False, False, 0)
        self.adapters = Gtk.Grid(column_spacing=20, row_spacing=6)
        b.pack_start(self.adapters, False, False, 0)
        self.body.pack_start(c, False, False, 0)

        c, b = ui.card("Devices")
        self.devs = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        b.pack_start(self.devs, False, False, 0)
        b.pack_start(ui.label("To pair something new, use your desktop's Bluetooth settings (it needs the pairing PIN "
                              "screen).", "dim", "small"), False, False, 0)
        b.pack_start(ui.hbox(ui.button("Open Bluetooth settings",
                                       lambda: su.run(["sh", "-c", "blueman-manager || cinnamon-settings bluetooth &"],
                                                      timeout=2))), False, False, 0)
        self.body.pack_start(c, False, False, 0)
        self._busy = set()

    def set_mode(self, mode):
        core = self.wifi_core

        def work():
            cfg = core.load_config()
            cfg["bt_mode"] = mode
            core.save_config(cfg)
            return core.bt_apply(mode)

        def done(res):
            ok, msg = res if isinstance(res, tuple) else (False, str(res))
            self.status(msg)
            GLib.timeout_add(1500, lambda: (self.refresh(), False)[1])
        su.background(work, done)

    def refresh(self):
        try:
            objs = bluez_objects()
        except Exception as e:  # noqa: BLE001
            self.status(f"Bluetooth service isn't answering: {e}")
            return
        adapters = {p: v["org.bluez.Adapter1"] for p, v in objs.items() if "org.bluez.Adapter1" in v}
        for ch in self.adapters.get_children():
            self.adapters.remove(ch)
        for i, (path, a) in enumerate(sorted(adapters.items())):
            addr = a.get("Address", "")
            kind = "USB" if su.bus_of(f"/sys/class/bluetooth/{path.rsplit('/', 1)[-1]}/device") == "usb" else "Built-in"
            self.adapters.attach(ui.label(f"{kind} · {a.get('Alias', a.get('Name', ''))}", "b"), 0, i, 1, 1)
            self.adapters.attach(ui.label(addr, "dim", "small", "mono"), 1, i, 1, 1)
            sw = ui.switch(a.get("Powered", False), lambda v, p=path: self._power(p, v))
            self.adapters.attach(sw, 2, i, 1, 1)
        self.adapters.show_all()

        for ch in self.devs.get_children():
            self.devs.remove(ch)
        devs = [(p, v["org.bluez.Device1"], v.get("org.bluez.Battery1", {})) for p, v in objs.items()
                if "org.bluez.Device1" in v and known(v["org.bluez.Device1"])]
        if not devs:
            self.devs.pack_start(ui.label("Nothing paired yet.", "dim"), False, False, 0)
        for path, d, bat in sorted(devs, key=lambda t: (not t[1].get("Connected"), t[1].get("Alias", ""))):
            row = Gtk.Box(spacing=12)
            icon = icon_of(d)
            name = d.get("Alias") or d.get("Name") or d.get("Address")
            if name == "Wireless Controller":
                name, icon = "DualShock 4", "🎮"
            row.pack_start(ui.label(icon, "h"), False, False, 0)
            hci = d.get("Adapter", "").rsplit("/", 1)[-1]
            radio = "USB" if su.bus_of(f"/sys/class/bluetooth/{hci}/device") == "usb" else "built-in"
            how = "paired" if d.get("Paired") else ("bonded" if d.get("Bonded") else "trusted")
            sub = f"{d.get('Address')} · {how} to the {radio} radio"
            if icon == "⌚":
                sub += " · files & settings: Watch page"
            row.pack_start(ui.vbox(ui.label(name, "b"), ui.label(sub, "dim", "small"), gap=0), True, True, 0)
            pct = bat.get("Percentage")
            st = ""
            if pct is None:
                b2 = ds4_battery(d.get("Address", ""))
                if b2:
                    pct, st = b2
            if pct is not None:
                row.pack_start(ui.label(f"{pct}%" + (" ⚡" if st == "Charging" else ""), "b"), False, False, 0)
            conn = d.get("Connected", False)
            row.pack_start(ui.label("connected" if conn else "not connected", "ok" if conn else "dim", "small"),
                           False, False, 0)
            btn = ui.button("Disconnect" if conn else "Connect",
                            lambda p=path, c=conn: self._toggle(p, c), "" if conn else "go")
            btn.set_sensitive(path not in self._busy)
            row.pack_start(btn, False, False, 0)
            self.devs.pack_start(row, False, False, 0)
        self.devs.show_all()

    def _power(self, path, on):
        try:
            set_prop(path, "org.bluez.Adapter1", "Powered", GLib.Variant("b", on))
        except Exception as e:  # noqa: BLE001
            self.status(f"Couldn't switch that radio: {e}")

    def _toggle(self, path, connected):
        self._busy.add(path)
        self.refresh()

        def done(res):
            self._busy.discard(path)
            if isinstance(res, Exception):
                msg = str(res).split(":")[-1].strip()
                self.status(f"Didn't work: {msg}. Is the device on and nearby?")
            self.refresh()
        su.background(lambda: call(path, "org.bluez.Device1", "Disconnect" if connected else "Connect"), done)
