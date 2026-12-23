"""Hotspot tab on the Wi-Fi page: start/stop, which card, name, password, band/channel, QR code,
who's connected."""
import os

from gi.repository import GdkPixbuf, GLib, Gtk

import hotspot as hs
import netcheck
import sysutil as su
import ui


class HotspotPanel:
    def __init__(self, app):
        self.app = app
        self.st = {"on": False}
        self._timer = None
        self._loading = False
        body = ui.page_box()
        self.widget = ui.scrolled(body)
        self.widget.connect("map", lambda *_: self._start_poll())
        self.widget.connect("unmap", lambda *_: self._stop_poll())

        c, b = ui.card()
        top = Gtk.Box(spacing=14)
        self.dot = ui.label("○", "h1")
        top.pack_start(self.dot, False, False, 0)
        self.head = ui.label("Hotspot is off", "h")
        self.sub = ui.label("", "dim", "small", wrap=True)
        top.pack_start(ui.vbox(self.head, self.sub, gap=2), True, True, 0)
        self.go_btn = ui.button("Start hotspot", self.toggle, "go")
        top.pack_end(self.go_btn, False, False, 0)
        b.pack_start(top, False, False, 0)
        self.body_note = ui.label("", "warnc", "small", wrap=True)
        b.pack_start(self.body_note, False, False, 0)
        body.pack_start(c, False, False, 0)

        row = Gtk.Box(spacing=14)
        # ---- settings
        c, b = ui.card("Settings", "Changes apply when you press Save (the hotspot restarts if it's on, so "
                                   "devices reconnect by themselves).")
        cf = hs.conf()
        self.radio = ui.combo([("auto", "Auto: the card that's free")], "auto")
        b.pack_start(ui.setting_row("Card", self.radio, "The built-in card or a USB adapter. The other one "
                                                       "keeps your internet."), False, False, 0)
        self.ssid = Gtk.Entry(text=cf["ssid"], max_length=32, width_chars=22)
        b.pack_start(ui.setting_row("Name", self.ssid), False, False, 0)
        pw_box = Gtk.Box(spacing=6)
        self.pw = Gtk.Entry(visibility=False, max_length=63, width_chars=18,
                            placeholder_text="made for you on first start")
        self.pw.set_input_purpose(Gtk.InputPurpose.PASSWORD)
        eye = Gtk.ToggleButton(label="👁")
        eye.connect("toggled", lambda w: self.pw.set_visibility(w.get_active()))
        pw_box.pack_start(self.pw, True, True, 0)
        pw_box.pack_start(eye, False, False, 0)
        pw_box.pack_start(ui.button("New", lambda: self.pw.set_text(hs.new_password()),
                                    tip="Make a new random password"), False, False, 0)
        b.pack_start(ui.setting_row("Password", pw_box, "8+ characters. Changing it kicks everyone off until they "
                                                        "rejoin (scan the QR again)."), False, False, 0)
        self.band = ui.combo([("bg", "2.4 GHz (reaches further, works with everything)"),
                              ("a", "5 GHz (faster, shorter range)")], cf["band"], lambda _v: self._fill_channels())
        b.pack_start(ui.setting_row("Band", self.band), False, False, 0)
        self.chan = ui.combo([("0", "Auto")], "0")
        ch_box = Gtk.Box(spacing=6)
        ch_box.pack_start(self.chan, False, False, 0)
        ch_box.pack_start(ui.button("Quietest", self.quietest, tip="Scan and pick the least crowded channel"),
                          False, False, 0)
        b.pack_start(ui.setting_row("Channel", ch_box), False, False, 0)
        self.sec = ui.combo([("wpa2", "WPA2 (works with everything)"), ("wpa3", "WPA3 (newer devices only)")],
                            cf["sec"])
        b.pack_start(ui.setting_row("Security", self.sec), False, False, 0)
        self.hidden = ui.switch(cf["hidden"])
        b.pack_start(ui.setting_row("Hidden name", self.hidden, "Doesn't show in Wi-Fi lists; join by QR code. "
                                                                 "Not real security, just less noise."), False, False, 0)
        self.auto = ui.switch(cf["autostart"])
        b.pack_start(ui.setting_row("Start with Tech Station", self.auto, "Comes up at login, when the spare card is "
                                                                       "free."), False, False, 0)
        self.region_row = ui.hideable(ui.hbox(
            ui.label("Linux doesn't know your country yet, so 5 GHz hotspots are blocked.", "warnc", "small",
                     wrap=True),
            self._region_entry(), ui.button("Set my region", self.set_region), expand_first=True))
        b.pack_start(self.region_row, False, False, 0)
        from pages.keys import installed as keys_installed
        btns = [ui.button("Save", self.save, "go")]
        if keys_installed():
            btns.append(ui.button("Phone Keys settings", lambda: self.app.open_page("keys")))
        b.pack_start(ui.hbox(*btns), False, False, 0)
        row.pack_start(c, True, True, 0)

        # ---- QR + clients
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        c, b = ui.card("Join it", "Phone or watch: Wi-Fi settings → the QR icon → scan this.")
        self.qr = Gtk.Image()
        self.qr.set_size_request(220, 220)
        b.pack_start(self.qr, False, False, 0)
        self.qr_note = ui.label("", "dim", "small", wrap=True, sel=True)
        b.pack_start(self.qr_note, False, False, 0)
        right.pack_start(c, False, False, 0)
        row.pack_start(right, False, False, 0)
        body.pack_start(row, False, False, 0)

        c, b = ui.card("Connected")
        self.cl = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        b.pack_start(self.cl, False, False, 0)
        b.pack_start(ui.label("Devices here get internet through this PC. With the firewall on (Network safety), "
                              "they can reach the internet and Phone Keys, nothing else on the PC. If they get no "
                              "internet while a VPN is on, that's usually the VPN's kill switch.", "dim", "small",
                              wrap=True), False, False, 0)
        body.pack_start(c, False, False, 0)
        self._fill_channels()

    # ------------------------------------------------------------ polling
    def _start_poll(self):
        self.refresh(full=True)
        if not self._timer:
            self._timer = GLib.timeout_add(4000, lambda: (self.refresh(), True)[1])

    def _stop_poll(self):
        if self._timer:
            GLib.source_remove(self._timer)
            self._timer = None

    def refresh(self, full=False):
        def work():
            st = hs.status()
            res = {"st": st, "clients": hs.clients(st.get("dev")) if st["on"] else []}
            if full:
                res.update(rads=hs.radios(), pw=hs.password(), region=hs.region())
                if su.conf_get("hotspot") is None:  # first time: start from what the hotspot already is
                    nm = hs.read_connection()
                    if nm:
                        c = hs.conf()
                        c.update(nm)
                        hs.save_conf(c)
                        res["reload"] = True
            return res
        su.background(work, self._got)

    def _got(self, r):
        if isinstance(r, Exception):
            return
        self.st = st = r["st"]
        if r.get("reload"):
            GLib.idle_add(lambda: (self.load_form(), False)[1])
        cf = hs.conf()
        if "rads" in r:
            self.rads = r["rads"]
            cur = self.radio.get_active_id() or cf["radio"]
            self._loading = True
            self.radio.remove_all()
            self.radio.append("auto", "Auto: the card that's free")
            for rd in self.rads:
                what = (f"carrying your internet ({rd['conn']})" if rd["internet"] else
                        "hosting the hotspot" if rd["conn"] == hs.CON else
                        "parked by Wi-Fi Hub, free" if rd["state"].startswith("unmanaged") else
                        "free" if rd["state"] != "unavailable" else "switched off")
                if not rd["ap"]:
                    what += ", can't host"
                self.radio.append(rd["dev"], f"{rd['name']} ({rd['dev']}): {what}")
            self.radio.set_active_id(cur if any(cur == x for x in ["auto"] + [x["dev"] for x in self.rads]) else "auto")
            self._loading = False
            if r.get("pw") and not self.pw.get_text():
                self.pw.set_text(r["pw"])
            self.region = r.get("region", "")
            self._fill_channels()
        on = st["on"]
        self.dot.set_text("●" if on else "○")
        for k in ("ok", "dim"):
            self.dot.get_style_context().remove_class(k)
        self.dot.get_style_context().add_class("ok" if on else "dim")
        self.go_btn.set_label("Stop hotspot" if on else "Start hotspot")
        if on:
            band = "5 GHz" if (st.get("freq") or 0) > 4000 else "2.4 GHz"
            ch = f"channel {st['channel']} ({band})" if st.get("channel") else band
            n = len(r["clients"])
            self.head.set_text(f"“{st.get('ssid')}” is on")
            self.sub.set_text(f"{st.get('name')} card ({st['dev']}) · {ch} · "
                              f"{'WPA3' if st.get('sec') == 'wpa3' else 'WPA2'} · PC at {st.get('ip')} · "
                              f"{n} device{'s' if n != 1 else ''} connected")
        else:
            r2 = hs.pick_radio(cf, getattr(self, "rads", []))
            self.head.set_text("Hotspot is off")
            self.sub.set_text(f"Starts on the {r2['name']} card ({r2['dev']})." if r2 else
                              "Both cards are busy: one has to stay on your internet, the other hosts the hotspot.")
        self.body_note.set_visible(on and netcheck.firewall_on() and not su.conf_get("fw_hotspot_rules"))
        self.body_note.set_text("The firewall is on with older rules that can block hotspot devices from getting an "
                                "address. Press Start/Save once more and allow the password prompt to fix it.")
        self._fill_clients(r["clients"])
        self._update_qr()

    def _fill_channels(self):
        band = self.band.get_active_id()
        cur = self.chan.get_active_id() or str(hs.conf()["channel"])
        rads = getattr(self, "rads", [])
        r = hs.pick_radio(self._form(), rads) if rads else None
        allowed = (r["ch5"] if r else []) if band == "a" else hs.CH24
        self.chan.remove_all()
        self.chan.append("0", "Auto")
        for ch in (allowed if band == "a" else hs.CH24):
            self.chan.append(str(ch), f"Channel {ch}")
        self.chan.set_active_id(cur if cur in ["0"] + [str(c) for c in allowed] else "0")
        blocked = band == "a" and bool(rads) and r is not None and not r["ch5"]
        self.region_row.set_visible(blocked)

    def _fill_clients(self, cl):
        for ch in self.cl.get_children():
            self.cl.remove(ch)
        if not self.st["on"]:
            self.cl.pack_start(ui.label("Hotspot is off.", "dim"), False, False, 0)
        elif not cl:
            self.cl.pack_start(ui.label("Nobody yet.", "dim"), False, False, 0)
        for c in cl:
            sig = c.get("signal")
            bars = "▂▄▆█"[:max(1, min(4, (sig + 95) // 10))] if sig is not None else ""
            mins = (c.get("connected_s") or 0) // 60
            since = f"{mins // 60} h {mins % 60} min" if mins >= 60 else f"{mins} min"
            name = c.get("name") or "Unnamed device"
            self.cl.pack_start(ui.hbox(
                ui.vbox(ui.label(name, "b"), ui.label(f"{c.get('ip') or 'no address yet'} · {c['mac']} · on for "
                                                      f"{since}", "dim", "small"), gap=0),
                ui.label(f"{bars} {sig} dBm" if sig is not None else "", "small"),
                ui.label(f"↓{su.human(c.get('tx', 0))} ↑{su.human(c.get('rx', 0))}", "dim", "small"),
                expand_first=True), False, False, 0)
        self.cl.show_all()

    def _update_qr(self):
        ssid, pw = self.ssid.get_text().strip(), self.pw.get_text()
        if self.st["on"]:
            ssid = self.st.get("ssid") or ssid
        key = (ssid, pw, self.hidden.get_active(), self.sec.get_active_id())
        if getattr(self, "_qr_key", None) == key:
            return
        self._qr_key = key
        if not pw:
            self.qr.clear()
            self.qr_note.set_text("Start the hotspot once and its QR code shows up here.")
            return
        png = hs.qr_png(hs.qr_text(*key))
        if png:
            loader = GdkPixbuf.PixbufLoader.new_with_type("png")
            loader.write(png)
            loader.close()
            pb = loader.get_pixbuf()
            if pb.get_width() > 240:
                pb = pb.scale_simple(240, 240, GdkPixbuf.InterpType.NEAREST)
            self.qr.set_from_pixbuf(pb)
            self.qr_note.set_text(f"Or type it in: {ssid}  ·  password {pw}")
        else:
            self.qr.clear()
            self.qr_note.set_text(f"(Install qrencode for the QR code: run install.sh.)\nName: {ssid}\nPassword: {pw}")

    # ------------------------------------------------------------ actions
    def _form(self):
        return {"ssid": self.ssid.get_text().strip() or hs.DEFAULT_SSID, "band": self.band.get_active_id() or "bg",
                "channel": int(self.chan.get_active_id() or 0), "hidden": self.hidden.get_active(),
                "sec": self.sec.get_active_id() or "wpa2", "radio": self.radio.get_active_id() or "auto",
                "autostart": self.auto.get_active()}

    def _fw_rules(self):
        ensure_firewall()

    def load_form(self):
        """Put the saved settings back into the form (after the tray menu changed them)."""
        cf = hs.conf()
        self._loading = True
        try:
            self.ssid.set_text(cf["ssid"])
            self.band.set_active_id(cf["band"])
            self.sec.set_active_id(cf["sec"])
            self.hidden.set_active(cf["hidden"])
            self.auto.set_active(cf["autostart"])
            self.radio.set_active_id(cf["radio"]) or self.radio.set_active_id("auto")
            self._fill_channels()
            self.chan.set_active_id(str(cf["channel"])) or self.chan.set_active_id("0")
        finally:
            self._loading = False
        self._qr_key = None
        self.refresh(full=True)

    def toggle(self):
        if self.st["on"]:
            self.app.say("Stopping the hotspot…")
            su.background(hs.stop, self._done)
        else:
            self._start()

    def save(self):
        if self.st["on"]:
            return self._start()  # restart with the new settings
        if self._check():
            hs.save_conf(self._form())
            self._qr_key = None
            self._update_qr()
            self.app.say("Saved. Used next time you start the hotspot.")

    def _check(self):
        pw = self.pw.get_text()
        if pw and not 8 <= len(pw) <= 63:
            self.app.say("The password needs 8 to 63 characters.")
            return False
        return True

    def _start(self):
        if not self._check():
            return
        c = self._form()
        pw = self.pw.get_text()
        hs.save_conf(c)
        self._qr_key = None
        self.app.say("Starting the hotspot…" if not self.st["on"] else "Restarting the hotspot with the new settings…")
        self.go_btn.set_sensitive(False)

        def work():
            self._fw_rules()
            return hs.start(c, pw or None)
        su.background(work, self._done)

    def _done(self, res):
        self.go_btn.set_sensitive(True)
        ok, msg = res if isinstance(res, tuple) else (False, str(res))
        self.app.say(msg)
        self._qr_key = None
        self.refresh(full=True)

    def quietest(self):
        from pages import channels
        band = self.band.get_active_id()
        rads = getattr(self, "rads", [])
        scan_dev = next((r["dev"] for r in rads if r["internet"]), None) or next(
            (r["dev"] for r in rads if not r["state"].startswith(("unmanaged", "unavailable"))), None)
        if not scan_dev:
            return self.app.say("Need a card that's on to scan with.")
        self.app.say("Scanning for the quietest channel…")

        def done(nets):
            if isinstance(nets, Exception) or not nets:
                return self.app.say("The scan came back empty.")
            best, why = channels.recommend(nets)["5" if band == "a" else "2.4"]
            if best and self.chan.set_active_id(str(best)):
                self.app.say(why + " Press Save to use it.")
            else:
                self.app.say(why + " That channel isn't allowed on this card; left it on Auto.")
        su.background(lambda: channels.scan(scan_dev), done)

    def set_region(self):
        def done(res):
            self.app.say(res[1] if isinstance(res, tuple) else str(res))
            self.refresh(full=True)
        cc = self.cc.get_text().strip().upper()
        if not (len(cc) == 2 and cc.isalpha()):
            return self.app.say("Type your country's 2-letter code (US, GB, DE, CA…).")
        su.background(lambda: su.helper("wifi-region", cc), done)

    def _region_entry(self):
        import locale
        loc = (locale.getlocale()[0] or os.environ.get("LANG", "")).split(".")[0]
        guess = loc.split("_")[1][:2].upper() if "_" in loc else ""
        self.cc = Gtk.Entry(text=guess, max_length=2, width_chars=3, placeholder_text="US")
        self.cc.set_tooltip_text("Your country's 2-letter code: it decides which Wi-Fi channels are legal")
        return self.cc


def ensure_firewall():
    """Older Tech Station firewall rules didn't let hotspot devices get an address: refresh them once."""
    if netcheck.firewall_on() and not su.conf_get("fw_hotspot_rules"):
        ok, _msg = su.helper("firewall", "on")
        if ok:
            su.conf_set("fw_hotspot_rules", 2)


def qr_pixbuf(size=260):
    """(pixbuf or None, ssid, password) for joining the hotspot as it's set up now."""
    c = hs.conf()
    st = hs.status()
    ssid = st.get("ssid") or c["ssid"]
    pw = hs.password()
    if not pw:
        return None, ssid, ""
    png = hs.qr_png(hs.qr_text(ssid, pw, c["hidden"], st.get("sec") or c["sec"]))
    if not png:
        return None, ssid, pw
    loader = GdkPixbuf.PixbufLoader.new_with_type("png")
    loader.write(png)
    loader.close()
    pb = loader.get_pixbuf()
    return pb.scale_simple(size, size, GdkPixbuf.InterpType.NEAREST), ssid, pw


def qr_window():
    """A little window with the join QR code, for the tray menu."""
    pb, ssid, pw = qr_pixbuf()
    win = Gtk.Window(title=f"Join {ssid}")
    win.set_keep_above(True)
    win.set_position(Gtk.WindowPosition.MOUSE)
    win.set_resizable(False)
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    box.set_border_width(18)
    if pb:
        box.pack_start(Gtk.Image.new_from_pixbuf(pb), False, False, 0)
    elif not pw:
        box.pack_start(ui.label("Start the hotspot once and its QR code shows up here.", wrap=True), False, False, 0)
    else:
        box.pack_start(ui.label("(Install qrencode for the QR code: run install.sh.)", "dim", "small"), False, False, 0)
    if pw:
        box.pack_start(ui.label("Phone or watch: Wi-Fi settings → QR icon → scan.", "dim", "small", x=0.5),
                       False, False, 0)
        box.pack_start(ui.label(f"{ssid}\n{pw}", "mono", sel=True, x=0.5), False, False, 0)
    close = ui.button("Close", win.destroy)
    box.pack_start(close, False, False, 0)
    win.add(box)
    win.connect("key-press-event", lambda w, e: (w.destroy(), True)[1] if e.keyval == 65307 else False)
    win.show_all()
    close.grab_focus()  # not the password label (it would show up selected)
    return win


def autostart(app):
    """Called once at Tech Station start-up: bring the hotspot up if you asked for that."""
    c = hs.conf()
    if not c["autostart"] or hs.status()["on"]:
        return
    ensure_firewall()
    ok, msg = hs.start(c)
    if ok:
        GLib.idle_add(lambda: (app.say(msg), False)[1])

