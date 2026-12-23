"""The sniffer's Packets tab: every packet as it goes by, and what's in the one you click. For your own network,
so it stays closed until "This is my own network" is switched on. That switch is the only check, and it stays how
you left it. Packets are kept in memory only (the newest few thousand) and are gone when you switch it off, start
again or close the app."""
import os
import base64
import time

from gi.repository import Gtk, Pango

import packets
import sysutil as su
import ui

KEEP = 3000
CONF = "sniffer_own_network"
HELP = "Click a packet to take it apart."


class PacketView(Gtk.Box):
    def __init__(self, on_switch):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.pkts, self.talk, self.skipped, self._fileview = {}, None, 0, False  # pkts: number → (when, Packet)
        self.on_switch = on_switch
        self.pack_start(ui.setting_row(
            "This is my own network", ui.switch(self.allowed(), self._switched),
            "Lets this page read the packets themselves instead of only counting them. It stays on until you switch it "
            "off, so switch it off on networks you don't own or run: reading other people's traffic is usually illegal."),
            False, False, 0)
        openrow = Gtk.Box(spacing=8)
        openrow.pack_start(ui.button("Open a saved .pcap…", self._open_file), False, False, 0)
        openrow.pack_start(ui.label("Look through a capture you saved earlier (yours to open any time).", "dim", "small"),
                           False, False, 0)
        self.pack_start(openrow, False, False, 0)

        self.inside = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.pack_start(self.inside, False, False, 0)

        bar = Gtk.Box(spacing=8)
        self.find = Gtk.SearchEntry(placeholder_text="Address, kind, or words inside", width_chars=28)
        self.find.connect("search-changed", lambda *_: self.shown.refilter())
        bar.pack_start(self.find, False, False, 0)
        self.only = Gtk.CheckButton(label="Only this conversation")
        self.only.set_tooltip_text("Show both sides of the clicked packet's connection, and its messages in one piece")
        self.only.connect("toggled", self._only)
        bar.pack_start(self.only, False, False, 0)
        bar.pack_start(ui.button("Clear", self.clear), False, False, 0)
        self.count = ui.label("", "dim", "small")
        bar.pack_end(self.count, False, False, 0)
        self.inside.pack_start(bar, False, False, 0)

        self.store = Gtk.ListStore(int, str, str, str, str, str, str, str)  # number, time, from, to, kind, size, contents, what
        self.shown = self.store.filter_new()
        self.shown.set_visible_func(self._visible)
        self.view = Gtk.TreeView(model=self.shown)
        for i, (title, width, grow) in enumerate((("Time", 95, False), ("From", 135, False), ("To", 135, False), ("Kind", 75, False),
                                                  ("Size", 65, False), ("Contents", 80, False), ("What", 200, True)), 1):
            c = Gtk.TreeViewColumn(title, Gtk.CellRendererText(
                ellipsize=Pango.EllipsizeMode.END if grow or i in (2, 3) else Pango.EllipsizeMode.NONE), text=i)
            c.set_resizable(True)
            c.set_expand(grow)
            c.set_min_width(width)
            self.view.append_column(c)
        self.view.get_selection().connect("changed", lambda *_: self._pick())
        self.scroll = Gtk.ScrolledWindow()
        self.scroll.set_size_request(-1, 300)
        self.scroll.add(self.view)
        self.inside.pack_start(self.scroll, False, False, 0)

        self.parts = Gtk.Stack()
        sw = Gtk.StackSwitcher(stack=self.parts)
        sw.set_halign(Gtk.Align.START)
        self.inside.pack_start(sw, False, False, 0)
        self.text = {}
        for key, title in (("layers", "Explained"), ("message", "Message"), ("bytes", "Raw bytes")):
            t = self.text[key] = Gtk.TextView(editable=False, cursor_visible=False, monospace=True, left_margin=8, top_margin=6,
                                              wrap_mode=Gtk.WrapMode.NONE if key == "bytes" else Gtk.WrapMode.WORD_CHAR)
            sc = Gtk.ScrolledWindow()
            sc.set_size_request(-1, 220)
            sc.add(t)
            self.parts.add_titled(sc, key, title)
        self.inside.pack_start(self.parts, False, False, 0)
        self.inside.pack_start(ui.label(
            "Most of what you'll see is encrypted (HTTPS, VPNs), and stays that way: Tech Station can't open it. What isn't "
            "encrypted, such as plain HTTP, DNS and some smart home gear, shows up under Message. That can include passwords, "
            "so mind who's looking. Nothing here is saved or sent anywhere.", "dim", "small", wrap=True), False, False, 0)
        self._show(HELP)
        ui.hideable(self.inside)
        self.inside.set_visible(self.allowed())

    @staticmethod
    def allowed():
        return bool(su.conf_get(CONF, False))

    def _switched(self, on):
        su.conf_set(CONF, bool(on))
        self.inside.set_visible(on)
        if not on:
            self.clear()
        self.on_switch()

    # ------------------------------------------------------------ packets coming in
    def add(self, number, when, length, data):
        if not self.inside.get_visible() or self._fileview:
            return  # the last few from before it was switched off, or we're looking at a file
        self._row(number, when, packets.Packet(base64.b64decode(data), length), length)
        if len(self.pkts) > KEEP:
            it = self.store.get_iter_first()
            self.pkts.pop(self.store[it][0], None)
            self.store.remove(it)

    def _row(self, number, when, p, length):
        self.pkts[number] = (when, p)
        contents = "encrypted" if p.encrypted else "readable" if p.text() else "data" if p.body else ""
        stamp = time.strftime("%H:%M:%S", time.localtime(when)) + f".{int(when % 1 * 1000):03d}"
        self.store.append([number, stamp, p.src, p.dst, p.kind, su.human(length), contents, p.info])

    def tick(self, skipped):
        """Once a second: the count, and follow along at the bottom unless you've clicked or scrolled up."""
        self.skipped = skipped
        self._count()
        adj = self.scroll.get_vadjustment()
        if not self._picked() and len(self.shown) and adj.get_value() >= getattr(self, "_bottom", 0) - 5:
            self.view.scroll_to_cell(Gtk.TreePath(len(self.shown) - 1), None, False, 0, 0)
            self._bottom = min(adj.get_upper() - adj.get_page_size(), adj.get_value())

    def _count(self):
        self.count.set_text(f"{len(self.shown):,} shown" + (
            f" · {self.skipped:,} skipped, too fast to list (narrow it with Show, or save a .pcap)" if self.skipped else ""))

    def clear(self):
        self.only.set_active(False)
        self.view.get_selection().unselect_all()
        self.store.clear()
        self.pkts, self.skipped, self._bottom, self._fileview = {}, 0, 0, False
        self.inside.set_visible(self.allowed())
        self._count()
        self._show(HELP)

    # ------------------------------------------------------------ open a saved capture
    def _open_file(self):
        d = Gtk.FileChooserDialog(title="Open a .pcap", transient_for=self.get_toplevel(), action=Gtk.FileChooserAction.OPEN)
        d.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Open", Gtk.ResponseType.OK)
        flt = Gtk.FileFilter()
        flt.set_name("Captures (*.pcap)")
        flt.add_pattern("*.pcap")
        d.add_filter(flt)
        caps = os.path.join(su.HOME, "Documents", "Captures")
        if os.path.isdir(caps):
            d.set_current_folder(caps)
        path = d.get_filename() if d.run() == Gtk.ResponseType.OK else None
        d.destroy()
        if path:
            self.load_file(path)

    def load_file(self, path):
        try:
            rows = list(packets.read_pcap(path))
        except (OSError, ValueError) as e:
            self.count.set_text(str(e))
            return
        self.clear()
        self._fileview = True
        self.inside.set_visible(True)
        for i, (when, frame, length) in enumerate(rows, 1):
            self._row(i, when, packets.Packet(frame, length), length)
        self.count.set_text(f"{len(self.pkts):,} packet(s) from {os.path.basename(path)}")

    # ------------------------------------------------------------ choosing what to look at
    def _visible(self, model, it, _data):
        p = self.pkts.get(model[it][0])
        if not p:
            return False
        p, q = p[1], self.find.get_text().strip().lower()
        if self.talk and p.talk != self.talk:
            return False
        return not q or q in f"{p.src} {p.dst} {p.kind} {p.info}".lower() or (not p.encrypted and q.encode() in p.body.lower())

    def _picked(self):
        model, it = self.view.get_selection().get_selected()
        return self.pkts.get(model[it][0]) if it else None

    def _only(self, box):
        got = self._picked()
        if box.get_active() and not got:
            return box.set_active(False)  # nothing clicked yet
        self.talk = got[1].talk if box.get_active() else None
        self.shown.refilter()
        self._count()
        self._pick()

    def _pick(self):
        got = self._picked()
        if got:
            self._show(*self.explain(got[1]))

    def explain(self, p):
        """The three views of one packet: (layers, message, bytes)."""
        layers = "\n\n".join(title + "".join(f"\n    {k}: {v}" for k, v in facts) for title, facts in p.layers)
        if p.cut:
            layers += f"\n\nOnly the first {len(p.frame):,} of {p.length:,} bytes are kept here."
        if self.talk:
            said = [(q.src, q.text()) for _w, q in list(self.pkts.values()) if q.talk == self.talk and q.text()]
            msg = "\n\n".join(f"── {src} ──\n{t}" for src, t in said)
        else:
            msg = p.text()
        if not msg:
            msg = ("It's encrypted. Only the two ends can read it." if p.encrypted else
                   "Not text. Look under Raw bytes." if p.body else "Nothing inside: this one only keeps the connection going.")
        return p.info + "\n\n" + layers, msg, packets.hexdump(p.frame)

    def _show(self, layers, message="", raw=""):
        for key, t in (("layers", layers), ("message", message), ("bytes", raw)):
            self.text[key].get_buffer().set_text(t.replace("\0", "·"))
