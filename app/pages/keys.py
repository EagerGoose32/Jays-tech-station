"""Phone Keys page: receiver status, PIN, transports, private hotspot."""
import json
import os
import time

from gi.repository import Gtk

import sysutil as su
import ui

PK = os.path.join(su.HOME, ".local", "share", "phone-keys")
RECEIVER = os.path.join(PK, "phonekeys.py")
STATUS = os.path.join(su.HOME, ".cache", "phone-keys", "status.json")
CONF = os.path.join(su.HOME, ".config", "phone-keys", "config.json")


def installed():
    return bool(su.FAKE) or os.path.exists(RECEIVER)


def jread(p):
    if su.FAKE:
        p = os.path.join(su.FAKE, "fs", p.lstrip("/"))
    try:
        with open(p) as f:
            return json.load(f)
    except Exception:  # noqa: BLE001
        return None


def receiver():
    """What the PC's half of Phone Keys last said (it writes that down every 3 seconds). None: it isn't running."""
    st = jread(STATUS)
    fresh = isinstance(st, dict) and time.time() - st.get("time", 0) < 15
    return st if fresh and (su.FAKE or os.path.exists(f"/proc/{st.get('pid')}")) else None


def where_to_type():
    """(title, what to do) when you're at a text box without a keyboard."""
    if not installed():
        return "Your phone can be the keyboard", "Get the Phone Keys add-on: Settings → Tools & add-ons."
    st = receiver()
    if st is None:
        return "Phone Keys isn't running", "Press Restart receiver on the Phone Keys page."
    phones = list(dict.fromkeys((st.get("clients") or {}).values()))
    if phones:
        return "Type on your phone", f"{', '.join(phones)} is connected. Open the app and tap ⌨ Keyboard."
    return "Check your phone", "Open the Phone Keys app and tap Connect, then type there. (Older ones are called Mothership Keys.)"


def in_short():
    """The same for a small tile on Home."""
    st = receiver()
    if st is None:
        return "Not running"
    phones = list(dict.fromkeys((st.get("clients") or {}).values()))
    return f"{phones[0]} connected" if phones else "Tap Connect on your phone"


def phonekeys(*args):
    return su.run(["python3", RECEIVER, *args], timeout=20)


class KeysPage(ui.Page):
    id = "keys"
    title = "Phone Keys"
    icon = "input-keyboard"
    poll_ms = 3000

    def __init__(self, app):
        super().__init__(app)
        self.header("Phone Keys", "Your Android phone as a keyboard, touchpad and remote for this PC.")
        self.installed = installed()
        if not self.installed:
            self.body.pack_start(ui.label("The Phone Keys receiver isn't installed. In the Tech Station folder run:  "
                                          "bash install.sh --with phone-keys", "warn", wrap=True, sel=True),
                                 False, False, 0)
            return
        c, b = ui.card("Receiver")
        self.run_lbl = ui.label("", "b")
        self.who = ui.label("", "dim", wrap=True)
        b.pack_start(self.run_lbl, False, False, 0)
        b.pack_start(self.who, False, False, 0)
        b.pack_start(ui.hbox(ui.button("Restart receiver", lambda: self._cmd("restart")),
                             ui.button("Stop", lambda: self._cmd("stop"))), False, False, 0)
        self.body.pack_start(c, False, False, 0)

        c, b = ui.card("PIN", "The app asks for this once. Make a new one if someone else saw it.")
        self.pin = ui.label("••••••", "big", "mono")
        self.show = Gtk.ToggleButton(label="Show")
        self.show.connect("toggled", lambda *_: self._pin())
        b.pack_start(ui.hbox(self.pin, self.show, ui.button("New PIN", self.new_pin)), False, False, 0)
        self.body.pack_start(c, False, False, 0)

        cfg = jread(CONF) or {}
        c, b = ui.card("How the phone connects")
        self.sw_bt = ui.switch(cfg.get("bt", True), lambda v: self._cmd("bt", "on" if v else "off"))
        b.pack_start(ui.setting_row("Bluetooth", self.sw_bt, "Nothing touches the Wi-Fi network you're on."), False, False, 0)
        self.sw_usb = ui.switch(cfg.get("usb", True), lambda v: self._cmd("usb", "on" if v else "off"))
        b.pack_start(ui.setting_row("USB cable", self.sw_usb, "adb reverse, set up automatically."), False, False, 0)
        self.wifi = ui.combo([("off", "Off"), ("hotspot", "Private hotspot only"),
                              ("lan", "Every network (only on Wi-Fi you trust)")], cfg.get("wifi", "hotspot"),
                             lambda v: self._cmd("wifi", v))
        b.pack_start(ui.setting_row("Wi-Fi", self.wifi), False, False, 0)
        self.body.pack_start(c, False, False, 0)

        c, b = ui.card("Private hotspot", "A Wi-Fi network just for your devices, hosted on whichever Wi-Fi "
                                          "card isn't carrying your internet. Needs two Wi-Fi cards (e.g. built-in "
                                          "+ a USB adapter), or a wired connection.")
        b.pack_start(ui.hbox(ui.button("Start / stop it", self._hotspot, "go"),
                             ui.button("Show QR code", self._qr),
                             ui.button("All hotspot settings", self.app.open_hotspot)), False, False, 0)
        self.body.pack_start(c, False, False, 0)

    def _pin(self):
        cfg = jread(CONF) or {}
        self.pin.set_text(str(cfg.get("pin", "?")) if self.show.get_active() else "••••••")

    def new_pin(self):
        if ui.confirm(self.app.win, "Make a new PIN?", "Your phone will need the new one before it can "
                                                      "connect again.", "New PIN"):
            self._cmd("new-pin")
            self.show.set_active(True)
            self._pin()

    def _cmd(self, *args):
        def done(res):
            rc, out, err = res if isinstance(res, tuple) else (1, "", str(res))
            line = (out.strip() or err.strip()).splitlines()
            self.status(line[-1] if line else "Done.")
            self.refresh()
        su.background(lambda: phonekeys(*args), done)

    def _hotspot(self):
        import hotspot as hs
        from pages.hotspot import ensure_firewall
        self.status("Working on the hotspot…")

        def work():
            if hs.status()["on"]:
                return hs.stop()
            ensure_firewall()
            return hs.start(hs.conf())
        su.background(work, lambda r: self.status(r[1] if isinstance(r, tuple) else str(r)))

    def _qr(self):
        from pages.hotspot import qr_window
        qr_window()

    def refresh(self):
        if not self.installed:
            return
        st = alive = receiver()
        self.run_lbl.set_text("● Receiver running" if alive else "○ Receiver isn't running")
        self.run_lbl.get_style_context().add_class("ok" if alive else "bad")
        self.run_lbl.get_style_context().remove_class("bad" if alive else "ok")
        if alive:
            cl = st.get("clients") or {}
            tcp = ", ".join(st.get("listening_tcp") or []) or "nothing"
            self.who.set_text(f"Connected: {', '.join(f'{n} ({c.split(':')[0]})' for c, n in cl.items()) or 'nobody'}"
                              f"\nBluetooth: {st.get('bluetooth')}\nListening on: {tcp}")
        else:
            self.who.set_text("Press Restart receiver.")
        self._pin()
