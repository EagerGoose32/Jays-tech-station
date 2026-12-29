"""A few albums from your own shelf, in the place on Home that's empty when nothing plays. Click one and it starts. While something
does play, the button on the music card turns it over to these."""
import time

from gi.repository import Gdk, Gio, GLib, Gtk, Pango

import albums as al
import mix
import players as pl
import shelf
import sysutil as su
import ui
from pages.playerbox import Cover, picture
from pages.shufflebox import ShuffleOptions

FEW, MOST = 3, 6         # covers side by side
SMALL, BIG = 118, 190    # pixels, and on a small screen:
TIGHT = 98, 112
ROOMY = 236              # on the Media page, which has the room
GAP, EDGE = 14, 36       # between them, and what the card takes around them
AGAIN = 1800             # seconds before we look through the folder again
SETTLE = 500             # ms, when drives come and go


class AlbumTile:
    def __init__(self, a, pix, play, menu):
        self.album = a
        self.cover = Cover()
        self.cover.set(pix)
        name, by = ui.label(a["name"], "b"), ui.label(a["by"], "dim", "small")
        for w in (name, by):
            w.set_ellipsize(Pango.EllipsizeMode.END)
            w.set_max_width_chars(1)
        text = ui.vbox(name, by, gap=0)
        self.widget = Gtk.Button()
        self.widget.add(ui.vbox(self.cover, text, gap=8))
        self.widget.set_tooltip_text(f"Play {a['name']}")
        ui.describe(ui.cls(self.widget, "album"), f"Play {a['name']}", a["by"])
        self.widget.connect("clicked", lambda *_: play(a))
        self.widget.connect("button-press-event", lambda _b, ev: ev.button == 3 and menu(a, ev))
        self.widget.connect("popup-menu", lambda _b: menu(a, None))


class AlbumBox:
    def __init__(self, app, moved, back, roomy=False):
        """moved(): it comes, goes or needs other room. back(): you want the song card again. roomy: on the Media page, where it always
        stays and nothing needs to make place for it."""
        self.roomy = roomy
        self.app, self.moved, self.on = app, moved, False
        self.all, self.looked, self.top, self.why = None, 0, "", ""  # the albums (None: not looked yet), when, where, and what's wrong there
        self.tiles, self.seen, self.wanted = [], [], False
        self.land = False  # go to the first cover as soon as there is one
        self._turn = self._due = 0
        self._busy, self._sigs, self.monitor = False, [], None
        self.title = ui.label("From your shelf" if roomy else "It's quiet in here", "h")
        self.others = ui.button("Others", self.deal, "quiet", tip="Take six others off the shelf")
        self.back = ui.hideable(ui.button("Back to the song", back, "quiet"))
        self.menu = Gtk.Menu()
        self.dots = Gtk.MenuButton(label="⋮", popup=self.menu, valign=Gtk.Align.CENTER, tooltip_text="Which folder, and which player")
        ui.describe(ui.cls(self.dots, "quiet"), "More for the album shelf")
        self.menu.connect("show", lambda *_: self._fill_menu())
        self._fill_menu()
        top = Gtk.Box(spacing=6)
        top.pack_start(self.title, True, True, 0)
        self.mix = ui.button("Shuffle…", self.shuffle_options, "quiet", tip="Songs by chance, your way: all of them, the ones you love, whole albums…")
        for w in (self.dots, self.others, self.mix, self.back):
            top.pack_end(w, False, False, 0)
        self.row = Gtk.Box(spacing=GAP, homogeneous=True)
        self.full = ui.hideable(ui.vbox(top, self.row, gap=10))
        # no albums: one line, and only until you say you don't want it
        self.said = ui.label("", "dim", wrap=True)
        self.do, self.no = ui.button("Pick a folder…", self.pick_folder), ui.button("Hide", self._hide, "quiet", tip="Settings can bring it back")
        self.drives = ui.hideable(ui.button("Open Drives", lambda: self.app.open_page("drives")))
        for w in (self.do, self.no, self.drives):
            w.set_valign(Gtk.Align.CENTER)
        self.line = ui.hideable(ui.hbox(ui.Icon("music", 20), self.said, self.drives, self.do, self.no, gap=10))
        self.line.set_child_packing(self.said, True, True, 0, Gtk.PackType.START)
        self.no.set_no_show_all(roomy)
        self.no.set_visible(not roomy)
        self.widget = ui.hideable(ui.vbox(self.full, self.line, gap=0))
        ui.cls(self.line if roomy else self.widget, "card")

    # ------------------------------------------------------------ when it shows
    def shown(self):
        self.on = True
        if not su.FAKE and self.monitor is None:
            self.monitor = Gio.VolumeMonitor.get()
        if self.monitor and not self._sigs:
            self._sigs = [self.monitor.connect(s, self._changed) for s in ("mount-added", "mount-removed")]
        if self.wanted:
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
        """A drive came or went. Maybe the one with your music."""
        if not self._due:
            self._due = GLib.timeout_add(SETTLE, self._settled)

    def _settled(self):
        self._due = 0
        if self.wanted:
            self.look()
        return False

    def want(self, on, playing=False):
        """Home says whether it's our turn. playing: there's a song card to go back to."""
        on = on and (self.roomy or su.conf_get("home_albums", True))
        self.back.set_visible(playing)
        say = "From your shelf" if self.roomy else "Pick an album" if playing else "It's quiet in here"
        if self.title.get_text() != say:
            self.title.set_text(say)
        if on != self.wanted:
            self.wanted = on
            if on and self.on:
                self.look()
        self._settle()

    @property
    def slim(self):
        return not self.tiles

    def _settle(self):
        show = self.wanted and (bool(self.tiles) or self.all is not None or bool(self.why))
        self.full.set_visible(bool(self.tiles))
        self.line.set_visible(not self.tiles)
        if self.widget.get_visible() != show:
            self.widget.set_visible(show)
            self.moved()
        if self.land and show and self.tiles:
            self.land = False
            GLib.idle_add(lambda: (self.tiles and self.tiles[0].widget.grab_focus(), False)[1])

    # ------------------------------------------------------------ finding albums
    def look(self, afresh=False):
        """Is the folder there, and what's in it? Looking through it is quick, but not every time you come by."""
        if self._busy:
            return
        self._busy, top = True, al.folder()
        old = None if afresh or top != self.top or time.time() - self.looked > AGAIN else self.all or None

        def work():
            why = al.missing(top)
            return why, [] if why else al.scan(top) if old is None else old

        def done(r):
            self._busy = False
            why, found = ("It can't be read", []) if isinstance(r, Exception) else r
            if top != al.folder():  # you picked another one meanwhile
                return self.look(True)
            fresh = found is not old or why != self.why
            self.why, self.top, self.all = why, top, None if why else found
            if why or old is None:
                self.looked = 0 if why else time.time()
            if why or not found:
                self._place([])
                self._say_why(top)
            elif fresh or not self.tiles:
                self.deal()
        su.background(work, done)

    def _say_why(self, top):
        mine = su.conf_get("music_dir")
        away = bool(mine) and self.why == "Not plugged in"
        self.said.set_text(f"Your music is on a drive that isn't open: {top}" if away else
                           f"No albums in {shelf.folder_name(top)}. They should each be in a folder of their own." if mine else
                           "Got music on this PC? Show me the folder, and your albums show up here." if self.roomy else
                           "Got music on this PC? Show me the folder, and a few albums wait here when it's quiet.")
        self.drives.set_visible(away)
        self.do.set_label("Another folder…" if mine else "Pick a folder…")

    def deal(self):
        """Six by chance."""
        all_, but = self.all, set(self.seen)
        if not all_:
            return
        self._turn += 1
        turn, size = self._turn, 2 * BIG * max(1, self.widget.get_scale_factor())
        self.others.set_sensitive(False)

        def work():
            return [(a, picture(a.pop("cover"), size) if a["cover"] else a.pop("cover")) for a in al.some(all_, MOST, but)]

        def done(r):
            if turn != self._turn:
                return
            self.others.set_sensitive(True)
            if isinstance(r, Exception):
                print("albums:", r)
                r = []
            self._place(r)
        su.background(work, done)

    def _place(self, got):
        had = any(t.widget.has_focus() for t in self.tiles)
        for t in self.tiles:
            t.widget.destroy()
        self.tiles = [AlbumTile(a, pix, self.play, self._album_menu) for a, pix in got]
        self.seen = (self.seen + [t.album["path"] for t in self.tiles])[-MOST * 3:]
        for t in self.tiles:
            self.row.pack_start(t.widget, True, True, 0)
            t.widget.show_all()
        if had and self.tiles:
            self.tiles[0].widget.grab_focus()
        self._settle()
        self.moved()

    # ------------------------------------------------------------ fitting in
    @staticmethod
    def least():
        return FEW * ui.px(SMALL) + (FEW - 1) * GAP + EDGE + FEW * 12

    def fit(self, room, tall):
        """As many covers as fit, and then as big as they can be."""
        if not self.tiles:
            return
        room, pad = room - (0 if self.roomy else EDGE), ui.px(12)  # (what the button takes around its cover)
        small, most = map(ui.px, (SMALL, ROOMY if self.roomy else BIG) if tall else (SMALL, 140) if self.roomy else TIGHT)
        n = max(1, min(len(self.tiles), MOST, int((room + GAP) // (small + pad + GAP))))
        size = max(60, min(most, int((room - GAP * (n - 1)) // n - pad)))
        for i, t in enumerate(self.tiles):
            t.widget.set_visible(i < n)
            t.cover.resize(size)

    # ------------------------------------------------------------ playing one
    def play(self, a, ask=False):
        self._put_on(lambda _app: al.songs(a["path"]), a["name"], f"{a['name']} isn't there any more.", ask)

    def shuffle(self):
        """Songs your own way (mix.py), in the order they were drawn."""
        def songs(app):
            files = mix.make(al.folder())
            if files and app:
                pl.in_order(app)  # or your player would shuffle them once more
            return files
        self._put_on(songs, "a shuffle", "No songs like that. Try other shuffle options, or check that your music drive is plugged in.",
                     then=lambda app: GLib.timeout_add(4000, lambda: (su.background(lambda: pl.in_order(app)), False)[1]))  # one that had to start first

    def _put_on(self, find, name, none, ask=False, then=lambda _app: None):
        """find(which player): the files, off the GTK thread. none: what to say if there aren't any."""
        all_ = al.apps()
        info = None if ask else al.chosen(all_)
        if info is None and not su.FAKE:
            if not all_:
                return self.app.say("There's no music player on this PC yet. Software Manager has plenty.")
            info = PlayerPicker(self.app.win, all_).run()
            if info is None:
                return
            su.conf_set("music_app", info.get_id())
        if info is not None and al.is_fooyin(info) and not su.conf_get("fooyin_told", False):
            if not ui.confirm(self.app.win, "One thing about Fooyin", "It puts what you click here in its playlist called “Default”, and that "
                              "replaces what was in it. Your other playlists stay as they are. If you keep songs in “Default”, give it "
                              "another name first.\n\nI'll only say this once.", "Play it"):
                return
            su.conf_set("fooyin_told", True)
        display = Gdk.Display.get_default()
        context = display.get_app_launch_context() if display else None
        self.app.say(f"Putting on {name}…")

        def done(files):
            if isinstance(files, Exception) or not files:
                if isinstance(files, Exception):
                    print("music:", files)
                self.app.say(none)
                return self.look(True)
            why = al.play(info, files, context)
            if why:
                return self.app.say(why)
            self.played()
            then(app)
        app = info.get_id() if info else ""
        su.background(lambda: find(app), done)

    def shuffle_options(self):
        if ShuffleOptions(self.app.win).run():
            self.shuffle()

    def played(self):
        """Home turns the card back over."""

    def _album_menu(self, a, ev):
        m = Gtk.Menu()
        for text, fn in (("Play it", lambda: self.play(a)), ("Play it in another player…", lambda: self.play(a, ask=True)),
                         ("Open its folder", lambda: self._open(a["path"]))):
            it = Gtk.MenuItem(label=text)
            it.connect("activate", lambda *_a, fn=fn: fn())
            m.append(it)
        m.show_all()
        m.attach_to_widget(self.row)
        m.connect("selection-done", lambda m: GLib.idle_add(lambda: (m.destroy(), False)[1]))
        if ev is not None:
            m.popup_at_pointer(ev)
        else:
            m.popup_at_widget(self.app.win.get_focus() or self.row, Gdk.Gravity.SOUTH_WEST, Gdk.Gravity.NORTH_WEST, None)
            m.select_first(False)
        return True

    def _open(self, path):
        su.background(lambda: shelf.open_folder(path), lambda r: r and self.app.say(str(r)))

    # ------------------------------------------------------------ choosing
    def _fill_menu(self):
        for c in self.menu.get_children():
            c.destroy()
        for text, fn in ((f"Music folder: {shelf.folder_name(al.folder())}…", self.pick_folder), ("Which player…", self.pick_app),
                         ("Look for new albums", lambda: self.look(True)), *[("Hide the shelf", self._hide)] * (not self.roomy)):
            it = Gtk.MenuItem(label=text)
            it.connect("activate", lambda *_a, fn=fn: fn())
            self.menu.append(it)
        self.menu.show_all()

    def pick_folder(self):
        d = Gtk.FileChooserDialog(title="Where's your music?", transient_for=self.app.win, modal=True, action=Gtk.FileChooserAction.SELECT_FOLDER)
        d.add_button("Cancel", Gtk.ResponseType.CANCEL)
        ui.cls(d.add_button("Use this one", Gtk.ResponseType.OK), "go")
        d.set_default_response(Gtk.ResponseType.OK)
        d.set_current_folder(al.folder())
        r, path = d.run(), d.get_filename()
        d.destroy()
        if r == Gtk.ResponseType.OK and path:
            su.conf_set("music_dir", path)
            self.seen = []
            self.app.say(f"Looking for albums in {shelf.folder_name(path)}…")
            self.look(True)

    def pick_app(self):
        all_ = al.apps()
        info = PlayerPicker(self.app.win, all_).run() if all_ else None
        if info is not None:
            su.conf_set("music_app", info.get_id())
            self.app.say(f"Albums open in {info.get_display_name()} now.")

    def _hide(self):
        su.conf_set("home_albums", False)
        self.app.page("home").fill()
        self.app.say("Hidden. To get it back: Settings → Home → “Albums when it's quiet”.")


class PlayerPicker:
    """Which player? Asked once."""

    def __init__(self, parent, all_):
        from pages.shelfbox import picture as app_icon
        d = self.d = Gtk.Dialog(title="Play albums in…", transient_for=parent, modal=True)
        d.add_button("Cancel", Gtk.ResponseType.CANCEL)
        area = d.get_content_area()
        area.set_border_width(14)
        area.set_spacing(8)
        area.add(ui.label("Which player do you like for music?", "h"))
        area.add(ui.label("I'll remember it. The ⋮ on the shelf changes it.", "dim", "small"))
        self.picked = None
        for a in all_[:8]:
            b = Gtk.Button()
            b.add(ui.hbox(app_icon(a, 24), ui.label(a.get_display_name()), gap=12))
            b.connect("clicked", lambda _b, a=a: self._pick(a))
            area.add(ui.describe(b, a.get_display_name()))

    def _pick(self, a):
        self.picked = a
        self.d.response(Gtk.ResponseType.OK)

    def run(self):
        self.d.show_all()
        r = self.d.run()
        self.d.destroy()
        return self.picked if r == Gtk.ResponseType.OK else None
