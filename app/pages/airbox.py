"""The Lab's "Wi-Fi around you": the network you're on, live, and the others you could hear, strongest first."""
import time

from gi.repository import Gtk, Pango

import airwaves as aw
import sysutil as su
import ui

FEW = 6      # networks, until you ask for all of them
AGAIN = 60   # seconds between scans while you're looking


class AirBox(Gtk.Box):
    def __init__(self, app):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.app = app
        self.seen, self.all = None, False
        self._looking = self.scanning = False
        self._scanned = None  # never
        self.scan_btn = ui.cls(ui.button("Scan", self.scan, tip="Listen again. Takes about 15 seconds"), "quiet")
        more = ui.cls(ui.button("Open Wi-Fi", lambda: app.open_page("network")), "quiet")
        self.pack_start(ui.hbox(ui.label("Wi-Fi around you", "h"), self.scan_btn, more, expand_first=True), False, False, 0)
        card, inside = ui.card()
        inside.set_spacing(12)
        # the one you're on
        self.name, self.line = ui.label("", "b", "mid"), ui.label("", "dim", "small")
        self.name.set_ellipsize(Pango.EllipsizeMode.END)
        self.dbm = ui.label("", "mid", x=1.0)
        text = ui.vbox(self.name, self.line, gap=1)
        top = Gtk.Box(spacing=14)
        top.pack_start(ui.Icon("wifi", 26), False, False, 0)
        top.pack_start(text, True, True, 0)
        top.pack_end(self.dbm, False, False, 0)
        self.bar = ui.level(0)
        inside.pack_start(top, False, False, 0)
        inside.pack_start(ui.hideable(self.bar), False, False, 0)
        # the others
        self.count = ui.label("", "dim", "small", wrap=True)
        inside.pack_start(self.count, False, False, 0)
        self.grid = Gtk.Grid(column_spacing=16, row_spacing=9)
        inside.pack_start(self.grid, False, False, 0)
        self.more = ui.hideable(ui.cls(ui.button("", self._more), "quiet"))
        self.more.set_halign(Gtk.Align.START)
        inside.pack_start(self.more, False, False, 0)
        self.pack_start(card, False, False, 0)
        ui.hideable(self)  # until we know there's Wi-Fi

    def refresh(self):
        """Every few seconds while the Lab shows. Only asks what's known already. Now and then it really scans, but Wi-Fi and Bluetooth
        are often one card with one antenna, so not behind your back, and never while you listen to something over Bluetooth."""
        if self._looking:
            return
        self._looking = True

        def done(r):
            self._looking = False
            if isinstance(r, Exception):
                return print("lab wi-fi:", r)
            self.show_seen(r)
            if r and r["card"] and not r.get("ears") and self.in_front() and not self.scanning and (self._scanned is None or time.monotonic() - self._scanned > AGAIN):
                self.scan()

        def work():
            seen = aw.look()
            return seen and dict(seen, ears=aw.ears())
        su.background(work, done)

    def in_front(self):
        """Minimized, or behind something else, the Lab still counts as showing. That's not looking."""
        top = self.get_toplevel()
        return isinstance(top, Gtk.Window) and top.is_active()

    def scan(self):
        if self.scanning or not (self.seen and self.seen["card"]):
            return
        self.scanning, card = True, self.seen["card"]
        self.scan_btn.set_sensitive(False)
        self.scan_btn.set_label("Scanning…")
        self._say_count()

        def done(_r):
            self.scanning, self._scanned = False, time.monotonic()
            self.scan_btn.set_sensitive(True)
            self.scan_btn.set_label("Scan")
            self._say_count()
            self.refresh()
        su.background(lambda: aw.scan(card), done)

    # ------------------------------------------------------------ showing it
    def show_seen(self, seen):
        """seen: what aw.look() says."""
        if seen == self.seen:
            return
        was, self.seen = self.seen, seen
        self.set_visible(seen is not None)
        if seen is None:
            return
        on = seen["on"]
        self.name.set_text((on["name"] or "Hidden network") if on else "Not connected" if seen["card"] else "Wi-Fi is off")
        word, css = aw.grade(on["signal"]) if on else ("", "")
        self.line.set_text(" · ".join(x for x in ("Connected", word, f"{on['band']} GHz" if on["band"] else "",
                                                  f"channel {on['channel']}" if on["channel"] else "") if x) if on
                           else "Pick one from the network menu in your panel" if seen["card"] else "Switch it on from the network menu in your panel")
        self.dbm.set_text("" if not on else f"{on['signal']}%" if on["dbm"] is None else f"{on['signal']}%  ·  {on['dbm']} dBm")
        self.dbm.set_tooltip_text("dBm is how strong it really comes in. Closer to 0 is better" if on and on["dbm"] is not None else None)
        self.bar.set_visible(bool(on))
        if on:
            _strength(self.bar, on["signal"], css)
        if was is None or was["nets"] != seen["nets"]:
            self._list()
        self._say_count()

    def _say_count(self):
        nets = self.seen["nets"] if self.seen else []
        n = sum(x["points"] if x["name"] == aw.HIDDEN else 1 for x in nets)
        self.count.set_text(f"{n} other network{'s' if n != 1 else ''} in range, strongest first" if n else "Listening…" if self.scanning else
                            "Nobody else in range." if self.seen and self.seen["card"] and self._scanned is not None else "")
        if self.seen and self.seen["card"] and self.seen.get("ears") and not self.scanning:
            self.count.set_text(" · ".join(x for x in (self.count.get_text(), "scans only when you ask, so your Bluetooth sound doesn't stutter") if x))
        self.count.set_visible(bool(self.count.get_text()))

    def _more(self):
        self.all = not self.all
        self._list()

    def _list(self):
        for ch in self.grid.get_children():
            ch.destroy()
        nets = self.seen["nets"]
        for i, n in enumerate(nets if self.all else nets[:FEW]):
            hidden = n["name"] == aw.HIDDEN
            name = ui.label(n["name"] if not hidden else "Hidden network" if n["points"] == 1 else f"{n['points']} hidden networks", *["dim"] * hidden)
            name.set_ellipsize(Pango.EllipsizeMode.END)
            name.set_hexpand(True)
            name.set_tooltip_text(name.get_text() + (f"\n{n['points']} access points" if n["points"] > 1 and not hidden else ""))
            word, css = aw.grade(n["signal"])
            bar = ui.level(0)
            bar.set_size_request(110, -1)
            _strength(bar, n["signal"], css)
            bar.set_tooltip_text(word)
            # (some of the hidden ones being open isn't worth a warning)
            lock = ui.label("no password", "warnc", "small") if n["open"] and not hidden else ui.label("")
            for x, w in enumerate((name, lock, ui.label(" / ".join(n["bands"]) + " GHz", "dim", "small"), bar, ui.label(f"{n['signal']}%", "small", x=1.0))):
                self.grid.attach(w, x, i, 1, 1)
        self.grid.show_all()
        self.grid.set_visible(bool(nets))
        self.more.set_label("Show fewer" if self.all else "Show all")
        self.more.set_visible(len(nets) > FEW)


def _strength(bar, pct, css):
    ctx = bar.get_style_context()
    for _least, _word, c in aw.GRADES:
        ctx.remove_class(c)
    ctx.add_class(css)
    bar.set_value(pct / 100)
