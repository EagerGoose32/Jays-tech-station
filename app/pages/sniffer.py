"""Packet sniffer: watch the network traffic this PC can see. Every device and every site it hears about, sorted
by privacy risk, device type, signal, traffic or name, with the reasons spelled out. Plus a .pcap for Wireshark.

It only sees what reaches this computer: your own traffic and broadcasts, plus any device you're
routing through this PC on the Network watch page. It sends nothing, and only looks inside packets if you switch
that on for your own network (the Packets tab, packetview.py)."""
import json
import os
import re
import time

from gi.repository import Gtk, Pango

import lan
import sniffinfo as si
import sysutil as su
import ui
from pages.packetview import PacketView

FILTERS = [("", "Everything"), ("dns", "DNS lookups"), ("tcp", "TCP"), ("udp", "UDP"),
           ("icmp", "Ping (ICMP)"), ("arp", "ARP (who's who)")]
RISK_COLOR = {"High": "#ff7b7f", "Medium": "#ffcf6e", "Low": "#7ee0a1"}
ME = "00:00:00:00:00:00"  # what this PC looks like on a VPN's interface
DOWN, UP = Gtk.SortType.DESCENDING, Gtk.SortType.ASCENDING


def signal_word(dbm):
    return "strong" if dbm >= -55 else ("good" if dbm >= -67 else ("weak" if dbm >= -78 else "very weak"))


def parse_stations(text):
    """`iw dev X station dump` → {mac: dBm}: your router, or everyone on your own hotspot."""
    out, mac = {}, None
    for line in text.splitlines():
        m = re.match(r"^Station ([0-9a-f:]{17})", line)
        if m:
            mac = m.group(1)
        m = re.match(r"^\s+signal:\s+(-\d+)", line)
        if m and mac:
            out[mac] = int(m.group(1))
    return out


class Table(Gtk.Box):
    """A list you can sort by its headers or the 'Sort by' box, that updates in place (your selection and
    scroll position stay put). Columns: (title, type, markup colour column or None, width, stretches)."""

    def __init__(self, columns, types, sorts, on_pick, extra=()):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.store = Gtk.ListStore(str, *types)  # column 0 is the row's key
        self.its, self.on_pick, self.sorts, self._quiet = {}, on_pick, sorts, False
        bar = Gtk.Box(spacing=8)
        bar.pack_start(ui.label("Sort by"), False, False, 0)
        self.by = ui.combo([(k, name) for k, name, _c, _o in sorts], sorts[0][0], self._sort)
        bar.pack_start(self.by, False, False, 0)
        self.flip = ui.button("⇅ Reverse", self._reverse, tip="Same order, other way round")
        bar.pack_start(self.flip, False, False, 0)
        for w in extra:
            bar.pack_start(w, isinstance(w, Gtk.Entry), isinstance(w, Gtk.Entry), 0)
        self.pack_start(bar, False, False, 0)
        self.view = Gtk.TreeView(model=self.store)
        for title, col, sort, color, width, grow in columns:
            cell = Gtk.CellRendererText(ellipsize=Pango.EllipsizeMode.END if grow else Pango.EllipsizeMode.NONE)
            attrs = {"text": col, **({"foreground": color} if color else {})}
            if color:
                cell.set_property("weight", 700)
            c = Gtk.TreeViewColumn(title, cell, **attrs)
            c.set_resizable(True)
            c.set_expand(grow)
            c.set_min_width(width)
            c.set_sort_column_id(sort)
            self.view.append_column(c)
        self.view.get_selection().connect("changed", self._picked)
        sc = Gtk.ScrolledWindow()
        sc.set_size_request(-1, 380)
        sc.add(self.view)
        self.pack_start(sc, False, False, 0)
        self.store.connect("sort-column-changed", self._headers)
        self._sort(sorts[0][0])

    def _sort(self, key):
        if not self._quiet:
            _k, _n, col, order = next(s for s in self.sorts if s[0] == key)
            self.store.set_sort_column_id(col, order)

    def _reverse(self):
        col, order = self.store.get_sort_column_id()
        self.store.set_sort_column_id(col, UP if order == DOWN else DOWN)

    def _headers(self, _m):
        """A header was clicked: keep the 'Sort by' box telling the truth."""
        col, _order = self.store.get_sort_column_id()
        key = next((s[0] for s in self.sorts if s[2] == col), None)
        self._quiet = True
        self.by.set_active_id(key)
        self._quiet = False

    def _picked(self, sel):
        model, it = sel.get_selected()
        self.on_pick(model[it][0] if it else None)

    def picked(self):
        model, it = self.view.get_selection().get_selected()
        return model[it][0] if it else None

    def show_rows(self, rows):
        """rows: {key: [values]}. Only touches what changed."""
        for k in [k for k in self.its if k not in rows]:
            self.store.remove(self.its.pop(k))
        for k, vals in rows.items():
            it = self.its.get(k)
            if it is None:
                self.its[k] = self.store.append([k] + vals)
            else:
                for i, v in enumerate(vals, 1):
                    if self.store[it][i] != v:
                        self.store.set_value(it, i, v)


class SnifferPage(ui.Page):
    id = "sniffer"
    title = "Packet sniffer"
    icon = "utilities-system-monitor"

    def __init__(self, app):
        super().__init__(app)
        self.proc = None
        self.cap = None
        self.devs, self.sites = {}, {}
        self.facts = {"router": set(), "signal": {}, "mine": {ME}}
        self._facts_t = self._drawn = 0
        self._facts_busy = False
        self.header("Packet sniffer", "Which devices and sites this computer can see, sorted by how much they matter to "
                                      "your privacy. It only watches and never sends anything. On your own network you "
                                      "can also read the packets themselves (Packets).")
        bar = Gtk.Box(spacing=8)
        self.iface = ui.combo([], None)
        bar.pack_start(ui.label("Network"), False, False, 0)
        bar.pack_start(self.iface, False, False, 0)
        self.filt = ui.combo(FILTERS, "")
        bar.pack_start(ui.label("Show"), False, False, 0)
        bar.pack_start(self.filt, False, False, 0)
        self.host = Gtk.Entry(placeholder_text="only this IP (optional)", width_chars=16)
        bar.pack_start(self.host, False, False, 0)
        self.body.pack_start(bar, False, False, 0)

        row = Gtk.Box(spacing=8)
        self.watch_btn = ui.button("▶ Watch live", self.toggle, "go")
        row.pack_start(self.watch_btn, False, False, 0)
        self.save_btn = ui.button("Save a .pcap for Wireshark", self.save)
        row.pack_start(self.save_btn, False, False, 0)
        row.pack_start(ui.button("Open capture folder", lambda: su.run(
            ["xdg-open", os.path.join(su.HOME, "Documents", "Captures")],
            timeout=3)), False, False, 0)
        self.summary = ui.label("Press Watch live.", "dim")
        self.summary.set_xalign(1)
        row.pack_end(self.summary, True, True, 0)
        self.body.pack_start(row, False, False, 0)
        self.note = ui.label("", "dim", "small", wrap=True)
        self.body.pack_start(self.note, False, False, 0)

        self.tabs = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, transition_duration=90)
        self.tabs.set_vhomogeneous(False)
        sw = Gtk.StackSwitcher(stack=self.tabs)
        sw.set_halign(Gtk.Align.START)
        self.body.pack_start(sw, False, False, 0)
        self.body.pack_start(self.tabs, False, False, 0)
        self.tabs.add_titled(self._devices_tab(), "devices", "Devices")
        self.tabs.add_titled(self._sites_tab(), "sites", "Sites")
        self.tabs.add_titled(self._raw_tab(), "raw", "Traffic")
        c, b = ui.card(None)
        self.packets = PacketView(self._restart)
        b.pack_start(self.packets, False, False, 0)
        self.tabs.add_titled(c, "packets", "Packets")
        self.tabs.connect("notify::visible-child-name", lambda *_: self._draw())

    # ================================================================ layout
    def _devices_tab(self):
        c, b = ui.card(None)
        self.d_kind = ui.combo([("", "All types")] + [(k, f"{e} {n}") for k, (n, e) in si.KINDS.items()], "",
                               lambda _v: self._draw())
        self.d_find = Gtk.SearchEntry(placeholder_text="Name, maker or address")
        self.d_find.connect("search-changed", lambda *_: self._draw())
        # 1 risk text, 2 risk, 3 colour, 4 type, 5 type order, 6 name, 7 signal text, 8 dBm, 9 traffic text, 10 bytes,
        # 11 maker, 12 address, 13 heard text, 14 first heard
        self.d_table = Table(
            [("Privacy risk", 1, 2, 3, 105, False), ("Type", 4, 5, None, 115, False), ("Name", 6, 6, None, 110, True),
             ("Signal", 7, 8, None, 120, False), ("Traffic", 9, 10, None, 75, False), ("Maker", 11, 11, None, 80, True),
             ("Address", 12, 12, None, 110, False), ("Since", 13, 14, None, 70, False)],
            (str, int, str, str, int, str, str, int, str, float, str, str, str, float),
            [("risk", "Privacy risk", 2, DOWN), ("type", "Device type", 5, UP), ("signal", "Signal strength", 8, DOWN),
             ("traffic", "Most traffic", 10, DOWN), ("name", "Name", 6, UP), ("new", "Newest first", 14, DOWN),
             ("maker", "Maker", 11, UP), ("ip", "Address", 12, UP)],
            self._pick_device, (self.d_kind, self.d_find))
        b.pack_start(self.d_table, False, False, 0)
        self.d_info = ui.label("Click a device to see why it got its score.", "small", wrap=True, sel=True)
        b.pack_start(self.d_info, False, False, 0)
        b.pack_start(ui.label(
            "The score is a judgement from clues, not a verdict: Low is under 25, High is 50 and up. Signal only shows for "
            "your router and for devices on this PC's own hotspot, because Wi-Fi doesn't reveal how strongly the others "
            "come in. (Scan Lab shows it for everything on the air.)", "dim", "small", wrap=True), False, False, 0)
        return c

    def _sites_tab(self):
        c, b = ui.card(None)
        self.s_kind = ui.combo([("", "All sites")] + list(si.SITE_KINDS.items()), "", lambda _v: self._draw())
        self.s_find = Gtk.SearchEntry(placeholder_text="Site, address or device")
        self.s_find.connect("search-changed", lambda *_: self._draw())
        # 1 risk text, 2 risk, 3 colour, 4 site, 5 kind, 6 traffic text, 7 bytes, 8 who, 9 how
        self.s_table = Table(
            [("Privacy risk", 1, 2, 3, 105, False), ("Site", 4, 4, None, 180, True), ("Kind", 5, 5, None, 120, False),
             ("Traffic", 6, 7, None, 75, False), ("Used by", 8, 8, None, 120, True), ("Over", 9, 9, None, 90, False)],
            (str, int, str, str, str, str, float, str, str),
            [("risk", "Privacy risk", 2, DOWN), ("kind", "Kind", 5, UP), ("traffic", "Most traffic", 7, DOWN),
             ("name", "Site name", 4, UP), ("who", "Device", 8, UP)],
            self._pick_site, (self.s_kind, self.s_find))
        b.pack_start(self.s_table, False, False, 0)
        self.s_info = ui.label("Click a site to see what its score means.", "small", wrap=True, sel=True)
        b.pack_start(self.s_info, False, False, 0)
        return c

    def _raw_tab(self):
        c, b = ui.card(None)
        grid = Gtk.Box(spacing=16)
        self.talkers = ui.label("—", "dim", "small", "mono")
        self.dns = ui.label("—", "dim", "small", "mono")
        for w in (self.talkers, self.dns):
            w.set_valign(Gtk.Align.START)
        grid.pack_start(ui.vbox(ui.label("Top talkers", "b"), self.talkers, gap=2), True, True, 0)
        grid.pack_start(ui.vbox(ui.label("DNS names seen", "b"), self.dns, gap=2), True, True, 0)
        b.pack_start(grid, False, False, 0)
        self.protos = ui.label("", "dim", "small", wrap=True)
        b.pack_start(self.protos, False, False, 0)
        return c

    # ================================================================ picking a network
    def refresh(self):
        if self.proc:
            return  # don't swap the list out from under a running watch
        cur = self.iface.get_active_id()
        devs = self._ifaces()
        self.iface.remove_all()
        for dev, name in devs:
            self.iface.append(dev, name)
        ids = [d for d, _n in devs]
        self.iface.set_active_id(cur if cur in ids else self._best(ids))
        vpn = next((d for d, n in devs if n.startswith("VPN")), None)
        self.note.set_text("" if not vpn or su.FAKE else
                           "Your VPN is on. Pick it above to see your own sites. On the card itself they're all inside one "
                           "encrypted tunnel (that's the VPN doing its job), but that's where you see the other devices.")

    @staticmethod
    def _real(dev):
        return su.exists(f"/sys/class/net/{dev}/device")

    def _best(self, ids):
        """The card you're online with. With a VPN on, the real card under it: that's where the devices are."""
        dev = lan.active().get("dev")
        if dev in ids and (su.FAKE or self._real(dev)):
            return dev
        return next((d for d in ids if self._real(d) and su.read(f"/sys/class/net/{d}/operstate") == "up"),
                    ids[0] if ids else None)

    def _ifaces(self):
        if su.FAKE:
            return [("wlan0", "Wi-Fi · wlan0"), ("eth0", "Wired · eth0")]
        out = []
        for d in su.listdir("/sys/class/net"):
            kind = su.read(f"/sys/class/net/{d}/type")
            if d == "lo" or d.startswith(("veth", "docker", "br-")) or kind == "803":  # 803: in monitor mode
                continue
            if su.exists(f"/sys/class/net/{d}/phy80211"):
                name = f"{su.nic_name(d)} Wi-Fi" if su.nic_name(d) == "Built-in" else su.nic_name(d)
            elif kind in ("65534", "512"):
                name = "VPN"
            else:
                name = "Wired" if self._real(d) else "Virtual"
            out.append((d, f"{name} · {d}"))
        return sorted(out, key=lambda r: (not self._real(r[0]), r[0]))

    def _args(self):
        dev = self.iface.get_active_id()
        if not dev:
            self.status("Pick a network first.")
            return None
        f = []
        if self.filt.get_active_id():
            f.append(self.filt.get_active_id())
        host = self.host.get_text().strip()
        if host:
            import ipaddress
            try:
                ipaddress.ip_address(host)
                f += ["host", host]
            except ValueError:
                self.status("That 'only this IP' box needs an IP address, or leave it blank.")
                return None
        return dev, f

    # ================================================================ live
    def toggle(self):
        if self.proc:
            su.stop(self.proc)
            self.proc = None
            self.watch_btn.set_label("▶ Watch live")
            self.note.set_text("Stopped. The lists stay until you start again.")
            return
        a = self._args()
        if not a:
            return
        dev, f = a
        self.dev = dev
        self.devs, self.sites, self._facts_t, self._drawn = {}, {}, 0, 0
        self.packets.clear()
        self._draw()
        self.watch_btn.set_label("■ Stop")
        self.note.set_text(f"Watching {dev}. You see this PC's own traffic and what other devices announce; to see more of "
                           "another device, route it through this PC on Network watch.")
        verb = "net-read" if self.packets.allowed() else "net-sniff"
        proc = su.helper_stream([verb, dev, *f], lambda l: self.proc is proc and self._line(l),  # not a stopped one's last words
                                lambda rc: self._done(proc))
        self.proc = proc

    def _restart(self):
        """The Packets switch was flipped: if it's watching, carry on the new way."""
        if self.proc:
            self.toggle()
            self.toggle()

    def _done(self, which):
        if self.proc is not None and self.proc is which:  # not one you've already stopped and replaced
            self.proc = None
            self.watch_btn.set_label("▶ Watch live")

    def _line(self, line):
        try:
            m = json.loads(line)
        except ValueError:
            return self.status(line[-160:])  # the helper saying why it won't
        if m.get("packet"):
            return self.packets.add(*m["packet"])
        if m.get("error"):
            return self.status("Sniffer: " + m["error"])
        self.packets.tick(m.get("skipped", 0))
        self.summary.set_markup(f"<b>{m.get('packets', 0):,}</b> packets · <b>{su.human(m.get('bytes', 0))}</b> seen")
        self.devs, self.site_rows = m.get("devices") or {}, m.get("sites") or []
        self.sites = {s["name"] or s["ip"]: s for s in self.site_rows}
        top = m.get("top") or []
        self.talkers.set_text("\n".join(f"{su.human(b):>9}  {ip}" for ip, b in top) or "—")
        dns = m.get("dns") or []
        self.dns.set_text("\n".join(f"{c:>4}×  {n}" for n, c in dns) or "—")
        pr = m.get("protocols") or {}
        self.protos.set_text("  ".join(f"{k} {su.human(v)}" for k, v in sorted(pr.items(), key=lambda x: -x[1])))
        self._learn()
        if time.time() - self._drawn >= 2:
            self._draw()

    def _learn(self):
        """Every few seconds: who's the router, what's mine, and the signal strengths Wi-Fi will tell us."""
        if self._facts_busy or time.time() - self._facts_t < 5:
            return
        self._facts_busy, self._facts_t, dev = True, time.time(), self.dev

        def work():
            _rc, out, _ = su.run(["iw", "dev", dev, "station", "dump"], timeout=4)
            sig = parse_stations(out)
            _rc, info, _ = su.run(["iw", "dev", dev, "info"], timeout=4)
            gws = {r.get("gateway") for r in lan._j(["ip", "-j", "route", "show", "default", "dev", dev])}
            router = {(n.get("lladdr") or "").lower() for n in lan._j(["ip", "-j", "neigh", "show", "dev", dev])
                      if n.get("dst") in gws} - {""}
            if "type AP" not in info:  # joined to a network: the one station is the access point
                if router and sig:
                    sig = {**sig, **{r: max(sig.values()) for r in router}}
                router |= set(sig)
            mine = {su.read(f"/sys/class/net/{i}/address").lower() for i in su.listdir("/sys/class/net")} | {ME}
            return {"router": router, "signal": sig, "mine": mine - {""}}

        def done(r):
            self._facts_busy = False
            if isinstance(r, dict):
                self.facts = r
        su.background(work, done)

    # ================================================================ drawing
    def _look(self, mac):
        """Everything we make of one device."""
        d = self.devs[mac]
        me = mac in self.facts["mine"]
        private = bool(int(mac[:2], 16) & 2)
        maker = "" if me else ("(private address)" if private else lan._oui_name(mac))
        saved = (su.conf_get("lan_names", {}) or {}).get(mac, "")
        kind, how = si.device_kind(d, maker, saved, mac in self.facts["router"], me)
        sites = [s["name"] for s in self.sites.values() if s["name"] and mac in s["who"]]
        # the router passes everyone's traffic along, so what comes through it isn't its own doing
        score, why = si.device_risk({**d, "plain": {}, "dns": 0} if kind == "router" else d, kind,
                                    [] if kind == "router" else sites, private)
        name = saved or ("This computer" if me else (next((n for n in d["names"] if len(n) > 2), "") or
                                                    ("Unknown device" if kind == "unknown" else "") or
                                                    si.KINDS[kind][0]))
        return {"kind": kind, "how": how, "score": score, "why": why, "name": name, "maker": maker,
                "sig": self.facts["signal"].get(mac), "d": d}

    def _draw(self):
        if not hasattr(self, "s_table"):
            return  # still building
        self._drawn = time.time()
        tab = self.tabs.get_visible_child_name()
        if tab == "devices":
            self.seen = {m: self._look(m) for m in self.devs}
            kind, q, rows = self.d_kind.get_active_id(), self.d_find.get_text().strip().lower(), {}
            for m, x in self.seen.items():
                d, ip = x["d"], (x["d"]["ips"] or [""])[0]
                if (kind and x["kind"] != kind) or (q and q not in f"{x['name']} {x['maker']} {ip} {m}".lower()):
                    continue
                name, emoji = si.KINDS[x["kind"]]
                lv, used, sig = si.level(x["score"]), d["up"] + d["down"], x["sig"]
                rows[m] = [f"{lv} · {x['score']}", x["score"], RISK_COLOR[lv], f"{emoji} {name}", si.ORDER[x["kind"]],
                           x["name"], f"{sig} dBm {signal_word(sig)}" if sig is not None else "–",
                           sig if sig is not None else -999, su.human(used), float(used), x["maker"], ip or m,
                           time.strftime("%H:%M:%S", time.localtime(d["first"])), d["first"]]
            self.d_table.show_rows(rows)
            self._pick_device(self.d_table.picked())
        elif tab == "sites":
            kind, q, rows = self.s_kind.get_active_id(), self.s_find.get_text().strip().lower(), {}
            names = {m: self._look(m)["name"] for m in self.devs}
            for key, s in self.sites.items():
                k, score, _why = si.site_info(s)
                who = ", ".join(names.get(m, "This computer" if m in self.facts["mine"] else m) for m in s["who"])
                if (kind and k != kind) or (q and q not in f"{key} {s['ip']} {who}".lower()):
                    continue
                lv = si.level(score)
                rows[key] = [f"{lv} · {score}", score, RISK_COLOR[lv], key, si.SITE_KINDS[k], su.human(s["bytes"]),
                             float(s["bytes"]), who, ", ".join(s["ports"][:3])]
            self.s_table.show_rows(rows)
            self._pick_site(self.s_table.picked())

    def _pick_device(self, mac):
        x = getattr(self, "seen", {}).get(mac)
        if not x:
            return self.d_info.set_text("Click a device to see why it got its score." if self.devs else
                                        "Nothing yet. Press Watch live; most devices speak up within a minute or two.")
        kind = si.KINDS[x["kind"]][0] + (f" (going by {x['how']})" if x["how"] else "")
        why = "\n".join("  • " + w for w in x["why"]) or "  • Nothing worrying seen so far."
        more = f" · {', '.join(x['d']['ips'])}" if x["d"]["ips"] else ""
        self.d_info.set_text(f"{x['name']} · {kind} · {mac}{more}\nPrivacy risk {si.level(x['score'])} ({x['score']}/100):\n{why}")

    def _pick_site(self, key):
        s = self.sites.get(key)
        if not s:
            return self.s_info.set_text("Click a site to see what its score means." if self.sites else
                                        "Nothing yet. Press Watch live, then open something in your browser.")
        k, score, why = si.site_info(s)
        self.s_info.set_text(f"{key} · {si.SITE_KINDS[k]} · {s['ip']}\nPrivacy risk {si.level(score)} ({score}/100): {why}")

    # ------------------------------------------------------------ save pcap
    def save(self):
        a = self._args()
        if not a:
            return
        dev, f = a
        secs = self._ask_seconds()
        if secs is None:
            return
        folder = os.path.join(su.HOME, "Documents", "Captures")
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, f"capture_{time.strftime('%Y-%m-%d_%H%M%S')}.pcap")
        self.save_btn.set_sensitive(False)
        self.note.set_text(f"Capturing {secs}s on {dev}…")

        def done(rc):
            self.save_btn.set_sensitive(True)
            self.cap = None
        self.cap = su.helper_stream(["net-capture", dev, path, str(secs), *f], self._cap_line, done)

    def _cap_line(self, line):
        try:
            m = json.loads(line)
        except ValueError:
            return self.note.set_text(line[-160:])
        if m.get("error"):
            return self.status("Capture: " + m["error"])
        if m.get("done"):
            self.note.set_markup(f"Saved <b>{su.human(m.get('bytes', 0))}</b> to Documents/Captures. Open it in "
                                 "Wireshark." + (f" ({m['note']})" if m.get("note") else ""))
            self.status("Capture saved.")

    def _ask_seconds(self):
        d = Gtk.Dialog(title="How long?", transient_for=self.app.win, modal=True)
        d.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Capture", Gtk.ResponseType.OK)
        area = d.get_content_area()
        area.set_border_width(12)
        area.set_spacing(8)
        area.pack_start(ui.label("Record for how long?"), False, False, 0)
        combo = ui.combo([("10", "10 seconds"), ("30", "30 seconds"), ("60", "1 minute"), ("300", "5 minutes")], "30")
        area.pack_start(combo, False, False, 0)
        d.show_all()
        ok = d.run() == Gtk.ResponseType.OK
        v = combo.get_active_id()
        d.destroy()
        return int(v) if ok else None

    def doing(self):
        return ("Saving network traffic to a file", "This stops early.") if self.cap else None

    def shutdown(self):
        for p in (self.proc, self.cap):
            su.stop(p)
        self.proc = self.cap = None


