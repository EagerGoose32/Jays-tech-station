"""The row of things you keep at the top of Home: pages you pinned, your own folders and apps, and USB drives while they're
plugged in."""
from gi.repository import Gdk, Gio, GLib, Gtk, Pango

import drives as dv
import homeinfo as hi
import shelf
import sysutil as su
import ui
from pages import keys

KEYS = "keys"  # the page that turns your phone into a keyboard
TILE = 15      # how wide a tile wants to be, in letters
SETTLE = 400   # ms: a drive with three partitions arrives as three


class Tile:
    """A name with a line under it, and something to click."""

    def __init__(self, icon, name, tip=""):
        self.name, self.line = ui.label(name, "b"), ui.hideable(ui.label("", "dim", "small"))
        for w in (self.name, self.line):
            w.set_ellipsize(Pango.EllipsizeMode.END)
        text = ui.vbox(self.name, self.line, gap=0)
        text.set_valign(Gtk.Align.CENTER)
        self.row = Gtk.Box(spacing=12)
        self.row.pack_start(icon, False, False, 0)
        self.row.pack_start(text, True, True, 0)
        self.btn = Gtk.Button()
        self.btn.add(self.row)
        self.btn.set_tooltip_text(tip or None)
        ui.cls(self.btn, "shelf-item")
        ui.describe(self.btn, name, tip)
        self.widget = self.btn

    def say(self, text):
        if self.line.get_text() != text:
            self.line.set_text(text)
            self.line.set_tooltip_text(text)
        self.line.set_visible(bool(text))


class Shelf:
    def __init__(self, app, moved):
        self.app, self.moved, self.on = app, moved, False
        self.tiles = ui.hideable(ui.Tiles(gap=12, row_gap=12))
        self.items, self.usb = {}, {}   # {pinned id: its tile}, {partition: its tile}
        self.phone = None               # the Phone Keys reminder, if you haven't pinned that page
        self.drives, self.busy = [], {}
        self.monitor, self._sigs, self._due, self.high = None, [], 0, False
        self.menu = Gtk.Menu()
        self.add = Gtk.MenuButton(popup=self.menu, valign=Gtk.Align.CENTER, tooltip_text="Keep a folder or an app here, one click away")
        self.add.add(ui.hbox(ui.Icon("plus", 15), ui.label("Add"), gap=6))
        ui.describe(self.add, "Add a folder or app to Home")

    # ------------------------------------------------------------ when it shows
    def shown(self):
        self.on = True
        if self.monitor is None and not su.FAKE:
            self.monitor = Gio.VolumeMonitor.get()
        if self.monitor and not self._sigs:  # it tells us, so nobody has to keep looking
            self._sigs = [self.monitor.connect(s, self._changed) for s in ("mount-added", "mount-removed", "mount-changed")]
        self.look()

    def hidden(self):
        self.on = False
        for s in self._sigs:
            self.monitor.disconnect(s)
        self._sigs = []
        if self._due:
            GLib.source_remove(self._due)
            self._due = 0

    def _changed(self, *_):
        if not self._due:
            self._due = GLib.timeout_add(SETTLE, self._settled)

    def _settled(self):
        self._due = 0
        self.look()
        return False

    def look(self):
        """Which drives are in, how full they are, and are your folders there?"""
        drives = shelf.plugged(self.monitor) if su.conf_get("home_usb", True) else []
        if [d["dev"] for d in drives] != [d["dev"] for d in self.drives] or drives != self.drives:
            self.drives = drives
            self._place_drives()
        folders = [pid[len(shelf.DIR):] for pid in self.items if pid.startswith(shelf.DIR)]

        def work():  # (a drive that's asleep takes seconds to answer)
            return {d["dev"]: shelf.room(d["path"]) for d in drives}, {f: shelf.there(f) for f in folders}

        def done(r):
            if isinstance(r, Exception):
                return
            for dev, text in r[0].items():
                if dev in self.usb and dev not in self.busy:
                    self.usb[dev].say(text or "Plugged in")
            for f, why in r[1].items():
                t = self.items.get(shelf.DIR + f)
                if t:
                    t.say(why)
                    t.row.set_opacity(0.55 if why else 1)
        su.background(work, done)

    def page_lines(self, **known):
        for pid, t in self.items.items():
            if not shelf.ours(pid) and pid != KEYS:
                t.say(shelf.page_line(pid, **known))
        t = self.phone or self.items.get(KEYS)
        if t:
            t.say(keys.in_short())
            t.btn.set_tooltip_text(". ".join(keys.where_to_type()))

    # ------------------------------------------------------------ drawing
    def fill(self, win, page_button):
        """Make the tiles again. page_button(button, id): what a page's button gets on Home. Returns {id: button}."""
        self.tiles.clear()
        self.items, self.usb = {}, {}
        for pid in hi.pins(win.pages):
            if pid == "home":
                continue
            t = self._tile(win, pid)
            if t is None:  # an app that's gone. Skipped, not forgotten
                continue
            self.items[pid] = t
            page_button(t.btn, pid)
            self.tiles.put(t.widget)
        self.phone = None
        if KEYS in win.pages and KEYS not in self.items and su.conf_get("home_keys", True):
            self.phone = t = self._tile(win, KEYS)
            t.btn.connect("button-press-event", lambda _b, ev: ev.button == 3 and self._phone_menu(ev))
            self.tiles.put(t.widget)
        self._place_drives()
        self._fill_menu()
        if self.on:
            self.look()
        out = {pid: t.btn for pid, t in self.items.items()}
        return {**out, KEYS: self.phone.btn} if self.phone else out

    def _tile(self, win, pid):
        if pid.startswith(shelf.DIR):
            path = pid[len(shelf.DIR):]
            t = Tile(ui.Icon(shelf.folder_icon(path), 22), shelf.folder_name(path), path)
            t.btn.connect("clicked", lambda *_: self.open_folder(path))
        elif pid.startswith(shelf.APP):
            info = shelf.app(pid[len(shelf.APP):])
            if info is None:
                return None
            t = Tile(picture(info), info.get_display_name(), info.get_description() or "")
            t.btn.connect("clicked", lambda *_: self.start(info))
        else:
            t = Tile(ui.Icon(hi.ICONS.get(pid, hi.ANY_ICON), 22), win.pages[pid].title, hi.ABOUT.get(pid, ""))
            t.btn.connect("clicked", lambda *_: win.go(pid))
        return t

    def _place_drives(self):
        """Always last, so nothing else moves when you plug one in."""
        for t in self.usb.values():
            self.tiles.tiles.remove(t.widget)
            t.widget.destroy()
        self.usb = {}
        for d in self.drives:
            t = Tile(ui.Icon("usb", 22), d["name"], f"Open {d['path']}")
            t.btn.connect("clicked", lambda _b, d=d: self.open_folder(d["path"]))
            t.eject = Gtk.Button(valign=Gtk.Align.CENTER, tooltip_text=f"Eject {d['name']}, so you can unplug it")
            t.eject.add(ui.Icon("eject", 17))
            t.eject.connect("clicked", lambda _b, d=d: self.eject(d))
            ui.describe(ui.cls(t.eject, "quiet", "round"), f"Eject {d['name']}")
            t.eject.set_margin_end(6)
            pair = Gtk.Box()
            pair.pack_start(t.btn, True, True, 0)
            pair.pack_end(t.eject, False, False, 0)
            t.widget = ui.cls(pair, "shelf-pair")
            t.say(self.busy.get(d["dev"], "Plugged in"))
            t.eject.set_sensitive(d["dev"] not in self.busy)
            self.usb[d["dev"]] = t
            self.tiles.put(t.widget)
        for w in self.tiles.tiles:
            w.show_all()
        self.raise_up(self.high, force=True)
        self.tiles.set_visible(bool(self.tiles.tiles))
        self.moved()

    def arrange(self, room):
        n = len(self.tiles.tiles)
        most = max(1, int((room + 12) // (ui.chars_wide(self.tiles, TILE) + 70 + 12)))
        self.tiles.set_columns(max(min(4, most), ui.even_columns(n, most)))

    def raise_up(self, high, force=False):
        """Taller tiles, when there's plenty of room."""
        if high == self.high and not force:
            return
        self.high = high
        for t in (*self.items.values(), *self.usb.values(), *[self.phone] * bool(self.phone)):
            t.row.set_margin_top(5 if high else 0)
            t.row.set_margin_bottom(5 if high else 0)

    def _phone_menu(self, ev):
        m = Gtk.Menu()
        for text, fn in (("Keep it here", lambda: hi.pin(KEYS, True)), ("Hide this reminder", lambda: su.conf_set("home_keys", False))):
            it = Gtk.MenuItem(label=text)
            it.connect("activate", lambda *_a, fn=fn: (fn(), self.app.win.pages["home"].fill()))
            m.append(it)
        m.show_all()
        m.attach_to_widget(self.tiles)
        m.popup_at_pointer(ev)
        return True

    # ------------------------------------------------------------ opening things
    def open_folder(self, path):
        def done(r):
            if r:
                self.app.say(str(r))
                self.look()
        self.app.say(f"Opening {shelf.folder_name(path)}…")
        su.background(lambda: shelf.open_folder(path), done)

    def start(self, info):
        display = Gdk.Display.get_default()
        self.app.say(shelf.start(info, display.get_app_launch_context() if display else None) or f"Opening {info.get_display_name()}…")

    def eject(self, d):
        page = self.app.page("drives")
        if getattr(page, "job", None):
            return self.app.say("The Drives page is still working on a drive. Eject it when that's done.")
        dev = d["dev"]
        self.busy[dev] = "Ejecting…"
        self.usb[dev].say("Ejecting…")
        self.usb[dev].eject.set_sensitive(False)

        def done(r):
            self.busy.pop(dev, None)
            self.app.say(r[1] if isinstance(r, tuple) else f"Couldn't eject it: {r}")
            if dev in self.usb:
                self.usb[dev].eject.set_sensitive(True)
            self.look()
        su.background(lambda: dv.eject_part(dev), done)

    # ------------------------------------------------------------ adding things
    def _fill_menu(self):
        for c in self.menu.get_children():
            c.destroy()

        def item(text, fn):
            it = Gtk.MenuItem(label=text)
            it.connect("activate", lambda *_: fn())
            self.menu.append(it)
        item("A folder…", self.pick_folder)
        item("An app…", self.pick_app)
        more = [p for p, _i in shelf.usual() if shelf.DIR + p not in self.items]
        if more:
            self.menu.append(Gtk.SeparatorMenuItem())
            for p in more:
                item(shelf.folder_name(p), lambda p=p: self.pin(shelf.DIR + p, shelf.folder_name(p)))
        self.menu.show_all()

    def pin(self, pid, name):
        hi.pin(pid, True)
        self.app.win.pages["home"].fill()
        self.app.say(f"{name} is on Home now. Right-click it to move it or take it off.")

    def pick_folder(self):
        d = Gtk.FileChooserDialog(title="Which folder?", transient_for=self.app.win, modal=True, action=Gtk.FileChooserAction.SELECT_FOLDER)
        d.add_button("Cancel", Gtk.ResponseType.CANCEL)
        ui.cls(d.add_button("Put it on Home", Gtk.ResponseType.OK), "go")
        d.set_default_response(Gtk.ResponseType.OK)
        r, path = d.run(), d.get_filename()
        d.destroy()
        if r == Gtk.ResponseType.OK and path:
            self.pin(shelf.DIR + path, shelf.folder_name(path))

    def pick_app(self):
        info = AppPicker(self.app.win).run()
        if info is not None:
            self.pin(shelf.APP + info.get_id(), info.get_display_name())


def picture(info, size=22):
    """An app's own icon."""
    icon = info.get_icon()
    im = Gtk.Image.new_from_gicon(icon, Gtk.IconSize.BUTTON) if icon else Gtk.Image.new_from_icon_name("application-x-executable", Gtk.IconSize.BUTTON)
    im.set_pixel_size(size)
    return im


class AppPicker:
    """Every app in your menu, with a box to search them."""

    def __init__(self, parent):
        d = self.d = Gtk.Dialog(title="Which app?", transient_for=parent, modal=True)
        d.add_button("Cancel", Gtk.ResponseType.CANCEL)
        d.set_default_size(440, 520)
        area = d.get_content_area()
        area.set_border_width(12)
        area.set_spacing(10)
        self.find = Gtk.SearchEntry(placeholder_text="Type its name")
        self.list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.BROWSE)
        for a in shelf.apps():
            row = Gtk.ListBoxRow()
            row.info, row.words = a, a.get_display_name().lower()
            row.add(ui.hbox(picture(a, 24), ui.label(a.get_display_name()), gap=12))
            self.list.add(row)
        self.list.set_filter_func(lambda r: self.find.get_text().strip().lower() in r.words)
        self.list.set_placeholder(self._nothing())
        self.find.connect("search-changed", lambda *_: self.list.invalidate_filter())
        self.find.connect("activate", lambda *_: self._first())
        self.picked = None
        self.list.connect("row-activated", lambda _l, r: self._pick(r))
        sc = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True)
        sc.add(ui.cls(self.list, "found"))
        area.pack_start(self.find, False, False, 0)
        area.pack_start(sc, True, True, 0)

    @staticmethod
    def _nothing():
        l = ui.label("No app by that name.", "dim", x=0.5)
        l.show()
        return l

    def _first(self):
        q = self.find.get_text().strip().lower()
        row = next((r for r in self.list.get_children() if q in r.words), None)
        if row is not None and q:
            self._pick(row)

    def _pick(self, row):
        self.picked = row.info
        self.d.response(Gtk.ResponseType.OK)

    def run(self):
        self.d.show_all()
        r = self.d.run()
        self.d.destroy()
        return self.picked if r == Gtk.ResponseType.OK else None
