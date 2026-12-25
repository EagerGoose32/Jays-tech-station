"""Bluetooth devices: who's there, their battery, and connecting, pairing and forgetting them. Talks to BlueZ (Linux's
Bluetooth service) over its own D-Bus connection, so searching here can't trip over a Wardriving or Scan Lab scan.

No windows in here: the page passes in what to ask you when a device wants a PIN."""
import json
import os
import re
import time

from gi.repository import Gio, GLib

import gadgets
import sysutil as su
import wardrive as wd

DEV, ADAPTER, PROPS = "org.bluez.Device1", "org.bluez.Adapter1", "org.freedesktop.DBus.Properties"
AGENT_PATH = "/io/github/eagergoose32/jaystechstation/agent"
ICONS = {"audio-headset": "🎧", "audio-headphones": "🎧", "audio-card": "🔊", "phone": "📱", "input-tablet": "🖊",
         "input-gaming": "🎮", "input-mouse": "🖱", "input-keyboard": "⌨", "computer": "💻", "watch": "⌚", "printer": "🖨"}
SOUND = ("0000110b", "0000111e", "0000110d", "00001108")  # speakers, headsets: things that play sound

AGENT_XML = """<node><interface name='org.bluez.Agent1'>
<method name='Release'/><method name='Cancel'/>
<method name='RequestPinCode'><arg type='o' direction='in'/><arg type='s' direction='out'/></method>
<method name='DisplayPinCode'><arg type='o' direction='in'/><arg type='s' direction='in'/></method>
<method name='RequestPasskey'><arg type='o' direction='in'/><arg type='u' direction='out'/></method>
<method name='DisplayPasskey'><arg type='o' direction='in'/><arg type='u' direction='in'/><arg type='q' direction='in'/></method>
<method name='RequestConfirmation'><arg type='o' direction='in'/><arg type='u' direction='in'/></method>
<method name='RequestAuthorization'><arg type='o' direction='in'/></method>
<method name='AuthorizeService'><arg type='o' direction='in'/><arg type='s' direction='in'/></method>
</interface></node>"""

_bus = None


def bus():
    """Our own line to the system bus. BlueZ keeps one search per connection."""
    global _bus
    if _bus is None or _bus.is_closed():
        F = Gio.DBusConnectionFlags
        _bus = Gio.DBusConnection.new_for_address_sync(
            Gio.dbus_address_get_for_bus_sync(Gio.BusType.SYSTEM, None),
            F.AUTHENTICATION_CLIENT | F.MESSAGE_BUS_CONNECTION, None, None)
    return _bus


def call(path, iface, method, args=None, timeout=20):
    if su.FAKE:
        return None
    return bus().call_sync("org.bluez", path, iface, method, args, None, Gio.DBusCallFlags.NONE, int(timeout * 1000), None)


def set_prop(path, iface, prop, variant):
    call(path, PROPS, "Set", GLib.Variant("(ssv)", (iface, prop, variant)), 6)


def objects():
    if su.FAKE:
        try:
            with open(os.path.join(su.FAKE, "bluez.json")) as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}
    return call("/", "org.freedesktop.DBus.ObjectManager", "GetManagedObjects", timeout=4).unpack()[0]


# ------------------------------------------------------------------ making sense of a device
def known(d):
    """Paired in any sense. Newer BlueZ (5.70+) can report a bonded watch or LE device as
    Paired: no / Bonded: yes after a reboot, so 'Paired' alone hides it."""
    return bool(d.get("Paired") or d.get("Bonded") or d.get("Trusted") or d.get("Connected"))


def has_name(d):
    """BlueZ makes up a name from the address (AA-BB-CC-…) when a device doesn't give one."""
    n = d.get("Name") or ""
    return bool(n) and n.replace("-", ":").upper() != (d.get("Address") or "").upper()


def name_of(d):
    n = d.get("Alias") or d.get("Name") or d.get("Address") or "?"
    return "DualShock 4" if n == "Wireless Controller" else n


def icon_of(d):
    if d.get("Alias") == "Wireless Controller" or d.get("Name") == "Wireless Controller":
        return "🎮"
    if d.get("Icon") in ICONS:
        return ICONS[d["Icon"]]
    cls, app = d.get("Class") or 0, d.get("Appearance") or 0
    if (cls >> 8) & 0x1F == 7 or 0x00C0 <= app <= 0x00C7 or "watch" in name_of(d).lower():
        return "⌚"
    if (cls >> 8) & 0x1F == 2:
        return "📱"
    kind = gadgets.identify(d).get("kind")
    return gadgets.KIND_EMOJI.get(kind, "🔹") if kind != "other" else "🔹"


# the same things as drawings in app/icons, for places that don't use emoji
DRAWN = {"🎧": "headphones", "🔊": "speaker", "📱": "smartphone", "🎮": "gamepad-2", "🖱": "mouse", "⌨": "keyboard", "💻": "laptop",
         "⌚": "watch", "🖨": "printer", "🖊": "pen-tool"}


def drawing_of(d):
    return DRAWN.get(icon_of(d), "bluetooth")


def battery_text(parts):
    """'80%', '80% ⚡' or 'Left 80% · Right 75%'."""
    return " · ".join((f"{name} " if len(parts) > 1 else "") + f"{pct}%" + (" ⚡" if charging else "") for name, pct, charging in parts)


def plays_sound(d):
    return any(str(u).lower().startswith(SOUND) for u in d.get("UUIDs") or []) or str(d.get("Icon", "")).startswith("audio")


def pad_power(mac):
    """Controllers and some keyboards and mice: the kernel knows their battery even when BlueZ doesn't. (%, "Charging", "Full" or
    "Discharging"), or None."""
    m = mac.lower()
    for s in su.listdir("/sys/class/power_supply") if m else ():
        if m in s.lower() or m.replace(":", "") in s.lower() or m.replace(":", "_") in s.lower():
            cap = su.read(f"/sys/class/power_supply/{s}/capacity").strip()
            if cap.isdigit():
                return int(cap), su.read(f"/sys/class/power_supply/{s}/status").strip()
    return None


def battery(d, percent=None):
    """[(part, %, charging)], from whoever knows: BlueZ, the kernel, or what the device broadcasts."""
    p = pad_power(d.get("Address") or "") if d.get("Connected") else None
    if percent is not None:  # BlueZ only ever says how full it is
        return [("Battery", int(percent), bool(p) and p[1] == "Charging")]
    if p:
        return [("Battery", p[0], p[1] == "Charging")]
    return list(gadgets.identify(d).get("battery") or [])


def is_ds4(d):
    return d.get("Name") == "Wireless Controller" or bool(re.search(r"v054Cp(05C4|09CC)", d.get("Modalias") or "", re.I))


def ds4_on_usb():
    """Is a DualShock 4 on one of this PC's own USB ports? One that charges while this says no is on a charger."""
    base = "/sys/bus/usb/devices"
    return any(su.read(f"{base}/{u}/idVendor").strip() == "054c" and su.read(f"{base}/{u}/idProduct").strip() in ("05c4", "09cc")
               for u in su.listdir(base) if ":" not in u)


def power_line(d, parts):
    """'Charging from a USB charger · 45%', or '' if it isn't on a cable or we can't tell."""
    p = pad_power(d.get("Address") or "") if d.get("Connected") else None
    if not p or p[1] not in ("Charging", "Full"):
        return ""
    where = "" if not is_ds4(d) else "this PC" if ds4_on_usb() else "a USB charger"
    if p[1] == "Full":
        return "Full" + (f", still on {where.replace('this PC', 'the cable')}" if where else "")
    return "Charging" + (f" from {where}" if where else "") + f" · {parts[0][1] if parts else p[0]}%"


def radios(objs):
    """{path: {name, address, on, busy}} for each Bluetooth radio in this PC."""
    out = {}
    for path, ifs in sorted(objs.items()):
        a = ifs.get(ADAPTER)
        if a:
            hci = path.rsplit("/", 1)[-1]
            usb = su.bus_of(f"/sys/class/bluetooth/{hci}/device") == "usb" and not wd._internal_usb(hci)
            out[path] = {"name": "USB adapter" if usb else "Built-in", "address": a.get("Address", ""),
                         "on": bool(a.get("Powered")), "searching": bool(a.get("Discovering"))}
    return out


def devices(objs):
    """(yours, others): each a list of (path, properties, battery parts). Yours: connected first, then by name.
    Others: things in range you haven't paired, strongest signal first."""
    mine, other = [], []
    for path, ifs in objs.items():
        d = ifs.get(DEV)
        if not d:
            continue
        row = (path, d, battery(d, (ifs.get("org.bluez.Battery1") or {}).get("Percentage")))
        if known(d):
            mine.append(row)
        elif d.get("RSSI") is not None:
            other.append(row)
    mine.sort(key=lambda r: (not r[1].get("Connected"), name_of(r[1]).lower()))
    other.sort(key=lambda r: (not has_name(r[1]), -r[1]["RSSI"]))
    return mine, other


# ------------------------------------------------------------------ what went wrong, in English
WRONG = [
    (r"page-timeout|host is down|page timeout|no route to host|le-connection-abort-by-local|connection-timeout|did not receive a reply|"
     r"timeout was reached", "No answer. Is it on, charged and nearby? If it's connected to something else (like your phone), "
                             "disconnect it there first."),
    (r"profile-unavailable|protocol not available|no more profiles", "It answered, but there's nothing on it this PC knows how to "
     "use. If it's headphones or a speaker, the sound system may be stuck: log out and back in, then try again."),
    (r"key-missing|authentication ?failed|authentication ?rejected|refused|le-connection-abort-by-remote", "It turned this PC away. "
     "It has probably forgotten the pairing: press Forget, then put it in pairing mode and add it again."),
    (r"authentication ?cancell?ed", "Pairing was cancelled."),
    (r"authentication ?timeout", "It gave up waiting. Put it in pairing mode again and have another go."),
    (r"inprogress|in progress|busy", "It's already working on that. Give it a few seconds."),
    (r"notready|not ready|resource not ready|adapter-not-powered", "That Bluetooth radio is off. Switch it on under Radios, lower on this page."),
    (r"already ?exists", "It's already paired."),
    (r"does ?not ?exist|unknownobject|unknown object|doesn't exist", "It's gone out of range. Search again."),
    (r"blocked|rfkill", "Bluetooth is switched off for this radio (airplane mode or Wi-Fi Hub's Bluetooth switch)."),
    (r"serviceunknown|not provided by any|name has no owner", "The Bluetooth service isn't running.")]


def explain(err):
    raw = re.sub(r"^.*?GDBus\.Error:org\.(bluez|freedesktop\.DBus)\.Error\.(Failed: )?", "", str(getattr(err, "message", err)))
    text = str(err).lower()
    return next((msg for rx, msg in WRONG if re.search(rx, text)), "") or f"Didn't work: {raw.strip()[:160]}"


# ------------------------------------------------------------------ doing things (none of these on the GTK thread)
def adapter_of(path):
    return path.rsplit("/", 1)[0]


def switch_on(adapter):
    a = objects().get(adapter, {}).get(ADAPTER, {})
    if a and not a.get("Powered"):
        set_prop(adapter, ADAPTER, "Powered", GLib.Variant("b", True))


def connect(path):
    switch_on(adapter_of(path))
    call(path, DEV, "Connect", timeout=40)


def disconnect(path):
    call(path, DEV, "Disconnect", timeout=15)


def forget(path):
    call(adapter_of(path), ADAPTER, "RemoveDevice", GLib.Variant("(o)", (path,)))


def auto_connect(path, on):
    """Trusted devices may reconnect by themselves when they're switched on."""
    set_prop(path, DEV, "Trusted", GLib.Variant("b", on))


def rename(path, name):
    set_prop(path, DEV, "Alias", GLib.Variant("s", name.strip()[:60]))  # empty = its own name again


def search(adapter, on, kind="auto"):
    """kind: "bredr" looks for classic Bluetooth only, which is all a controller speaks."""
    if on:
        switch_on(adapter)
        try:
            call(adapter, ADAPTER, "SetDiscoveryFilter", GLib.Variant("(a{sv})", ({"Transport": GLib.Variant("s", kind)},)))
        except GLib.Error as e:
            print("bluetooth filter:", e)
        call(adapter, ADAPTER, "StartDiscovery")
    else:
        try:
            call(adapter, ADAPTER, "StopDiscovery")
        except GLib.Error:
            pass  # it had already stopped


def pair(path):
    """Pair, let it reconnect by itself from now on, and connect. The Agent answers any PIN questions meanwhile.
    Raises if pairing fails. If it paired but didn't connect, returns that error instead."""
    try:
        call(path, DEV, "Pair", timeout=90)
    except GLib.Error as e:
        if "AlreadyExists" not in str(e):
            raise
    auto_connect(path, True)
    try:
        call(path, DEV, "Connect", timeout=40)
    except GLib.Error as e:
        return e
    return None


# ------------------------------------------------------------------ a controller that's only half paired
def _half_allowed():
    """Some people let half paired controllers in."""
    return bool(re.search(r"^\s*ClassicBondedOnly\s*=\s*false", su.read("/etc/bluetooth/input.conf"), re.M | re.I))


def _ds4s(objs):
    """([(path, properties)] of every DualShock 4 on every radio, the addresses of those paired for real somewhere)"""
    pads = [(p, i[DEV]) for p, i in sorted(objs.items()) if DEV in i and is_ds4(i[DEV])]
    return pads, {d.get("Address") for _p, d in pads if d.get("Bonded")}


def half_paired(objs):
    """The path of a DualShock 4 that this PC trusts but never really paired with, or None. BlueZ makes those itself when you plug
    one in with USB (its "sixaxis" plugin). Without the cable it then turns away the connection that carries the buttons: "Rejected
    connection from !bonded device". The controller seems to connect, does nothing, and drops out."""
    pads, whole = _ds4s(objs)
    for path, d in pads:
        # (paired for real on another radio? Then this one is a leftover, unless it's the one the controller calls)
        if d.get("Trusted") and d.get("Bonded") is False and (d.get("Connected") or d.get("Address") not in whole):
            # on its cable it works, and some people allow half pairings
            return None if _half_allowed() or ds4_on_usb() else path
    return None


def leftovers(objs):
    """The paths of DualShock 4s that are half paired on one radio and properly paired on another. The half one only gets in the
    way: connecting it calls the controller with the wrong radio, which then turns its buttons away."""
    pads, whole = _ds4s(objs)
    found = {p for p, d in pads if d.get("Trusted") and d.get("Bonded") is False and not d.get("Connected") and d.get("Address") in whole}
    return found if found and not _half_allowed() else set()


def forget_leftover(path):
    """Looks again first, so this can never forget the pairing that works."""
    if path in leftovers(objects()):
        forget(path)


def radios_for_pad(objs):
    """The radios that are on, best first: one that isn't busy with your headphones, then the built-in one."""
    busy = {adapter_of(p) for p, i in objs.items() if DEV in i and i[DEV].get("Connected") and plays_sound(i[DEV])}
    rs = radios(objs)
    return sorted((p for p, r in rs.items() if r["on"]), key=lambda p: (p in busy, rs[p]["name"] == "USB adapter", p))


def _wait(ok, secs, stop):
    end = time.monotonic() + secs
    while time.monotonic() < end and not stop():
        got = ok()
        if got:
            return got
        time.sleep(0.3)
    return None


def pair_again(address, say, stop, agent, secs=30):
    """Forgets a controller on every radio and pairs it properly. Takes a while, so not on the GTK thread. say(text) tells how
    it's going, stop() says whether you gave up. Returns "works", "paired" (but its buttons never came), "unseen" or "stopped".
    Raises if it was there but pairing failed."""
    objs, trouble = objects(), None
    order = radios_for_pad(objs)
    if not order:
        raise RuntimeError("Bluetooth is off. Switch it on first, on the Bluetooth page.")
    for path, i in objs.items():
        if i.get(DEV, {}).get("Address") == address:
            try:
                forget(path)
            except GLib.Error as e:
                print("forget:", e)
    names = {p: "the USB adapter" if r["name"] == "USB adapter" else "the built-in Bluetooth" for p, r in radios(objs).items()}
    for n, radio in enumerate(order):
        say(f"Looking for it with {names[radio]}…" + (" Is it still double-flashing? If not, hold Share + PS again." if n else ""))
        here = lambda r=radio: next((p for p, i in objects().items() if adapter_of(p) == r and i.get(DEV, {}).get("Address") == address), None)  # noqa: E731
        try:
            search(radio, True, "bredr")
            path = _wait(here, secs, stop)
        except GLib.Error as e:
            trouble, path = e, None
        finally:
            search(radio, False)  # searching gets in the way of pairing
        if stop():
            return "stopped"
        if not path:
            continue
        say("Found it. Pairing…")
        agent.expecting = path
        try:
            pair(path)
        except GLib.Error as e:
            trouble = e
            continue
        if not _wait(lambda p=path: objects().get(p, {}).get(DEV, {}).get("Bonded") is not False, 5, stop):
            trouble = RuntimeError("It paired only halfway again.")
            forget(path)
            continue
        say("Paired. Waiting for its buttons…")
        if not _wait(lambda: pad_power(address), 8, stop):
            say("Paired. Now tap PS once, without Share.")
            if not _wait(lambda: pad_power(address), 30, stop):
                return "paired"
        return "works"
    if trouble:
        raise trouble
    return "unseen"


class Agent:
    """Answers BlueZ's questions while pairing. ask(kind, device path, code) runs on the GTK thread and returns
    True / False, or the PIN as text. Kinds: 'confirm' (does it show this code?), 'pin' (type its PIN),
    'show' (type this code on the device), 'allow' (it wants to pair, no code)."""

    def __init__(self, ask):
        self.ask, self.reg, self.expecting = ask, None, None

    def start(self):
        """Call on the GTK thread, so the questions arrive there too."""
        if su.FAKE or self.reg:
            return
        info = Gio.DBusNodeInfo.new_for_xml(AGENT_XML).interfaces[0]
        self.reg = bus().register_object(AGENT_PATH, info, self._asked, None, None)
        try:  # only for pairings started here: the desktop's own agent keeps handling everything else
            call("/org/bluez", "org.bluez.AgentManager1", "RegisterAgent", GLib.Variant("(os)", (AGENT_PATH, "KeyboardDisplay")), 5)
        except GLib.Error as e:
            if "AlreadyExists" not in str(e):
                print("bluetooth agent:", e)

    def stop(self):
        if self.reg:
            try:
                call("/org/bluez", "org.bluez.AgentManager1", "UnregisterAgent", GLib.Variant("(o)", (AGENT_PATH,)), 5)
            except GLib.Error:
                pass
            bus().unregister_object(self.reg)
            self.reg = None

    def _asked(self, _conn, _sender, _path, _iface, method, args, reply):
        a = args.unpack()
        dev = a[0] if a else ""
        no = lambda: reply.return_dbus_error("org.bluez.Error.Rejected", "You said no")  # noqa: E731
        if method in ("Release", "Cancel"):
            self.ask("cancel", "", "")
            return reply.return_value(None)
        if dev != self.expecting:  # not the one you're adding: don't let it in
            return no()
        if method in ("DisplayPinCode", "DisplayPasskey"):
            reply.return_value(None)  # answer first: the code has to stay up while you type it
            return self.ask("show", dev, a[1] if method == "DisplayPinCode" else f"{a[1]:06d}")
        if method == "RequestConfirmation":
            ok = self.ask("confirm", dev, f"{a[1]:06d}")
        elif method in ("RequestAuthorization", "AuthorizeService"):
            ok = True if method == "AuthorizeService" else self.ask("allow", dev, "")
        else:
            pin = self.ask("pin", dev, "")
            if not pin:
                return no()
            if method == "RequestPinCode":
                return reply.return_value(GLib.Variant("(s)", (str(pin)[:16],)))
            if not str(pin).isdigit():
                return no()
            return reply.return_value(GLib.Variant("(u)", (int(pin) % 1000000,)))
        return reply.return_value(None) if ok else no()


class Watcher:
    """Tells you when anything Bluetooth changes, so the page can update right away instead of every few seconds."""

    def __init__(self, changed):
        self.changed, self.subs = changed, []

    def start(self):
        if su.FAKE or self.subs:
            return
        for iface, signal, arg in ((PROPS, "PropertiesChanged", None), ("org.freedesktop.DBus.ObjectManager", "InterfacesAdded", None),
                                   ("org.freedesktop.DBus.ObjectManager", "InterfacesRemoved", None)):
            self.subs.append(bus().signal_subscribe("org.bluez", iface, signal, None, arg, Gio.DBusSignalFlags.NONE,
                                                    lambda *a: self.changed()))

    def stop(self):
        for s in self.subs:
            bus().signal_unsubscribe(s)
        self.subs = []
