"""Packet sniffer: watch the network traffic this PC can see — a live summary of who's talking, which
protocols, and the DNS names going by — and save a .pcap to open in Wireshark.

It only sees what reaches this computer: your own traffic and broadcasts, plus any device you're
routing through this PC on the Network watch page. It sends nothing."""
import json
import os
import time

from gi.repository import Gtk

import lan
import sysutil as su
import ui

FILTERS = [("", "Everything"), ("dns", "DNS lookups"), ("tcp", "TCP"), ("udp", "UDP"),
           ("icmp", "Ping (ICMP)"), ("arp", "ARP (who's who)")]


class SnifferPage(ui.Page):
    id = "sniffer"
    title = "Packet sniffer"
    icon = "utilities-system-monitor"

    def __init__(self, app):
        super().__init__(app)
        self.proc = None
        self.cap = None
        self.header("Packet sniffer", "See the traffic this computer can see, and save it for Wireshark. It only "
                                      "watches — it never sends anything.")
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
        self.body.pack_start(row, False, False, 0)
        self.note = ui.label("", "dim", "small", wrap=True)
        self.body.pack_start(self.note, False, False, 0)

        c, b = ui.card("Live")
        self.summary = ui.label("Press Watch live.", wrap=True)
        b.pack_start(self.summary, False, False, 0)
        grid = Gtk.Box(spacing=16)
        self.talkers = ui.label("", "dim", "small")
        self.talkers.set_xalign(0)
        self.talkers.set_valign(Gtk.Align.START)
        self.dns = ui.label("", "dim", "small")
        self.dns.set_xalign(0)
        self.dns.set_valign(Gtk.Align.START)
        tcol = ui.vbox(ui.label("Top talkers", "b"), self.talkers, gap=2)
        dcol = ui.vbox(ui.label("DNS names seen", "b"), self.dns, gap=2)
        grid.pack_start(tcol, True, True, 0)
        grid.pack_start(dcol, True, True, 0)
        b.pack_start(grid, False, False, 0)
        self.protos = ui.label("", "dim", "small", wrap=True)
        b.pack_start(self.protos, False, False, 0)
        self.body.pack_start(c, False, False, 0)

    def refresh(self):
        cur = self.iface.get_active_id()
        self.iface.remove_all()
        for dev in self._ifaces():
            self.iface.append(dev, dev)
        self.iface.set_active_id(cur or (lan.active().get("dev") or ""))
        if not self.iface.get_active_id() and self._ifaces():
            self.iface.set_active(0)

    def _ifaces(self):
        if su.FAKE:
            return ["wlan0", "eth0"]
        out = []
        for d in sorted(su.listdir("/sys/class/net")):
            if d != "lo" and not d.startswith(("veth", "docker", "br-")):
                out.append(d)
        return out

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

    # ------------------------------------------------------------ live
    def toggle(self):
        if self.proc:
            if not su.FAKE:
                self.proc.terminate()
            self.proc = None
            self.watch_btn.set_label("▶ Watch live")
            self.note.set_text("Stopped.")
            return
        a = self._args()
        if not a:
            return
        dev, f = a
        self.watch_btn.set_label("■ Stop")
        self.note.set_text(f"Watching {dev}. You see this PC's own traffic and broadcasts; to see another device, "
                           "route it through this PC on Network watch.")
        self.proc = su.helper_stream(["net-sniff", dev, *f], self._line, self._done)

    def _done(self, rc):
        if self.proc is not None:
            self.proc = None
            self.watch_btn.set_label("▶ Watch live")

    def _line(self, line):
        try:
            m = json.loads(line)
        except ValueError:
            return
        if m.get("error"):
            return self.status("Sniffer: " + m["error"])
        self.summary.set_markup(f"<b>{m.get('packets', 0):,}</b> packets · <b>{su.human(m.get('bytes', 0))}</b> seen")
        top = m.get("top") or []
        self.talkers.set_text("\n".join(f"{su.human(b):>9}  {ip}" for ip, b in top) or "—")
        dns = m.get("dns") or []
        self.dns.set_text("\n".join(f"{c:>4}×  {n}" for n, c in dns) or "—")
        pr = m.get("protocols") or {}
        self.protos.set_text("  ".join(f"{k} {su.human(v)}" for k, v in sorted(pr.items(), key=lambda x: -x[1])))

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

    def shutdown(self):
        for p in (self.proc, self.cap):
            if p and not su.FAKE:
                p.terminate()
        self.proc = self.cap = None


