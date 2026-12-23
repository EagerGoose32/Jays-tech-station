"""Network watch: who's on your network, how much data each device is using, and (on a network you
own or run) pausing or slowing a device that's hogging the bandwidth.

To see or limit another device's traffic, Tech Station has to route that device through this PC. That's
a man-in-the-middle of your own LAN — fine on a network you control, not OK on someone else's — so the
managing part is locked behind 'This is my network' and refuses on anything that looks public."""
import json
import time

from gi.repository import Gtk

import lan
import privacy
import sysutil as su
import ui

MODES = {"watch": "Watching", "pause": "Paused", "throttle": "Slowed"}


class NetWatchPage(ui.Page):
    id = "netwatch"
    title = "Network watch"
    icon = "network-wireless"

    def __init__(self, app):
        super().__init__(app)
        self.net = {}
        self.rows = {}          # ip -> row widgets
        self.managed = {}       # ip -> {"mode", "kbps"}
        self.stats = {}         # ip -> {"up","down"} cumulative + last for rate
        self.proc = None
        self.header("Network watch", "Everyone on your Wi-Fi, what they're using, and a way to pause a device "
                                     "that's hogging the connection. For your own home or office network.")
        self.net_l = ui.label("", "dim", wrap=True)
        self.body.pack_start(self.net_l, False, False, 0)

        # ownership gate
        self.gate = ui.label("", "note", wrap=True)
        self.gate_box = Gtk.Box(spacing=8)
        self.gate_box.pack_start(self.gate, True, True, 0)
        self.own_btn = ui.button("This is my network", self.claim, "go")
        self.gate_box.pack_start(self.own_btn, False, False, 0)
        self.body.pack_start(self.gate_box, False, False, 0)

        bar = Gtk.Box(spacing=8)
        bar.pack_start(ui.button("Scan the network", self.rescan), False, False, 0)
        self.watch_btn = ui.button("▶ Measure bandwidth", self.toggle_watch, "go")
        bar.pack_start(self.watch_btn, False, False, 0)
        self.watch_hint = ui.label("", "dim", "small", wrap=True)
        bar.pack_start(self.watch_hint, True, True, 0)
        self.body.pack_start(bar, False, False, 0)

        c, self.list_box = ui.card("Devices")
        self.body.pack_start(c, False, False, 0)
        self.body.pack_start(ui.label("Pausing or slowing a device is for networks you own or manage. Doing it to a "
                                      "network that isn't yours is both rude and, in many places, illegal. Tech "
                                      "Station never sends any of this anywhere.", "dim", "small", wrap=True),
                             False, False, 0)

    # ------------------------------------------------------------ scanning
    def refresh(self):
        self.net = lan.active()
        if not self.net.get("ip"):
            self.net_l.set_text("Not connected to a network.")
            return
        dev = self.net["dev"] + (" · Wi-Fi" if self.net.get("wifi") else " · wired")
        self.net_l.set_markup(f"On <b>{self.net['ip']}</b> via {dev}. Router: {self.net.get('gateway') or '?'}.")
        self._update_gate()
        if not self.rows:
            self.rescan()

    def _update_gate(self):
        if lan.owns(self.net):
            self.gate_box.set_visible(False)
            self.watch_btn.set_sensitive(True)
            self.watch_hint.set_text("")
            return
        self.gate_box.set_visible(True)
        reason = lan.looks_public(self.net)
        if reason:
            self.gate.set_text(f"⚠ This doesn't look like your network ({reason}). Measuring or pausing other "
                               "devices here would be snooping on strangers — not allowed. You can still see who's "
                               "connected.")
            self.own_btn.set_label("It really is my network")
        else:
            self.gate.set_text("To measure or pause other devices, confirm this is a network you own or manage. "
                               "(Their traffic gets routed through this PC to do it.)")
            self.own_btn.set_label("This is my network")
        self.watch_btn.set_sensitive(False)
        self.watch_hint.set_text("Confirm it's your network to measure bandwidth.")

    def claim(self):
        reason = lan.looks_public(self.net)
        if reason and not ui.confirm(self.app.win, "Is this really your network?",
                                     f"This looks like it might not be yours: {reason}.\n\nOnly say yes for a network "
                                     "you own or run (your home or office). Measuring or pausing devices on someone "
                                     "else's network is snooping, and usually illegal.", ok="It's mine", danger=True):
            return
        if lan.approve(self.net):
            self.status("Marked as your network. You can measure and pause devices now.")
            self._update_gate()
        else:
            self.status("Couldn't read the router's address, so I can't remember this network. Try Scan first.")

    def rescan(self):
        self.status("Scanning the network…")
        net = self.net
        su.background(lambda: lan.scan(net), self._got_scan)

    def _got_scan(self, rows):
        if isinstance(rows, Exception):
            return self.status(f"Scan failed: {rows}")
        for ch in self.list_box.get_children():
            self.list_box.remove(ch)
        self.rows = {}
        for r in rows:
            self._add_row(r)
        self.list_box.show_all()
        self.status(f"Found {len(rows)} device(s).")
        su.background(lambda: (lan.names_for(rows), privacy.why_not("dns")), self._got_names)

    def _got_names(self, res):
        if isinstance(res, Exception):
            return
        rows, why = res
        if why:
            self.status(f"Found {len(rows)} device(s). Didn't look up their names: {why}.")
        for r in rows:
            w = self.rows.get(r["ip"])
            if w:
                w["name"].set_text(lan.label(r))

    def _add_row(self, r):
        box = Gtk.Box(spacing=10)
        name = ui.label(lan.label(r), "b")
        sub = ui.label(f"{r['ip']} · {r['mac']}" + (f" · {r['vendor']}" if r['vendor'] else ""), "dim", "small")
        left = ui.vbox(name, sub, gap=0)
        box.pack_start(left, True, True, 0)
        rate = ui.label("", "dim", "small")
        rate.set_width_chars(22)
        rate.set_xalign(1.0)
        box.pack_start(rate, False, False, 0)
        controls = Gtk.Box(spacing=4)
        box.pack_start(controls, False, False, 0)
        self.rows[r["ip"]] = {"box": box, "name": name, "rate": rate, "controls": controls, "row": r}
        if not r["self"] and not r["gateway"]:
            self._fill_controls(r["ip"])
        else:
            controls.pack_start(ui.label("router" if r["gateway"] else "you", "dim", "small"), False, False, 0)
        self.list_box.pack_start(box, False, False, 0)
        box.rename = lambda: self.rename(r)

    def _fill_controls(self, ip):
        c = self.rows[ip]["controls"]
        for ch in c.get_children():
            c.remove(ch)
        mode = self.managed.get(ip, {}).get("mode")
        if not lan.owns(self.net):
            c.pack_start(ui.button("Rename", lambda: self.rename(self.rows[ip]["row"])), False, False, 0)
            return
        pause = ui.button("Resume" if mode == "pause" else "Pause", lambda: self.set_mode(ip, None if mode == "pause"
                                                                                          else "pause"),
                          *( ("go",) if mode == "pause" else () ))
        c.pack_start(pause, False, False, 0)
        slow = ui.button("Un-slow" if mode == "throttle" else "Slow down",
                         lambda: self.set_mode(ip, None if mode == "throttle" else "throttle"))
        c.pack_start(slow, False, False, 0)
        c.pack_start(ui.button("Rename", lambda: self.rename(self.rows[ip]["row"])), False, False, 0)
        c.show_all()

    def rename(self, r):
        d = Gtk.Dialog(title="Name this device", transient_for=self.app.win, modal=True)
        d.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Save", Gtk.ResponseType.OK)
        e = Gtk.Entry(text=lan.label(r), activates_default=True)
        d.set_default_response(Gtk.ResponseType.OK)
        d.get_content_area().set_border_width(12)
        d.get_content_area().pack_start(e, False, False, 0)
        d.show_all()
        ok = d.run() == Gtk.ResponseType.OK
        name = e.get_text()
        d.destroy()
        if ok:
            lan.set_name(r["mac"], name)
            self.rows[r["ip"]]["name"].set_text(lan.label(r))

    # ------------------------------------------------------------ measuring (the ARP watcher)
    def toggle_watch(self):
        if self.proc:
            return self.stop_watch()
        if not lan.owns(self.net):
            return self.status("Confirm this is your network first.")
        # by default, watch every device we found (so you see the hogs); none is paused
        for ip, w in self.rows.items():
            if not w["row"]["self"] and not w["row"]["gateway"]:
                self.managed.setdefault(ip, {"mode": "watch", "kbps": 0})
        self._push_control(initial=True)
        self.watch_btn.set_label("■ Stop measuring")
        self.watch_hint.set_text("Routing the other devices through this PC to count their traffic. Press Stop when "
                                 "done — it puts everything back.")
        args = ["net-watch", self.net["dev"], self.net["ip"], self.net["gateway"]]
        self.proc = su.helper_stream(args, self._watch_line, self._watch_done)
        for ip in self.managed:
            self._fill_controls(ip)

    def stop_watch(self):
        su.stop(self.proc)  # the engine puts everyone's connection back on its way out
        self.proc = None
        su.background(lambda: su.helper("net-clear"), None)
        self.managed = {}
        self.stats = {}
        self.watch_btn.set_label("▶ Measure bandwidth")
        self.watch_hint.set_text("")
        for ip, w in self.rows.items():
            w["rate"].set_text("")
            if not w["row"]["self"] and not w["row"]["gateway"]:
                self._fill_controls(ip)

    def _watch_done(self, rc):
        if self.proc is not None:
            self.proc = None
            self.watch_btn.set_label("▶ Measure bandwidth")
            self.watch_hint.set_text("Measuring stopped." + (f" (exit {rc})" if rc else ""))

    def _watch_line(self, line):
        try:
            msg = json.loads(line)
        except ValueError:
            return
        if msg.get("error"):
            return self.status("Network watch: " + msg["error"])
        now = time.time()
        for ip, d in (msg.get("devices") or {}).items():
            w = self.rows.get(ip)
            if not w:
                continue
            prev = self.stats.get(ip, {"up": 0, "down": 0, "t": now})
            dt = max(0.1, now - prev["t"])
            up_rate = max(0, d["up"] - prev["up"]) / dt
            dn_rate = max(0, d["down"] - prev["down"]) / dt
            self.stats[ip] = {"up": d["up"], "down": d["down"], "t": now}
            total = su.human(d["up"] + d["down"])
            tag = {"pause": "  ⏸ paused", "throttle": "  🐢 slowed"}.get(d.get("mode"), "")
            w["rate"].set_markup(f"<small>↓{su.human(dn_rate)}/s ↑{su.human(up_rate)}/s · {total}{tag}</small>")

    # ------------------------------------------------------------ pause / throttle
    def set_mode(self, ip, mode):
        if mode == "throttle":
            kbps = self._ask_speed(ip)
            if kbps is None:
                return
            self.managed[ip] = {"mode": "throttle", "kbps": kbps}
        elif mode == "pause":
            r = self.rows[ip]["row"]
            if not ui.confirm(self.app.win, f"Pause {lan.label(r)}?", "Its internet stops until you press Resume. "
                              "Only do this on your own network.", ok="Pause"):
                return
            self.managed[ip] = {"mode": "pause", "kbps": 0}
        else:
            self.managed[ip] = {"mode": "watch", "kbps": 0}
        self._push_one(ip)
        self._fill_controls(ip)
        if not self.proc:  # let them pause even before pressing Measure
            self.toggle_watch()

    def _ask_speed(self, ip):
        d = Gtk.Dialog(title="Slow this device down", transient_for=self.app.win, modal=True)
        d.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Slow it", Gtk.ResponseType.OK)
        area = d.get_content_area()
        area.set_border_width(12)
        area.set_spacing(8)
        area.pack_start(ui.label("Cap this device's speed (both directions):"), False, False, 0)
        combo = ui.combo([("256", "256 Kbps (barely usable)"), ("1000", "1 Mbps"), ("5000", "5 Mbps"),
                          ("10000", "10 Mbps"), ("25000", "25 Mbps")],
                         str(self.managed.get(ip, {}).get("kbps") or 5000))
        area.pack_start(combo, False, False, 0)
        d.show_all()
        ok = d.run() == Gtk.ResponseType.OK
        v = combo.get_active_id()
        d.destroy()
        return int(v) if ok else None

    def _push_one(self, ip):
        m = self.managed[ip]
        args = ["net-set", ip, m["mode"]] + ([str(m["kbps"])] if m["mode"] == "throttle" else [])
        su.background(lambda: su.helper(*args), None)

    def _push_control(self, initial=False):
        for ip in self.managed:
            self._push_one(ip)

    def shutdown(self):
        if self.proc:
            self.stop_watch()
