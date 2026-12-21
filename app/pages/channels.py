"""Channel planner: who's on which Wi-Fi channel around you, the least crowded channel for a
hotspot or a client's router, and a 'signal walk' to find the best spot in the room."""
import hashlib
import re
import time

from gi.repository import Gtk

import mapview
import hotspot
import sysutil as su
import ui
import wardrive as wd

NON_DFS_5 = [36, 40, 44, 48, 149, 153, 157, 161, 165]
AXIS_5 = [36, 40, 44, 48, 52, 56, 60, 64, 100, 104, 108, 112, 116, 120, 124, 128, 132, 136, 140, 144,
          149, 153, 157, 161, 165]
PALETTE = ["#e5484d", "#4fd1e8", "#7ee0a1", "#ffcf6e", "#b48cff", "#ff9f5a", "#5aa9ff", "#d86ad6", "#8aa0b4",
           "#4fd1b0"]


def scan(dev, rescan=True):
    rc, out, _ = su.run(["nmcli", "-t", "-e", "yes", "-f", "IN-USE,BSSID,SSID,CHAN,FREQ,SIGNAL,SECURITY", "dev", "wifi",
                         "list", "ifname", dev, "--rescan", "yes" if rescan else "no"], timeout=30)
    nets = []
    for line in out.splitlines():
        p = [x.replace("\\:", ":") for x in re.split(r"(?<!\\):", line)]
        if len(p) < 7:
            continue
        try:
            nets.append({"inuse": p[0] == "*", "bssid": p[1].lower(), "ssid": p[2] or "(hidden)", "chan": int(p[3]),
                         "freq": int(p[4].split()[0]), "signal": int(p[5]), "security": p[6]})
        except ValueError:
            continue
    return nets


def load_24(nets, ch):
    return sum(max(0.0, 1 - abs(ch - n["chan"]) / 5) * (n["signal"] / 100) ** 2 for n in nets if n["freq"] < 3000)


def load_5(nets, ch):
    tot = 0.0
    for n in nets:
        if 5000 < n["freq"] < 5925:
            d = abs(ch - n["chan"])
            tot += (n["signal"] / 100) ** 2 * (1.0 if d == 0 else 0.5 if d <= 4 else 0.2 if d <= 12 else 0)
    return tot


def recommend(nets):
    out = {}
    b24 = [n for n in nets if n["freq"] < 3000]
    scores = {c: load_24(nets, c) for c in (1, 6, 11)}
    best = min(scores, key=scores.get)
    near = {c: sum(1 for n in b24 if abs(n["chan"] - c) <= 2) for c in (1, 6, 11)}
    out["2.4"] = (best, f"Channel {best} is the quietest of 1 / 6 / 11 ({near[best]} network(s) on or overlapping it; "
                        f"1: {near[1]}, 6: {near[6]}, 11: {near[11]}).")
    s5 = {c: load_5(nets, c) for c in NON_DFS_5}
    b5 = min(s5, key=lambda c: (s5[c], c))
    n5 = sum(1 for n in nets if 5000 < n["freq"] < 5925)
    out["5"] = (b5, f"Channel {b5} is the quietest normal 5 GHz channel ({n5} network(s) on 5 GHz around you). "
                    "Channels 52–144 are often emptier but are 'DFS': the router must move off them if it hears radar.")
    n6 = sum(1 for n in nets if n["freq"] >= 5925)
    out["6"] = (None, "6 GHz is wide open here" + (f" ({n6} network(s))." if n6 else " (nobody on it).") +
                " A Wi-Fi 6E card can use it when the router supports it too.")
    return out


class Graph(Gtk.DrawingArea):
    """The classic channel graph: one hill per network, as wide as its channel, as tall as its signal."""

    def __init__(self, band):
        super().__init__()
        self.band = band
        self.nets = []
        self.best = None
        self.set_size_request(-1, 230)
        self.connect("draw", self._draw)

    def set(self, nets, best):
        self.nets = [n for n in nets if self._in_band(n)]
        self.best = best
        self.queue_draw()

    def _in_band(self, n):
        f = n["freq"]
        return f < 3000 if self.band == "2.4" else (5000 < f < 5925 if self.band == "5" else f >= 5925)

    def _x(self, ch, w):
        if self.band == "2.4":
            return 30 + (ch + 1) / 16 * (w - 40)
        if self.band == "5":
            idx = min(range(len(AXIS_5)), key=lambda i: abs(AXIS_5[i] - ch))
            frac = (ch - AXIS_5[idx]) / 4
            return 30 + (idx + 1 + frac) / (len(AXIS_5) + 1) * (w - 40)
        return 30 + (ch + 4) / 241 * (w - 40)

    def _draw(self, _w, cr):
        import math
        w, h = self.get_allocated_width(), self.get_allocated_height()
        base = h - 24
        cr.set_source_rgb(0.09, 0.085, 0.10)
        cr.paint()
        cr.select_font_face("Sans")
        cr.set_font_size(10)
        ticks = (range(1, 14) if self.band == "2.4" else AXIS_5 if self.band == "5" else range(1, 234, 16))
        for ch in ticks:
            x = self._x(ch, w)
            cr.set_source_rgba(1, 1, 1, 0.06)
            cr.move_to(x, 8)
            cr.line_to(x, base)
            cr.stroke()
            cr.set_source_rgba(0.65, 0.62, 0.67, 1)
            t = str(ch)
            cr.move_to(x - cr.text_extents(t).width / 2, h - 8)
            cr.show_text(t)
        if self.best:
            x = self._x(self.best, w)
            cr.set_source_rgba(0.49, 0.88, 0.63, 0.12)
            half = (self._x(self.best + 2, w) - x) if self.band == "2.4" else 12
            cr.rectangle(x - half, 8, 2 * half, base - 8)
            cr.fill()
        span = 2 if self.band == "2.4" else 2  # ±2 channels ≈ 20 MHz
        labelled = 0
        for n in sorted(self.nets, key=lambda n: n["signal"]):
            col = mapview.hex_rgb(PALETTE[int(hashlib.md5(n["bssid"].encode()).hexdigest(), 16) % len(PALETTE)])
            x0, x1 = self._x(n["chan"] - span, w), self._x(n["chan"] + span, w)
            if self.band == "5":
                c = self._x(n["chan"], w)
                x0, x1 = c - 13, c + 13
            peak = base - (base - 14) * n["signal"] / 100
            cr.move_to(x0, base)
            steps = 24
            for i in range(steps + 1):
                t = i / steps
                cr.line_to(x0 + (x1 - x0) * t, base - (base - peak) * math.sin(math.pi * t))
            cr.close_path()
            cr.set_source_rgba(*col, 0.16)
            cr.fill_preserve()
            cr.set_source_rgba(*col, 0.95 if n["inuse"] else 0.7)
            cr.set_line_width(3 if n["inuse"] else 1.3)
            cr.stroke()
        for n in sorted(self.nets, key=lambda n: -n["signal"])[:7]:
            x = self._x(n["chan"], w)
            peak = base - (base - 14) * n["signal"] / 100
            t = ("★ " if n["inuse"] else "") + n["ssid"][:18]
            cr.set_source_rgba(1, 1, 1, 0.9 if n["inuse"] else 0.75)
            cr.move_to(x - cr.text_extents(t).width / 2, max(12, peak - 4 - labelled % 2 * 11))
            cr.show_text(t)
            labelled += 1
        if not self.nets:
            cr.set_source_rgba(0.65, 0.62, 0.67, 1)
            cr.set_font_size(13)
            t = "Nobody on this band"
            cr.move_to(w / 2 - cr.text_extents(t).width / 2, h / 2)
            cr.show_text(t)


def link_signal(dev):
    rc, out, _ = su.run(["iw", "dev", dev, "link"], timeout=4)
    sig = re.search(r"signal:\s*(-?\d+)", out)
    rate = re.search(r"tx bitrate:\s*([\d.]+)", out)
    ssid = re.search(r"SSID:\s*(.+)", out)
    return (int(sig.group(1)) if sig else None, float(rate.group(1)) if rate else None,
            ssid.group(1).strip() if ssid else "")


def quality(dbm):
    return "excellent" if dbm >= -55 else "good" if dbm >= -65 else "OK" if dbm >= -72 else "weak"


class ChannelsPage(ui.Page):
    id = "channels"
    title = "Channel planner"
    icon = "network-wireless"
    poll_ms = 0

    def __init__(self, app):
        super().__init__(app)
        self.nets = []
        self.header("Channel planner", "Which Wi-Fi channels are crowded where you are, the best one for your "
                                       "hotspot or a router, and the best spot in the room.")
        box, b = ui.card()
        row = Gtk.Box(spacing=8)
        radios = wd.wifi_radios()
        self.dev = ui.combo([(i, f"{n} · {i}") for i, n, _ in radios], radios[0][0] if radios else None)
        row.pack_start(ui.label("Listen with"), False, False, 0)
        row.pack_start(self.dev, False, False, 0)
        row.pack_start(ui.button("Scan now", self.rescan, "go"), False, False, 0)
        self.count = ui.label("", "dim")
        row.pack_end(self.count, False, False, 0)
        b.pack_start(row, False, False, 0)
        self.body.pack_start(box, False, False, 0)

        self.graphs, self.recs = {}, {}
        for band, title in (("2.4", "2.4 GHz"), ("5", "5 GHz"), ("6", "6 GHz")):
            box, b = ui.card(title)
            g = Graph(band)
            b.pack_start(g, False, False, 0)
            rec = ui.label("", wrap=True)
            b.pack_start(rec, False, False, 0)
            if band in ("2.4", "5"):
                btn = ui.button("Put my hotspot on it", lambda bd=band: self.apply_hotspot(bd))
                b.pack_start(ui.hbox(btn), False, False, 0)
            self.graphs[band], self.recs[band] = g, rec
            self.body.pack_start(box, False, False, 0)

        box, b = ui.card("Signal walk", "Find the best spot in the room: stand somewhere, name it, press Measure. "
                                        "It averages your connection's signal for a few seconds.")
        row = Gtk.Box(spacing=8)
        self.spot = Gtk.Entry(placeholder_text="Where are you? (desk, bed, window…)")
        self.spot.connect("activate", lambda *_: self.measure())
        row.pack_start(self.spot, True, True, 0)
        self.measure_btn = ui.button("Measure here", self.measure, "go")
        row.pack_start(self.measure_btn, False, False, 0)
        row.pack_start(ui.button("Clear", self.clear_walk), False, False, 0)
        b.pack_start(row, False, False, 0)
        self.walk = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        b.pack_start(self.walk, False, False, 0)
        self.body.pack_start(box, False, False, 0)
        self._fill_walk()
        self._loaded = False

    def refresh(self):
        if not self._loaded:
            self._loaded = True
            self._scan(rescan=False)

    def rescan(self):
        self._scan(rescan=True)

    def _scan(self, rescan):
        dev = self.dev.get_active_id()
        if not dev:
            return self.status("No Wi-Fi card found.")
        self.count.set_text("Scanning…")
        su.background(lambda: scan(dev, rescan), self._got)

    def _got(self, nets):
        if isinstance(nets, Exception):
            return self.count.set_text(str(nets))
        self.nets = nets
        rec = recommend(nets)
        for band in ("2.4", "5", "6"):
            best, text = rec[band]
            self.graphs[band].set(nets, best)
            self.recs[band].set_text(text)
        self.best = {b: rec[b][0] for b in rec}
        self.count.set_text(f"{len(nets)} networks heard · {time.strftime('%H:%M:%S')}")

    def apply_hotspot(self, band):
        ch = (getattr(self, "best", {}) or {}).get(band)
        if not ch:
            return self.status("Scan first.")
        rc, out, _ = su.run(["nmcli", "-t", "-f", "NAME", "con", "show"], timeout=5)
        if hotspot.CON not in out.split():
            return self.status("Your hotspot hasn't been set up yet (Wi-Fi → Hotspot → Start it once).")
        rc, out, err = su.run(["nmcli", "con", "modify", hotspot.CON, "802-11-wireless.band",
                               "bg" if band == "2.4" else "a", "802-11-wireless.channel", str(ch)], timeout=10)
        self.status(f"Hotspot set to channel {ch} ({band} GHz). Turn the hotspot off and on to use it."
                    if rc == 0 else "Couldn't change it: " + (err or out).strip()[:140])

    # ------------------------------------------------------------ signal walk
    def measure(self):
        name = self.spot.get_text().strip() or f"Spot {len(su.conf_get('walk_spots', []) or []) + 1}"
        wifi_dev = None
        rc, out, _ = su.run(["nmcli", "-t", "-f", "DEVICE,TYPE,STATE", "dev"], timeout=5)
        for line in out.splitlines():
            p = line.split(":")
            if len(p) >= 3 and p[1] == "wifi" and p[2] == "connected":
                wifi_dev = p[0]
                break
        if not wifi_dev:
            return self.status("You're not connected to Wi-Fi, so there's nothing to measure.")
        self.measure_btn.set_sensitive(False)
        self.measure_btn.set_label("Measuring…")

        def work():
            sigs, rates, ssid = [], [], ""
            for _ in range(6):
                s, r, ss = link_signal(wifi_dev)
                if s is not None:
                    sigs.append(s)
                if r:
                    rates.append(r)
                ssid = ss or ssid
                time.sleep(0.6)
            return sigs, rates, ssid

        def done(res):
            self.measure_btn.set_sensitive(True)
            self.measure_btn.set_label("Measure here")
            if isinstance(res, Exception) or not res[0]:
                return self.status("Couldn't read the signal.")
            sigs, rates, ssid = res
            spots = su.conf_get("walk_spots", []) or []
            spots = [s for s in spots if s["name"] != name] + [{
                "name": name, "dbm": round(sum(sigs) / len(sigs)), "rate": round(sum(rates) / len(rates)) if rates
                else None, "ssid": ssid, "t": time.time()}]
            su.conf_set("walk_spots", spots)
            self.spot.set_text("")
            self._fill_walk()
        su.background(work, done)

    def clear_walk(self):
        su.conf_set("walk_spots", [])
        self._fill_walk()

    def _fill_walk(self):
        for c in self.walk.get_children():
            self.walk.remove(c)
        spots = su.conf_get("walk_spots", []) or []
        if not spots:
            self.walk.pack_start(ui.label("No spots measured yet.", "dim"), False, False, 0)
        best = max(spots, key=lambda s: s["dbm"]) if spots else None
        for s in sorted(spots, key=lambda s: -s["dbm"]):
            r = Gtk.Box(spacing=10)
            lab = ui.label(("★ " if s is best and len(spots) > 1 else "") + s["name"], "b")
            lab.set_size_request(160, -1)
            r.pack_start(lab, False, False, 0)
            lv = ui.level((s["dbm"] + 90) / 60)
            lv.get_style_context().add_class("bat")
            if s["dbm"] < -72:
                lv.get_style_context().add_class("lowbat")
            lv.set_valign(Gtk.Align.CENTER)
            r.pack_start(lv, False, False, 0)
            rate = f" · {s['rate']} Mbit/s link" if s.get("rate") else ""
            r.pack_start(ui.label(f"{s['dbm']} dBm · {quality(s['dbm'])}{rate}", "dim"), False, False, 0)
            self.walk.pack_start(r, False, False, 0)
        if best and len(spots) > 1:
            self.walk.pack_start(ui.label(f"Best spot: {best['name']}.", "ok"), False, False, 0)
        self.walk.show_all()


