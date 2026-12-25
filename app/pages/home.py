"""Home: what's playing (or a few of your albums) beside what's connected, volume and screen, the pages, folders and apps you keep
here, common problems, a door to every category, and your movies and shows below. A line at the top when something needs a look or is still running."""
import os
import platform
import re
import time

from gi.repository import Gdk, Gio, GLib, Gtk, Pango

import backup
import daily
import homeinfo as hi
import jobs
import layout
import netcheck
import shelf
import space
import sysutil as su
import trouble
import ui
from pages.albumbox import AlbumBox
from pages.devicebox import DeviceBox, put
from pages.healthtabs import MARKS
from pages.playerbox import BIG, COVER, PlayerBox
from pages.shelfbox import Shelf
from pages.soundbox import Sound
from pages.strip import Strip
from pages.watchbox import WatchBox
from pages.weatherbox import WeatherBox

# How wide things want to be, in letters, so bigger text means fewer side by side
DOOR, PAGE = 19, 36
SONG = 56           # the music card, when it shares a row with your devices
LEAST = 88          # and the narrowest Home goes
WIDEST = 1400       # on a big screen everything stays together in the middle
# How roomy, by how much space there is: (between the parts, above and below what's on a door, its drawing)
ROOMY = ((22, 0, 36), (22, 20, 52), (34, 48, 62))
DOORS_EVERY = 60    # seconds between looks at the Wi-Fi, the VPN and your open jobs, for the lines on the doors
BUSY_EVERY = 2000   # ms between looks at what's still running
HELLO_AGAIN = 600   # seconds away from Home before it greets you with something else
LOOK_EVERY = 1800   # seconds between looks at the log from here (Health has its own, more often)


class HomePage(ui.Page):
    id = "home"
    title = "Home"
    icon = "go-home"
    poll_ms = 10000

    def __init__(self, app):
        super().__init__(app)
        self.widget.remove(self.widget.get_child())
        self.widget = ui.Shrinks(self.body, LEAST)
        self.say = ui.label("", "say", wrap=True)
        self.say.set_max_width_chars(110)  # on one line if there's room
        self.say_btn = Gtk.Button(halign=Gtk.Align.START)  # click it to swap between the two kinds
        self.say_mark, self.say_other = ui.Icon("swords", 14), ui.label("", "small")  # what you get if you click
        other = ui.cls(ui.hbox(self.say_mark, self.say_other, gap=5), "swap")
        other.set_valign(Gtk.Align.CENTER)
        self.say_btn.add(ui.hbox(self.say, other, gap=12))
        self.say_btn.connect("clicked", lambda *_: self._swap_say())
        ui.hideable(ui.cls(self.say_btn, "sayer"))
        self.live = ui.label(platform.node(), "dim", "small")
        self.hello = ui.label("", "hello")
        self.hello.set_ellipsize(Pango.EllipsizeMode.END)
        self._greeting, self._last_hello, self._left = None, None, 0  # (the hello, its part of the day), the one before, when you left
        head = ui.vbox(self.hello, self.say_btn, self.live, gap=3)
        ui.cls(self.body, "lamp").set_spacing(ROOMY[0][0])
        self.light = Gtk.CssProvider()  # the lamps in the cover's colors, while there's music. Empty: the time of day
        self.body.get_style_context().add_provider(self.light, Gtk.STYLE_PROVIDER_PRIORITY_USER)
        self._lit = self._cover_colors = self._poster_colors = None
        self.weather = WeatherBox(app)
        self.shelf = Shelf(app, self._rearrange)
        edit = Gtk.Button(valign=Gtk.Align.CENTER, tooltip_text="Edit home: move, rename, hide or pin pages")
        edit.add(ui.Icon("pencil", 16))
        edit.connect("clicked", lambda *_: self.app.win.set_editing(True))
        ui.describe(ui.cls(edit, "quiet", "round"), "Edit home")
        tools = ui.hbox(self.shelf.add, edit, gap=2)
        self.body.pack_start(ui.hbox(head, self.weather.widget, tools, gap=14, expand_first=True), False, False, 0)
        # what needs a look, and what's still running. Hidden when empty, or it would leave a gap
        self.hi_card, self.notes, self.busy = ui.hideable(self._welcome()), ui.hideable(ui.vbox(gap=8)), ui.hideable(ui.vbox(gap=8))
        for box in (self.hi_card, self.notes, self.busy):
            self.body.pack_start(box, False, False, 0)
        # the music and your devices: side by side if both are there and fit, or else one above the other
        self.sound = Sound(app)
        self.music, self.devices = PlayerBox(app, self._music_moved, self.sound, self._tint), DeviceBox(app, self._rearrange)
        self.albums = AlbumBox(app, self._rearrange, lambda: self._turn(False))  # in the music's place when it's quiet
        self.albums.played = lambda: self._turn(False)
        self.music.turn = self._turn
        self.pair = ui.hideable(Gtk.Box(spacing=16))
        self.pair.pack_start(self.music.widget, True, True, 0)
        self.pair.pack_start(self.albums.widget, True, True, 0)
        self.side = ui.vbox(self.devices.widget, gap=12)  # your devices, with the moods under them if there are no sliders
        self.pair.pack_start(self.side, True, True, 0)
        self.side.show()
        self.body.pack_start(self.pair, False, False, 0)
        self.strip = Strip(app, self.sound)
        self.body.pack_start(self.strip.widget, False, False, 0)
        self.sound.views.append(self)  # (update() below)
        self.quick = ui.hideable(ui.vbox(gap=10))
        self.ask = ui.vbox(gap=8)
        self.quick.pack_start(self.shelf.tiles, False, False, 0)
        self.quick.pack_start(self.ask, False, False, 0)
        self.body.pack_start(self.quick, False, False, 0)
        self.doors = ui.Tiles(gap=12, row_gap=12)
        self.body.pack_start(self.doors, False, False, 0)
        self.rooms = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)  # what's behind each door; one shows at most
        self.body.pack_start(self.rooms, False, False, 0)
        self.watch = WatchBox(app, self._rearrange, self._poster_tint, self._reveal)
        self.body.pack_start(self.watch.widget, False, False, 0)
        self.columns, self._size, self._opening, self.tall, self._zoom = 3, (0, 0), False, 0, 1.0
        self._waiting = self._busy_src = 0
        self.facts, self._asked, self._asking = {}, None, False  # for the lines on the doors, and when we last looked
        self.rows, self.jobs = {}, {}   # the notices and what's running: {which one: its row}
        self.keyed = {}      # everything you can Tab to that fill() makes: {name: button}
        self.door, self.room, self.open = {}, {}, None  # by category: the door, (its card, its page tiles), and which one is open
        self.widget.connect("size-allocate", self._resized)

    # ------------------------------------------------------------ when it shows
    def shown(self):
        if self._left and time.monotonic() - self._left > HELLO_AGAIN:
            self._greeting = None  # you've been away: say something else
        super().shown()
        for part in (self.sound, self.albums, self.music, self.devices, self.strip, self.shelf, self.watch):
            part.shown()
        self._show_busy()
        if not self._busy_src:
            self._busy_src = GLib.timeout_add(BUSY_EVERY, lambda: (self._show_busy(), True)[1])
        h = self._health()
        if h is not None and not h.looking and time.time() - h.looked > LOOK_EVERY:
            h.look()  # reads the log in the background, then calls refresh() here

    def hidden(self):
        super().hidden()
        self._left = time.monotonic()
        if self._busy_src:
            GLib.source_remove(self._busy_src)
            self._busy_src = 0
        for part in (self.sound, self.albums, self.music, self.devices, self.strip, self.shelf, self.watch):
            part.hidden()

    shutdown = hidden

    def update(self, _state):
        """The sound changed: is there anything in the strip now, and who gets to say where the sound goes?"""
        self.strip.settle()
        self.devices.sound_changed(self.sound.state)
        self._music_moved()

    def _tint(self, colors):
        """The room takes on the cover's colors, or those of the movie you're looking at."""
        self._cover_colors = colors
        self._light_up()

    def _poster_tint(self, colors):
        self._poster_colors = colors
        self._light_up()

    def _light_up(self):
        colors = (self._poster_colors or self._cover_colors) if su.conf_get("home_glow", True) else None
        if colors != self._lit:
            self._lit = colors
            self.light.load_from_data(ui.lamps(*colors) if colors else b"")

    def _turn(self, to_albums):
        """Turn the music card over: the song on one side, your albums on the other. The keyboard and the controller go along."""
        self.albums.land = to_albums  # it may still have to look for them
        self.music.step_aside(to_albums)
        if not to_albums and self.music.flip.get_mapped():
            self.music.flip.grab_focus()

    def _music_moved(self):
        there = self.music.widget.get_visible()
        self.music.volume.set_visible(bool(self.sound.state) and su.conf_get("home_volume", True))
        self.strip.volume.show_pick(not (there and self.music.volume.get_visible()))
        self.music.flip.set_visible(su.conf_get("home_albums", True))
        self.albums.want(self.music.asked and not there, self.music.now is not None)
        self._rearrange()

    def _health(self):
        h = self.app.page("health")
        return h if hasattr(h, "found") else None  # (it's a plain message if the page crashed)

    def refresh(self):
        now = time.time()
        self._show_hello()
        self._show_say()  # every time: Home can stay open past midnight
        ctx, light = self.body.get_style_context(), daily.part()
        for part in daily.PARTS:
            if ctx.has_class(part) != (part == light):
                (ctx.add_class if part == light else ctx.remove_class)(part)
        self.weather.tick()
        self.watch.look()
        notes, vitals = list(self.app.vitals.notes), self.app.vitals
        self.facts["live"] = hi.live(notes)
        put(self.live, " · ".join(x for x in (platform.node(), "" if "system" in self.door else self.facts["live"]) if x))
        self._ask_doors()
        self._show_doors()
        h = self._health()
        found = trouble.fresh(h.found) if h is not None and h.looked else None
        backed_up = backup.conf().get("last_ok")
        new = bool(su.conf_get("home_new"))
        self.hi_card.set_visible(new)
        self._show_notices(hi.notices(now, notes, vitals.full, found or [], backed_up, space.notices(self.app.space),
                                      nag=not new and hi.nag(now), big=self.app.biggest() if vitals.full else ()))
        self.shelf.page_lines(drives=self.app.space.drives, last_backup=backed_up, found=found, last_scan=su.conf_get("pentest_last"))

    # ------------------------------------------------------------ the lines on the doors
    def _ask_doors(self):
        if self._asking or self._asked and time.monotonic() - self._asked < DOORS_EVERY:
            return
        self._asking, self._asked = True, time.monotonic()

        def ask():
            out = {}
            for what, look in (("signal", lambda: netcheck.active_wifi().get("signal")), ("vpn", lambda: netcheck.check_vpn()["title"]),
                               ("jobs", lambda: len(jobs.jobs("open")) if os.path.exists(jobs.db_path()) else 0)):
                try:
                    out[what] = look()
                except Exception as e:  # noqa: BLE001  then that door has no line
                    print("home doors:", what, e)
            return out

        def got(r):
            self._asking = False
            if not isinstance(r, Exception):
                self.facts.update(r, online=Gio.NetworkMonitor.get_default().get_network_available())
                self._show_doors()
        su.background(ask, got)

    def _show_doors(self):
        self.facts["devices"] = len(self.devices.cards) if self.devices.widget.get_visible() else 0
        for gid, b in self.door.items():
            text = hi.door_line(gid, self.facts)
            if text != b.live.get_text():
                b.live.set_text(text)
                b.live.set_visible(bool(text))
                ui.describe(b, b.title, f"{text}. {b.about}" if text else b.about)

    def _show_hello(self):
        """It stays the same while you're looking, until the time of day changes."""
        name, line = su.conf_get("home_name"), None
        if su.conf_get("home_hellos", True):
            if self._greeting is None or self._greeting[1] != daily.part():
                self._greeting = daily.pick_hello(self._last_hello), daily.part()
                self._last_hello = self._greeting[0]
            line = self._greeting[0]
        put(self.hello, daily.hello(daily.account_name() if name is None else name, line=line))

    def _show_say(self):
        sharp = bool(su.conf_get("home_sharp", False))
        put(self.say, daily.line(sharp=sharp))
        self.say_mark.change("heart" if sharp else "swords")
        put(self.say_other, "Kind" if sharp else "Sharp")
        tip = "Click for a kind word instead" if sharp else "Click for old wisdom on standing your ground and seeing through people"
        if self.say_btn.get_tooltip_text() != tip:
            self.say_btn.set_tooltip_text(tip)
        self.say_btn.set_visible(su.conf_get("home_say", True))

    def _swap_say(self):
        su.conf_set("home_sharp", not su.conf_get("home_sharp", False))
        self._show_say()

    def _show_notices(self, said):
        """The ones that stay only get new words, so a button you're on doesn't vanish under you every time a number changes."""
        want = {}
        for level, title, detail, page in said:
            n = 0
            while (level, page, n) in want:
                n += 1
            want[(level, page, n)] = title, detail
        if list(want) != list(self.rows):
            for ch in self.notes.get_children():
                ch.destroy()
            self.rows = {}
            for key, (title, detail) in want.items():
                self.rows[key] = row = self._notice(key[0], title, detail, key[1])
                self.notes.pack_start(row, False, False, 0)
                row.show_all()
            self.notes.set_visible(bool(want))
            self._rearrange()
        for key, (title, detail) in want.items():
            put(self.rows[key].title, title)
            put(self.rows[key].detail, detail)

    def _notice(self, level, title, detail, page):
        mark, style = MARKS[level]
        head, small = ui.label(title, "b", wrap=True), ui.label(detail, "dim", "small", wrap=True)
        text = ui.vbox(head, small, gap=1)
        there = self.app.page(page)
        btn = ui.button(f"Open {there.title if there else page.title()}", lambda: self.app.open_page(page))
        btn.set_valign(Gtk.Align.CENTER)
        row = Gtk.Box(spacing=12)
        row.title, row.detail = head, small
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

    # ------------------------------------------------------------ still running
    def _show_busy(self):
        """One quiet line for a backup, a recording, a drive… Only what kind of job it is, and only while it runs."""
        jobs = {}
        for pid, (what, _then) in self.app.running():
            jobs.setdefault(pid, what)
        if list(jobs) != list(self.jobs):
            for ch in self.busy.get_children():
                ch.destroy()
            self.jobs = {}
            for pid in jobs:
                row = Gtk.Box(spacing=12)
                row.what, row.how, row.bar = ui.label("", "b"), ui.label("", "dim", "small"), ui.cls(ui.level(0), "thin")
                row.what.set_ellipsize(Pango.EllipsizeMode.END)
                row.pack_start(ui.Icon(hi.ICONS.get(layout.INSIDE.get(pid, pid), hi.ANY_ICON), 18), False, False, 0)
                for w in (row.what, row.how, row.bar):
                    row.pack_start(w, False, False, 0)
                row.pack_end(ui.button("Open", lambda pid=pid: self.app.open_page(pid), "quiet"), False, False, 0)
                self.jobs[pid] = ui.cls(row, "card", "slim")
                self.busy.pack_start(row, False, False, 0)
                row.show_all()
            self.busy.set_visible(bool(jobs))
            self._rearrange()
        for pid, what in jobs.items():
            row, m = self.jobs[pid], re.match(r"(.*), (\d+)% done$", what)
            put(row.what, m[1] if m else what)
            put(row.how, f"{m[2]}% done" if m else "Still running")
            row.bar.set_visible(bool(m))
            if m:
                row.bar.set_value(int(m[2]) / 100)

    # ------------------------------------------------------------ someone new
    def _welcome(self):
        text = ui.vbox(ui.label("New here? Welcome!", "b"), ui.label("Three easy things to start with. All of it can wait, and nothing breaks if "
                                                                     "you just look around.", "dim", "small", wrap=True), gap=1)
        done = ui.button("Got it", self._met, "quiet")
        done.set_valign(Gtk.Align.START)
        steps = Gtk.Box(spacing=6)
        for say, fn in (("Tell it my name", lambda: self.app.open_page("settings")), ("Connect my headphones", lambda: self.devices._add()),
                        ("Back up my files", lambda: self.app.open_page("backups"))):
            steps.pack_start(ui.button(say, fn), False, False, 0)
        return ui.cls(ui.vbox(ui.hbox(text, done, expand_first=True), steps, gap=10), "card")

    def _met(self):
        su.conf_set("home_new", False)
        self.refresh()
        self._rearrange()
        self.status("Have fun. The search box at the top understands plain words, if you're ever looking for something.")

    # ------------------------------------------------------------ how many side by side
    def _resized(self, _w, a):
        if (a.width, a.height) != self._size:
            self._size = a.width, a.height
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
        width, high = self._size
        self._show_doors()
        self._place_strip()
        room = max(1, min(width - ui.px(60), ui.px(WIDEST)))
        edge = max(0, (width - ui.px(60) - ui.px(WIDEST)) // 2)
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
        self.watch.arrange(room)
        # bigger things when there's room for all of them. What's behind an open door and your movies don't count: you scroll to those anyway
        for tall in ((2, 1, 0) if high > ui.px(700) else (0,)):
            self._grow(tall)
            self._arrange_pair(room)
            inside = sum(w.get_preferred_height_for_width(room)[1] + self.body.get_spacing()
                         for w, there in ((self.rooms, self.open), (self.watch.widget, self.watch.widget.get_visible())) if there)
            if not tall or self.body.get_preferred_height_for_width(max(1, width))[1] - inside <= high:
                break

    def _grow(self, tall):
        if (tall, ui.ZOOM) != (self.tall, self._zoom):
            self.tall, self._zoom = tall, ui.ZOOM
            gap, air, icon = ROOMY[tall]
            gap, air = ui.px(gap), ui.px(air)
            self.body.set_spacing(gap)
            self.music.cover.resize(ui.px(BIG if tall else COVER))
            for b in self.door.values():
                b.icon.resize(icon)
                b.inside.set_margin_top(air)
                b.inside.set_margin_bottom(air)

    def _place_strip(self):
        """Only the moods in it? Then they go under your devices, instead of on a long and nearly empty card."""
        box, now = self.strip.widget, self.strip.widget.get_parent()
        want = self.side if self.strip.bare and self.devices.widget.get_visible() else self.body
        if want is not now:
            now.remove(box)
            want.pack_start(box, False, False, 0)
            if want is self.body:
                want.reorder_child(box, self.body.get_children().index(self.pair) + 1)
            box.set_margin_start(0)
            box.set_margin_end(0)

    def _arrange_pair(self, room):
        side, low = self.devices.least(), self.strip.widget.get_parent() is self.side
        music, albums, devices = (x.widget.get_visible() for x in (self.music, self.albums, self.devices))
        self.pair.set_visible(music or albums or devices)
        song = room - side - self.pair.get_spacing()  # what's left for the music
        self.music.fit(song)
        need = self.albums.least() if albums else self.music.widget.get_preferred_width()[0]
        beside = (music or albums and not self.albums.slim) and devices and song >= max(ui.chars_wide(self.widget, SONG), need)
        if not beside:
            self.music.fit(room)
        self.pair.set_orientation(Gtk.Orientation.HORIZONTAL if beside else Gtk.Orientation.VERTICAL)
        self.pair.set_child_packing(self.side, not beside, True, 0, Gtk.PackType.START)
        side = max(side, min(int(room * 0.46), room - self.pair.get_spacing() - need)) if beside else 0
        self.albums.fit(room - side - self.pair.get_spacing() if beside else room, self.tall)
        self.side.set_visible(devices)
        self.side.set_size_request(side or -1, -1)
        self.devices.arrange(side or room)
        self.strip.arrange((side or room) if low else room - 34)

    # ------------------------------------------------------------ pins, problems and doors
    def fill(self):
        """Draw it again: at startup, after Edit home, and when you pin something."""
        win = self.app.win
        if win is None:
            return
        had = win.get_focus()
        had = next((k for k, w in self.keyed.items() if w is had), None)
        self.keyed, self.door, self.room, self.tall, self._zoom = {}, {}, {}, 0, 0
        self.body.set_spacing(ui.px(ROOMY[0][0]))
        self.music.cover.resize(ui.px(COVER))
        for box in (self.ask, self.rooms):
            for ch in box.get_children():
                ch.destroy()
        self.doors.clear()
        for pid, b in self.shelf.fill(win, self._pinned).items():
            self.keyed["pin:" + pid] = b
        self._fill_ask(win)
        titles = {pid: p.title for pid, p in win.pages.items()}
        for g in win.groups:
            pages = [p for p in g["pages"] if p not in win.hidden_pages]
            if pages:
                icon, line = hi.door(g, pages, titles)
                self.doors.put(self._door(g, icon, line))
                self.rooms.pack_start(self._room(win, g, pages), False, False, 0)
        self.doors.show_all()
        self._tint(self.music.colors if self.music.now else None)
        self.watch.look()
        self.strip.refresh()
        self._music_moved()
        self._arrange()
        self._open(self.open)
        if had:  # the button you were on is a new one now
            back = self.keyed.get(had) or self.keyed.get(had.replace("pin:", "page:"))
            if back is not None and back.get_mapped():
                back.grab_focus()
        if self._poll_src:  # you're looking at it: the small lines too, not in ten seconds
            self.refresh()

    def _pinned(self, b, pid):
        b.connect("button-press-event", lambda b, ev: ev.button == 3 and self._menu(b, pid, ev))
        b.connect("popup-menu", lambda b: self._menu(b, pid))

    def _fill_ask(self, win):
        """Common problems, in your own words. The whole row while you're new, and one line once you have things of your own here."""
        if su.conf_get("home_ask", True):
            flow = ui.Flow(gap=6, row_gap=6)
            for say, page in hi.COMMON:
                if page.startswith(shelf.APP):
                    info = shelf.app(page[len(shelf.APP):])
                    if info:
                        flow.put(ui.cls(ui.button(say, lambda info=info: self.shelf.start(info), tip=f"Opens {info.get_display_name()}"), "pin"))
                elif layout.INSIDE.get(page, page) in win.pages:
                    flow.put(ui.cls(ui.button(say, lambda page=page: self.app.open_page(page)), "pin"))
            if hi.chosen() and hi.pins(win.pages):
                more = Gtk.ToggleButton()
                arrow = ui.Icon("chevron-down", 14)
                more.add(ui.hbox(ui.label("Something wrong? Tell me what you need", "small"), arrow, gap=7))
                more.connect("toggled", lambda w: flow.set_visible(w.get_active()))
                more.set_margin_start(-8)
                row = ui.hbox(ui.cls(more, "quiet"))
                ui.hideable(flow)
                self.keyed["ask"] = more
            else:
                hide = ui.button("Hide", self._hide_ask, "quiet", tip="Settings can bring it back")
                row = ui.hbox(ui.label("What do you need?", "h"), hide)
            self.ask.pack_start(row, False, False, 0)
            self.ask.pack_start(flow, False, False, 0)
        self.ask.show_all()
        self.ask.set_visible(bool(self.ask.get_children()))
        self.quick.set_visible(bool(self.ask.get_children() or self.shelf.tiles.tiles))

    def _hide_ask(self):
        su.conf_set("home_ask", False)
        self.fill()
        self.status("Hidden. To get it back: Settings → “What do you need?”")

    def _door(self, g, icon, line):
        name, about = ui.label(g["name"], "h", x=0.5), ui.label(line, "dim", "small", wrap=True, x=0.5)
        about.set_justify(Gtk.Justification.CENTER)
        about.set_max_width_chars(22)
        b = Gtk.ToggleButton()
        b.icon, b.live = ui.Icon(icon, 36), ui.hideable(ui.label("", "lively", wrap=True, x=0.5))
        b.live.set_justify(Gtk.Justification.CENTER)
        b.title, b.about = g["name"], line
        b.inside = ui.vbox(b.icon, name, b.live, about, gap=6)
        b.add(b.inside)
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
            b.connect("clicked", lambda _b, pid=pid: win.go(pid))
            self._pinned(b, pid)  # the same menu as when it's pinned: right-click, the Menu key, or Shift+F10
            self.keyed["page:" + pid] = b
            tiles.put(ui.describe(ui.cls(b, "tile"), win.pages[pid].title, hi.ABOUT.get(pid, "")))
        inside.pack_start(tiles, False, False, 0)
        self.room[g["id"]] = (card, tiles)
        return ui.hideable(card)

    # ------------------------------------------------------------ opening a door
    def _open(self, gid):
        """Show one category's pages (or none). Only shows and hides: nothing is drawn again. It stays open while Tech Station runs,
        and starts closed: on a small window it would be below the edge, where it only looks like nothing opened."""
        self.open = gid if gid in self.door else None
        self._opening = True
        for k, b in self.door.items():
            b.set_active(k == gid)
            self.room[k][0].set_visible(k == gid)
        self.rooms.set_visible(self.open is not None)  # empty, it would still leave a gap
        self._opening = False

    def _toggled(self, b, gid):
        if self._opening:
            return
        gid = gid if b.get_active() else None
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

    def _reveal(self, w):
        """Scroll just far enough to see all of it, or its top if it's too big."""
        at, adj = w.translate_coordinates(self.body, 0, 0), self.widget.get_vadjustment()
        if at and w.get_mapped():
            top, bottom = at[1] - 60, at[1] + w.get_allocated_height() + 30
            if top < adj.get_value() or bottom > adj.get_value() + adj.get_page_size():
                adj.set_value(max(0, min(top, bottom - adj.get_page_size()) if bottom - top <= adj.get_page_size() else top))

    # ------------------------------------------------------------ pinning
    def _pin_repair(self):
        for pid in hi.REPAIR:
            hi.pin(pid, True)
        self.fill()
        self.status("Pinned Jobs, Toolkit stick and Data transfer. Right-click one to unpin it.")

    def _menu(self, b, pid, ev=None):
        m, mine = Gtk.Menu(), hi.pins()

        def item(text, fn):
            it = Gtk.MenuItem(label=text)
            it.connect("activate", lambda *_: (fn(), self.fill()))
            m.append(it)
        if pid in mine:
            item("Take it off" if shelf.ours(pid) else "Unpin", lambda: hi.pin(pid, False))
            shown = [p for p in hi.pins(self.app.win.pages) if p in self.shelf.items]
            if pid in shown[1:]:
                item("Move left", lambda: hi.move(pid, mine.index(shown[shown.index(pid) - 1]) - mine.index(pid)))
            if pid in shown[:-1]:
                item("Move right", lambda: hi.move(pid, mine.index(shown[shown.index(pid) + 1]) - mine.index(pid)))
        else:
            item("Pin to the top", lambda: hi.pin(pid, True))
        m.show_all()
        m.attach_to_widget(self.widget)
        m.connect("selection-done", lambda m: GLib.idle_add(lambda: (m.destroy(), False)[1]))
        if ev is not None:
            m.popup_at_pointer(ev)
        else:
            m.popup_at_widget(b, Gdk.Gravity.SOUTH_WEST, Gdk.Gravity.NORTH_WEST, None)
            m.select_first(False)
        return True
