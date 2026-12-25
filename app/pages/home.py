"""Home: what's playing, what's connected, the pages you pinned, common problems, and a door to every category. A line at the top when
something needs a look."""
import platform
import time

from gi.repository import Gdk, GLib, Gtk, Pango

import backup
import daily
import homeinfo as hi
import layout
import space
import sysutil as su
import trouble
import ui
from pages.devicebox import DeviceBox, put
from pages.healthtabs import MARKS
from pages.playerbox import PlayerBox
from pages.weatherbox import WeatherBox

# How wide things want to be, in letters, so bigger text means fewer side by side
DOOR, PAGE, PIN = 19, 36, 20
SONG = 56           # the music card, when it shares a row with your devices
WIDEST = 1400       # on a big screen everything stays together in the middle
LOOK_EVERY = 1800   # seconds between looks at the log from here (Health has its own, more often)


class HomePage(ui.Page):
    id = "home"
    title = "Home"
    icon = "go-home"
    poll_ms = 10000

    def __init__(self, app):
        super().__init__(app)
        self.say = ui.hideable(ui.label("", "say", wrap=True))
        self.live = ui.label(platform.node(), "dim", "small")
        self.hello = ui.label("", "hello")
        self.hello.set_ellipsize(Pango.EllipsizeMode.END)
        head = ui.vbox(self.hello, self.say, self.live, gap=3)
        ui.cls(self.body, "lamp").set_spacing(20)
        self.weather = WeatherBox(app)
        edit = ui.button("✎  Edit home", lambda: self.app.win.set_editing(True), tip="Move, rename, hide or pin pages")
        edit.set_valign(Gtk.Align.CENTER)
        self.body.pack_start(ui.hbox(head, self.weather.widget, edit, gap=14, expand_first=True), False, False, 0)
        self.notes = ui.vbox(gap=8)
        self.body.pack_start(self.notes, False, False, 0)
        # the music and your devices: side by side if both are there and fit, or else one above the other
        self.music, self.devices = PlayerBox(app, self._rearrange), DeviceBox(app, self._rearrange)
        self.pair = Gtk.Box(spacing=16)
        self.pair.pack_start(self.music.widget, True, True, 0)
        self.pair.pack_start(self.devices.widget, True, True, 0)
        self.body.pack_start(self.pair, False, False, 0)
        self.quick = ui.vbox(gap=8)
        self.body.pack_start(self.quick, False, False, 0)
        self.doors = ui.Tiles(gap=12, row_gap=12)
        self.body.pack_start(self.doors, False, False, 0)
        self.rooms = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)  # what's behind each door; one shows at most
        self.body.pack_start(self.rooms, False, False, 0)
        self.columns, self._said, self._width, self._opening = 3, None, 0, False
        self._waiting = 0
        self.keyed = {}      # everything you can Tab to that fill() makes: {name: button}
        self.door, self.room, self.pins = {}, {}, None  # by category: the door, (its card, its page tiles)
        self.widget.connect("size-allocate", self._resized)

    # ------------------------------------------------------------ when it shows
    def shown(self):
        super().shown()
        self.music.shown()
        self.devices.shown()
        h = self._health()
        if h is not None and not h.looking and time.time() - h.looked > LOOK_EVERY:
            h.look()  # reads the log in the background, then calls refresh() here

    def hidden(self):
        super().hidden()
        self.music.hidden()
        self.devices.hidden()

    shutdown = hidden

    def _health(self):
        h = self.app.page("health")
        return h if hasattr(h, "found") else None  # (it's a plain message if the page crashed)

    def refresh(self):
        name = su.conf_get("home_name")
        put(self.hello, daily.hello(daily.account_name() if name is None else name))
        put(self.say, daily.line())  # every time: Home can stay open past midnight
        self.say.set_visible(su.conf_get("home_say", True))
        self.weather.tick()
        notes = list(self.app.vitals.notes)
        put(self.live, " · ".join(x for x in (platform.node(), hi.live(notes)) if x))
        h = self._health()
        said = hi.notices(time.time(), notes, self.app.vitals.full, trouble.fresh(h.found) if h is not None and h.looked else [],
                          backup.conf().get("last_ok"), space.notices(self.app.space), nag=not su.conf_get("home_no_nag"))
        if said == self._said:
            return
        self._said = said
        for ch in self.notes.get_children():
            ch.destroy()
        for level, title, detail, page in said:
            self.notes.pack_start(self._notice(level, title, detail, page), False, False, 0)
        self.notes.show_all()

    def _notice(self, level, title, detail, page):
        mark, style = MARKS[level]
        text = ui.vbox(ui.label(title, "b", wrap=True), ui.label(detail, "dim", "small", wrap=True), gap=1)
        there = self.app.page(page)
        btn = ui.button(f"Open {there.title if there else page.title()}", lambda: self.app.open_page(page))
        btn.set_valign(Gtk.Align.CENTER)
        row = Gtk.Box(spacing=12)
        icon = ui.label(mark, style)
        row.pack_start(icon, False, False, 0)
        row.pack_start(text, True, True, 0)
        row.pack_end(btn, False, False, 0)
        if title == hi.NO_BACKUP[1]:
            no = ui.button("Don't remind me", self._no_nag, "quiet", tip="If you back up some other way")
            no.set_valign(Gtk.Align.CENTER)
            row.pack_end(no, False, False, 0)
        return ui.cls(row, "card", "look-" + level)

    def _no_nag(self):
        su.conf_set("home_no_nag", True)
        self.refresh()
        self.status("OK. If you do back up with Tech Station, it still tells you when that gets old.")

    # ------------------------------------------------------------ how many side by side
    def _resized(self, _w, a):
        if a.width != self._width:
            self._width = a.width
            self._rearrange()

    def _rearrange(self):
        if not self._waiting:
            self._waiting = GLib.idle_add(self._settle)  # not while GTK is still handing out sizes

    def _settle(self):
        self._waiting = 0
        self._arrange()
        return False

    def _arrange(self):
        """Move the tiles to fit the window. Nothing is made again, so it's quick and your place is kept."""
        room = max(1, min(self._width - 60, WIDEST))
        edge = max(0, (self._width - 60 - WIDEST) // 2)
        for ch in self.body.get_children():
            if ch.get_margin_start() != edge:
                ch.set_margin_start(edge)
                ch.set_margin_end(edge)

        def fit(letters, extra):
            return max(1, int(room // (ui.chars_wide(self.widget, letters) + extra)))
        self.columns = fit(PAGE, 40)
        n = len(self.doors.tiles)
        self.doors.set_columns(ui.even_columns(n, fit(DOOR, 34)))
        for _card, tiles in self.room.values():
            tiles.set_columns(self.columns)
        if self.pins is not None:
            n = len(self.pins.tiles)
            self.pins.set_columns(max(min(4, fit(PIN, 40)), ui.even_columns(n, fit(PIN, 40))))
        self._arrange_pair(room)

    def _arrange_pair(self, room):
        side = self.devices.least()
        beside = (self.music.widget.get_visible() and self.devices.widget.get_visible() and
                  room - side - self.pair.get_spacing() >= ui.chars_wide(self.widget, SONG))
        self.pair.set_orientation(Gtk.Orientation.HORIZONTAL if beside else Gtk.Orientation.VERTICAL)
        self.pair.set_child_packing(self.devices.widget, not beside, True, 0, Gtk.PackType.START)
        side = max(side, int(room * 0.46)) if beside else 0
        self.devices.widget.set_size_request(side or -1, -1)
        self.devices.arrange(side or room)

    # ------------------------------------------------------------ pins, problems and doors
    def fill(self):
        """Draw it again: at startup, after Edit home, and when you pin something."""
        win = self.app.win
        if win is None:
            return
        had = win.get_focus()
        had = next((k for k, w in self.keyed.items() if w is had), None)
        self.keyed, self.door, self.room, self.pins = {}, {}, {}, None
        for box in (self.quick, self.rooms):
            for ch in box.get_children():
                ch.destroy()
        self.doors.clear()
        self._fill_quick(win)
        titles = {pid: p.title for pid, p in win.pages.items()}
        for g in win.groups:
            pages = [p for p in g["pages"] if p not in win.hidden_pages]
            if pages:
                icon, line = hi.door(g, pages, titles)
                self.doors.put(self._door(g, icon, line))
                self.rooms.pack_start(self._room(win, g, pages), False, False, 0)
        self.doors.show_all()
        self._arrange()
        self._open(su.conf_get("home_door"))
        if had:  # the button you were on is a new one now
            back = self.keyed.get(had) or self.keyed.get(had.replace("pin:", "page:"))
            if back is not None and back.get_mapped():
                back.grab_focus()

    def _fill_quick(self, win):
        mine = [p for p in hi.pins(win.pages) if p != self.id]
        if mine:
            self.pins = ui.Tiles()
            for pid in mine:
                b = Gtk.Button()
                name = ui.label(win.pages[pid].title, "b")
                b.add(ui.hbox(ui.Icon(hi.ICONS.get(pid, hi.ANY_ICON)), name, gap=10))
                b.set_tooltip_text(hi.ABOUT.get(pid))
                self.pins.put(self._page_button(win, b, pid, "pin"))
            self.quick.pack_start(self.pins, False, False, 0)
        if su.conf_get("home_ask", True):
            hide = ui.button("Hide", self._hide_ask, "quiet", tip="Settings can bring it back")
            self.quick.pack_start(ui.hbox(ui.label("What do you need?", "h"), hide), False, False, 0)
            flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=12, column_spacing=6, row_spacing=6)
            for say, page in hi.COMMON:
                if layout.INSIDE.get(page, page) in win.pages:
                    flow.add(ui.cls(ui.button(say, lambda page=page: self.app.open_page(page)), "pin"))
            for ch in flow.get_children():
                ch.set_can_focus(False)  # the button inside is what you tab to
            self.quick.pack_start(flow, False, False, 0)
        self.quick.show_all()
        self.quick.set_visible(bool(self.quick.get_children()))

    def _hide_ask(self):
        su.conf_set("home_ask", False)
        self.fill()
        self.status("Hidden. To get it back: Settings → “What do you need?”")

    def _door(self, g, icon, line):
        name, about = ui.label(g["name"], "h", x=0.5), ui.label(line, "dim", "small", wrap=True, x=0.5)
        about.set_justify(Gtk.Justification.CENTER)
        about.set_max_width_chars(22)
        b = Gtk.ToggleButton()
        b.add(ui.vbox(ui.Icon(icon, 36), name, about, gap=6))
        b.connect("toggled", self._toggled, g["id"])
        self.door[g["id"]] = self.keyed["door:" + g["id"]] = b
        return ui.describe(ui.cls(b, "door"), g["name"], line)

    def _room(self, win, g, pages):
        card, inside = ui.card()
        top = ui.hbox(ui.label(g["name"], "h"), expand_first=True)
        if set(hi.REPAIR) <= set(pages) and not set(hi.REPAIR) <= set(hi.pins()):
            top.pack_end(ui.button("Pin these to the top", self._pin_repair, tip="Handy if you fix PCs for people"), False, False, 0)
        inside.pack_start(top, False, False, 0)
        tiles = ui.Tiles(gap=18, row_gap=4)
        for pid in pages:
            text = ui.vbox(ui.label(win.pages[pid].title, "b"), gap=1)
            if pid in hi.ABOUT:
                text.pack_start(ui.label(hi.ABOUT[pid], "dim", "small", wrap=True), False, False, 0)
            text.set_valign(Gtk.Align.CENTER)
            b = Gtk.Button()
            b.set_relief(Gtk.ReliefStyle.NONE)
            b.add(ui.hbox(ui.Icon(hi.ICONS.get(pid, hi.ANY_ICON), 22), text, gap=12))
            tiles.put(self._page_button(win, b, pid, "page"))
        inside.pack_start(tiles, False, False, 0)
        self.room[g["id"]] = (card, tiles)
        return ui.hideable(card)

    def _page_button(self, win, b, pid, kind):
        b.connect("clicked", lambda *_: win.go(pid))
        b.connect("button-press-event", lambda b, ev: ev.button == 3 and self._menu(b, pid, ev))
        b.connect("popup-menu", lambda b: self._menu(b, pid))  # the Menu key, or Shift+F10
        self.keyed[f"{kind}:{pid}"] = b
        return ui.describe(ui.cls(b, "pin" if kind == "pin" else "tile"), win.pages[pid].title, hi.ABOUT.get(pid, ""))

    # ------------------------------------------------------------ opening a door
    def _open(self, gid):
        """Show one category's pages (or none). Only shows and hides: nothing is drawn again."""
        self._opening = True
        for k, b in self.door.items():
            b.set_active(k == gid)
            self.room[k][0].set_visible(k == gid)
        self._opening = False

    def _toggled(self, b, gid):
        if self._opening:
            return
        gid = gid if b.get_active() else None
        su.conf_set("home_door", gid)  # it's still open next time
        self._open(gid)
        if gid:
            card = self.room[gid][0]

            def placed(*_):  # it has its size now
                card.disconnect(waiting)
                GLib.idle_add(self._into_view, gid)
            waiting = card.connect("size-allocate", placed)

    def _into_view(self, gid):
        """Scroll just far enough to see what opened, without losing the doors."""
        if gid not in self.room:
            return False
        adj, card, door = self.widget.get_vadjustment(), self.room[gid][0], self.door[gid]
        bottom = card.translate_coordinates(self.body, 0, card.get_allocated_height() + 14)
        top = door.translate_coordinates(self.body, 0, -10)
        if bottom and top:
            to = min(top[1], bottom[1] - adj.get_page_size())
            if to > adj.get_value():
                adj.set_value(to)
        return False

    # ------------------------------------------------------------ pinning
    def _pin_repair(self):
        for pid in hi.REPAIR:
            hi.pin(pid, True)
        self.fill()
        self.status("Pinned Jobs, Toolkit stick and Data transfer. Right-click one to unpin it.")

    def _menu(self, b, pid, ev=None):
        m = Gtk.Menu()
        it = Gtk.MenuItem(label="Unpin" if pid in hi.pins() else "Pin to the top")
        it.connect("activate", lambda *_: (hi.pin(pid), self.fill()))
        m.append(it)
        m.show_all()
        m.attach_to_widget(self.widget)
        if ev is not None:
            m.popup_at_pointer(ev)
        else:
            m.popup_at_widget(b, Gdk.Gravity.SOUTH_WEST, Gdk.Gravity.NORTH_WEST, None)
            m.select_first(False)
        return True
