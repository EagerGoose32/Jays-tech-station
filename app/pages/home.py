"""Home: every page on one screen, the ones you pinned, and a line at the top when something needs a look."""
import platform
import time

from gi.repository import GLib, Gtk

import backup
import daily
import homeinfo as hi
import layout
import space
import sysutil as su
import trouble
import ui
from pages.healthtabs import MARKS
from pages.weatherbox import WeatherBox

CARD_WIDTH = 330    # a new column for every this many pixels
MOST_COLUMNS = 4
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
        head = ui.vbox(ui.label("Jay's Tech Station", "h1"), self.say, self.live, gap=3)
        self.weather = WeatherBox(app)
        edit = ui.button("✎  Edit home", lambda: self.app.win.set_editing(True), tip="Move, rename, hide or pin pages")
        edit.set_valign(Gtk.Align.CENTER)
        self.body.pack_start(ui.hbox(head, self.weather.widget, edit, gap=14, expand_first=True), False, False, 0)
        self.notes = ui.vbox(gap=8)
        self.body.pack_start(self.notes, False, False, 0)
        self.quick = ui.vbox(gap=8)
        self.body.pack_start(self.quick, False, False, 0)
        self.cards = Gtk.Box(spacing=14, homogeneous=True)
        self.body.pack_start(self.cards, False, False, 0)
        self.columns, self._said = 3, None
        self.widget.connect("size-allocate", self._resized)

    # ------------------------------------------------------------ when it shows
    def shown(self):
        super().shown()
        h = self._health()
        if h is not None and not h.looking and time.time() - h.looked > LOOK_EVERY:
            h.look()  # reads the log in the background, then calls refresh() here

    def _health(self):
        h = self.app.page("health")
        return h if hasattr(h, "found") else None  # (it's a plain message if the page crashed)

    def refresh(self):
        self.say.set_text(daily.line())  # every time: Home can stay open past midnight
        self.say.set_visible(su.conf_get("home_say", True))
        self.weather.tick()
        notes = list(self.app.vitals.notes)
        self.live.set_text(" · ".join(x for x in (platform.node(), hi.live(notes)) if x))
        h = self._health()
        said = hi.notices(time.time(), notes, self.app.vitals.full, trouble.fresh(h.found) if h is not None and h.looked else [],
                          backup.conf().get("last_ok"), space.notices(self.app.space))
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
        return ui.cls(row, "card", "look-" + level)

    # ------------------------------------------------------------ the pages
    def _resized(self, _w, a):
        n = max(1, min(MOST_COLUMNS, a.width // CARD_WIDTH))
        if n != self.columns:
            self.columns = n
            GLib.idle_add(lambda: (self.fill(), False)[1])  # not while GTK is still handing out sizes

    def fill(self):
        """Draw the pins and cards again: at startup, after Edit home, and when the window's width changes."""
        win = self.app.win
        if win is None:
            return
        for box in (self.quick, self.cards):
            for ch in box.get_children():
                ch.destroy()
        self._fill_quick(win)
        groups = [(g, [p for p in g["pages"] if p not in win.hidden_pages]) for g in win.groups]
        groups = [(g, pages) for g, pages in groups if pages]
        for col in hi.spread([len(pages) for _g, pages in groups], self.columns):
            box = ui.vbox(gap=14)
            for i in col:
                g, pages = groups[i]
                card, inside = ui.card(g["name"])
                inside.set_spacing(2)
                for pid in pages:
                    inside.pack_start(self._tile(win, pid), False, False, 0)
                box.pack_start(card, False, False, 0)
            self.cards.pack_start(box, True, True, 0)
        self.cards.show_all()

    def _tile(self, win, pid):
        text = ui.vbox(ui.label(win.pages[pid].title), gap=0)
        if pid in hi.ABOUT:
            about = ui.label(hi.ABOUT[pid], "dim", "small", wrap=True)
            about.set_max_width_chars(30)
            text.pack_start(about, False, False, 0)
        b = Gtk.Button()
        b.set_relief(Gtk.ReliefStyle.NONE)
        b.add(text)
        b.connect("clicked", lambda *_: win.go(pid))
        b.connect("button-press-event", self._menu, pid)
        return ui.cls(b, "tile")

    def _fill_quick(self, win):
        mine = [p for p in hi.pins(win.pages) if p != self.id]
        flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=12, column_spacing=6, row_spacing=6)
        if mine:
            self.quick.pack_start(ui.label("Pinned", "h"), False, False, 0)
            for pid in mine:
                b = ui.button(win.pages[pid].title, lambda pid=pid: win.go(pid), tip=hi.ABOUT.get(pid))
                b.connect("button-press-event", self._menu, pid)
                flow.add(ui.cls(b, "pin"))
        else:
            self.quick.pack_start(ui.label("What do you need?", "h"), False, False, 0)
            for say, page in hi.COMMON:
                if layout.INSIDE.get(page, page) in win.pages:
                    flow.add(ui.cls(ui.button(say, lambda page=page: self.app.open_page(page)), "pin"))
            if all(p in win.pages for p in hi.REPAIR):
                flow.add(ui.cls(ui.button("I fix PCs for people", self._pin_repair, tip="Pins the repair pages here"), "pin"))
        for ch in flow.get_children():
            ch.set_can_focus(False)  # the button inside is what you tab to
        self.quick.pack_start(flow, False, False, 0)
        self.quick.show_all()

    def _pin_repair(self):
        for pid in hi.REPAIR:
            hi.pin(pid, True)
        self.fill()
        self.status("Pinned Jobs, Toolkit stick and Data transfer. Right-click one to unpin it.")

    def _menu(self, _b, ev, pid):
        if ev.button != 3:
            return False
        m = Gtk.Menu()
        it = Gtk.MenuItem(label="Unpin" if pid in hi.pins() else "Pin to the top")
        it.connect("activate", lambda *_: (hi.pin(pid), self.fill()))
        m.append(it)
        m.show_all()
        m.attach_to_widget(self.widget)
        m.popup_at_pointer(ev)
        return True
