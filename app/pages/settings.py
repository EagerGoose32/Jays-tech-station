"""Settings: one section at a time, with a list of them where the page list is on other pages. A new setting is a line in the _make_… of its section.
The Tools page is one of the sections too."""
import datetime as dt
import json
import os
import platform
import shlex
import shutil
import sys

from gi.repository import GLib, Gtk, Pango

import claudecode
import daily
import layout
import longterm
import places
import sysutil as su
import tv
import ui
import updates
from pages.tabbed import Tabs
from pages.tvsetup import TvSetup

APP_DIR = os.path.join(su.HOME, ".local", "share", "jays-tech-station", "app")
AUTOSTART = os.path.join(su.HOME, ".config", "autostart", "jays-tech-station.desktop")
SECRETS = {"wigle": "WiGLE API token", "watch_last": "Watch pairing address", "safety_gw": "Router fingerprint "
           "(Network safety)", "wd_home": "Saved 'I'm here' spot (wardriving)"}
NOTIFY_KINDS = [("backup", "Backups started / finished"), ("hotspot", "Hotspot on / off / problems"),
                ("scanlab", "Scan Lab: something spotted nearby"), ("memory", "Memory is almost full"),
                ("space", "Drive is getting full, and what's filling it"),
                ("tv", "Something starts on the TV that you wanted a reminder of"), ("update", "New version of Tech Station"),
                ("tray", "What came of something you clicked in the tray menu")]


def data_places():
    return [("Settings", su.CONF_PATH), ("Wardriving database", os.path.join(su.HOME, ".local", "share", "jays-tech-station",
                                                                            "wardrive.db")),
            ("Places this PC knows", places.PATH), ("Health history", longterm.FILE), ("Job reports", su.repair_dir("Reports")), ("Drive rescues", su.repair_dir("Rescues")),
            ("Wipe certificates", su.repair_dir("Wipes")), ("Client diagnostics", su.repair_dir("Diagnostics")),
            ("Wardriving exports", os.path.join(su.HOME, "Documents", "Wardriving")),
            ("Captures", os.path.join(su.HOME, "Videos", "Capture")),
            ("Watch pictures", os.path.join(su.HOME, "Pictures", "Watch")),
            ("Logs", os.path.join(su.HOME, "Documents", "Logs"))]


def du(path):
    """Space actually used on disk (a half-finished rescue image is mostly holes)."""
    def used(p):
        try:
            return os.stat(p).st_blocks * 512
        except OSError:
            return 0
    if os.path.isfile(path):
        return used(path)
    return sum(used(os.path.join(root, f)) for root, _d, files in os.walk(path) for f in files)


def autostart_on():
    try:
        with open(AUTOSTART) as f:
            txt = f.read()
        return "X-GNOME-Autostart-enabled=false" not in txt and "Hidden=true" not in txt
    except OSError:
        return False


def set_autostart(on):
    os.makedirs(os.path.dirname(AUTOSTART), exist_ok=True)
    with open(AUTOSTART, "w") as f:
        f.write("[Desktop Entry]\nType=Application\nName=Tech Station (tray)\n"
                f"Exec={os.path.join(APP_DIR, 'techstation.py')} --tray\nIcon=applications-system\n"
                f"X-GNOME-Autostart-enabled={'true' if on else 'false'}\n")


# The sections: (name, icon, what the list calls it, one line at the top). "toolbox" is the Tools page, which moves in later
SECTIONS = [("look", "palette", "Look", "Colors, letters and the full screen."),
            ("home", "house", "Home", "What's on the Home page."),
            ("list", "list", "Tabs & page list", "What's at the top of the window, and the pages beside it."),
            ("media", "tv", "Media & TV", "The TV, its channels, and how your movies and shows play."),
            ("start", "power", "Startup & passwords", "What happens when you log in, and when it asks for your password."),
            ("notify", "bell", "Notifications", "Desktop pop-ups for things that happen while the window is closed."),
            ("pad", "gamepad-2", "Controller", "Plug one in or connect it over Bluetooth, then press any button while Tech Station is in front. "
                                               "The bar at the bottom shows what the buttons do."),
            ("data", "database", "Your data", "Where Tech Station keeps things. Nothing here is uploaded anywhere."),
            ("toolbox", "toolbox", "Tools & add-ons", ""),
            ("about", "refresh-cw", "Updates & about", "Which version you have, and what's new in it.")]


class SectionList(Gtk.Box):
    """The list beside Settings, in the place of the page list: its sections, with the way back on top."""

    def __init__(self, stack, back):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        ui.cls(self, "th-side")
        self.stack, self.rows, self.badge = stack, {}, ui.hideable(ui.label("New", "badge"))
        self.back_l = ui.label("")
        self.back_l.set_ellipsize(Pango.EllipsizeMode.END)
        self.back = ui.cls(Gtk.Button(), "side-set", "side-back")
        self.back.add(ui.hbox(ui.Icon("arrow-left", 17), self.back_l, gap=11))
        self.back.connect("clicked", lambda *_: back())
        self.list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
        for key, icon, name, _about in SECTIONS:
            row = Gtk.ListBoxRow()
            line = ui.hbox(ui.Icon(icon, 17), ui.label(name), gap=11)
            if key == "about":
                line.pack_end(self.badge, False, False, 0)
            row.add(line)
            row.key = key
            self.rows[key] = row
            self.list.add(row)
        self.list.connect("row-activated", lambda _l, row: stack.set_visible_child_name(row.key))
        stack.connect("notify::visible-child-name", lambda *_: self.follow())
        self.pack_start(self.back, False, False, 0)
        self.pack_start(ui.scrolled(self.list), True, True, 0)
        self.came_from("Home")
        self.show_all()

    def follow(self):
        row = self.rows.get(self.stack.get_visible_child_name())
        if row is not None and self.list.get_selected_row() is not row:
            self.list.select_row(row)

    def came_from(self, title):
        self.back_l.set_text(f"Back to {title}")
        ui.describe(self.back, f"Back to {title}")


class SettingsPage(Tabs, ui.Page):
    id = "settings"
    title = "Settings"
    icon = "emblem-system"

    def __init__(self, app):
        super().__init__(app)
        self._loading, self._data = False, None
        self.widget = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, transition_duration=90)
        self.use_tabs(self.widget)
        for key, _icon, name, about in SECTIONS:
            if key != "toolbox":
                col = ui.Column(ui.vbox(ui.label(name, "h1"), ui.label(about, "dim", wrap=True), gap=4))
                getattr(self, "_make_" + key)(lambda w, col=col: col.pack_start(w, False, False, 0))
                body = ui.page_box()
                body.pack_start(col, False, False, 0)
                sc = ui.scrolled(body)
                sc.show_all()
                self.tabs.add_titled(sc, key, name)
        self.own_list = SectionList(self.tabs, lambda: self.app.win.toggle_settings())  # the window puts it where the page list is
        self.own_list.follow()

    def take_tools(self, page):
        """The Tools page is one of the sections, with the add-ons in it."""
        at = [k for k, *_ in SECTIONS].index("toolbox")
        name, body = SECTIONS[at][2], getattr(page, "body", None)
        self.add_part(page, name)
        self.tabs.child_set_property(page.widget, "position", at)
        if body is None:  # that page crashed, and is a plain message now
            return
        self.addon_box = ui.cls(Gtk.Box(orientation=Gtk.Orientation.VERTICAL), "card", "rows")
        col = ui.Column(gap=14)
        for w in body.get_children():
            body.remove(w)
            col.pack_start(w, False, False, 0)
        col.pack_start(ui.vbox(ui.label("Add-ons", "h"), ui.label("Extra apps that come with Tech Station.", "dim", "small"), self.addon_box, gap=5), False, False, 0)
        kids = col.get_children()
        kids[0].set_text(name)  # there are no tabs that say so
        kids[0].set_no_show_all(False)
        col.reorder_child(kids[-1], 3)  # under what's missing, not at the end of a long page
        col.show_all()
        body.pack_start(col, False, False, 0)

    def open_section(self, key):
        """Go to one section: from a link that means something in there."""
        if self.tabs.get_child_by_name(key) is not None:
            self.tabs.set_visible_child_name(key)

    def _follow(self):
        super()._follow()
        if self._on:
            self.refresh()

    # ------------------------------------------------------------ what's in the sections
    def _keep(self, key, default=True, after=None):
        """A switch for one of your settings."""
        def flip(on):
            if not self._loading:
                su.conf_set(key, on)
                if after:
                    after()
        return ui.switch(su.conf_get(key, default), flip)

    def _make_look(self, add):
        sw = Gtk.Box(spacing=8)
        cur = su.conf_get("accent", "red")
        first = None
        self.swatches = {}
        for key, (name, _main, bright, *_r) in ui.ACCENTS.items():
            rb = Gtk.RadioButton.new_from_widget(first)
            rb.set_mode(False)
            rb.set_tooltip_text(name)
            ui.cls(rb, "swatch")
            prov = Gtk.CssProvider()
            prov.load_from_data(f".swatch {{ background: {bright}; }}".encode())
            rb.get_style_context().add_provider(prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 5)
            rb.set_active(key == cur)
            rb.connect("toggled", lambda w, k=key: w.get_active() and self._accent(k))
            first = first or rb
            sw.pack_start(rb, False, False, 0)
            self.swatches[key] = rb
        self.accent_name = ui.label(ui.ACCENTS.get(cur, ui.ACCENTS["red"])[0], "dim", "small")
        sw.pack_end(self.accent_name, False, False, 4)
        add(ui.group("Color", ui.setting_row("Accent color", sw, "Buttons, switches, the page you're on.")))

        self.size = ui.combo([(k, v[0]) for k, v in ui.SIZES.items()], su.conf_get("text_size", "normal"),
                             lambda v: (su.conf_set("text_size", v), ui.install_css(1)))
        self.sw_contrast = self._keep("contrast", False, lambda: (ui.install_css(1), self.app.win and self.app.win.queue_draw()))
        self.sw_calm = self._keep("calm", False, ui.keep_still)
        add(ui.group("Easier to see",
                     ui.setting_row("Text size", self.size, "Everywhere in Tech Station. On a full screen everything grows along."),
                     ui.setting_row("Strong contrast", self.sw_contrast, "White on black, with an edge around everything you can press. No lamps in the background."),
                     ui.setting_row("Less movement and flicker", self.sw_calm, "Nothing glides or fades, and the TV shows a still screen instead of static. Goes by "
                                    "itself if your desktop has animations off.")))

        self.sw_start_full = self._keep("start_full", False)
        self.sw_full_big = self._keep("full_big", True, lambda: self.app.win and self.app.win.fit_screen())
        add(ui.group("Full screen",
                     ui.setting_row("Open full screen", self.sw_start_full, "F11 or the button in the title bar switches any time, and so does OPTIONS on a controller."),
                     ui.setting_row("Bigger on a full screen", self.sw_full_big, "Text, buttons and covers grow with the screen. Off: the same size as in a window, "
                                    "so more fits.")))

    def _make_home(self, add):
        self.name = Gtk.Entry(width_chars=16, max_length=30)
        name = su.conf_get("home_name")
        self.name.set_text(daily.account_name() if name is None else name)
        self.name.connect("changed", lambda e: su.conf_set("home_name", " ".join(e.get_text().split())))
        self.sw_hellos, self.sw_say = self._keep("home_hellos"), self._keep("home_say")
        self.sw_sharp = self._keep("home_sharp", False)
        add(ui.group("Greeting",
                     ui.setting_row("Your name", self.name, "For the hello at the top. Empty is fine too. It stays on this PC."),
                     ui.setting_row("Different hellos", self.sw_hellos, "A new one when you open Tech Station or come back to Home after a while. Off: just the time "
                                    "of day."),
                     ui.setting_row("A line a day", self.sw_say, "A new one each day. They come with the app, so nothing goes online."),
                     ui.setting_row("Sharp instead of kind", self.sw_sharp, "Sun Tzu, Machiavelli, Gracián and La Rochefoucauld on standing your ground and seeing "
                                    "through people. The small button next to the line on Home swaps them too."),
                     ui.setting_row("Weather", ui.button("Set up…", lambda: self.app.page("home").weather.ask()), "Off until you turn it on, because it has to go online.")))

        again = lambda: self.app.win.pages["home"].fill()  # noqa: E731
        self.sw_music, self.sw_volume, self.sw_glow = self._keep("home_music"), self._keep("home_volume", after=again), self._keep("home_glow", after=again)
        self.sw_albums = self._keep("home_albums", after=again)
        add(ui.group("Music",
                     ui.setting_row("Now playing", self.sw_music, "The song, its cover and pause / next, from Spotify, your browser or any other player."),
                     ui.setting_row("Volume with the music", self.sw_volume, "A slider and where the sound goes, on the Now playing card."),
                     ui.setting_row("The cover lights the room", self.sw_glow, "While music plays, Home glows in the colors of the album cover."),
                     ui.setting_row("Albums when it's quiet", self.sw_albums, "A few from your music folder when nothing plays. Click one to put it on. The ⋮ next to "
                                    "them picks the folder and the player.")))

        self.sw_strip, self.sw_moods, self.sw_near = (self._keep(k, after=again) for k in ("home_strip", "home_moods", "home_devices"))
        self.sw_usb, self.sw_keys = (self._keep(k, after=again) for k in ("home_usb", "home_keys"))
        add(ui.group("Quick controls",
                     ui.setting_row("Volume and brightness", self.sw_strip, "One slim card with both sliders and night light. It only shows what this PC has."),
                     ui.setting_row("Screen moods", self.sw_moods, "Movie, Night, Gaming and Quiet, and your own presets from the Display page. Press one again and "
                                    "everything goes back to how it was."),
                     ui.setting_row("Connected devices", self.sw_near, "Your Bluetooth things, with noise control for headphones that have a driver."),
                     ui.setting_row("Plugged-in drives", self.sw_usb, "USB drives and sticks, with the space that's left and an Eject button. Gone again when you "
                                    "unplug them."),
                     ui.setting_row("Phone Keys reminder", self.sw_keys, "Your phone can be this PC's keyboard and touchpad. Says if it's connected. Only if you have "
                                    "the add-on.")))

        self.sw_ask, self.sw_watch = self._keep("home_ask", after=again), self._keep("home_watch", after=again)
        add(ui.group("Further down",
                     ui.setting_row("“What do you need?”", self.sw_ask, "Common problems, in plain words. One line once you have pinned something yourself."),
                     ui.setting_row("Movies and shows", self.sw_watch, "Posters and TV channels from your Kodi library, on Home and on the Media tab. Only there if you "
                                    "have one. They're already on this PC, so nothing goes online.")))

    def _make_list(self, add):
        rooms = lambda: self.app.win.show_rooms()  # noqa: E731
        self.sw_media, self.sw_lab = self._keep("tab_media", after=rooms), self._keep("tab_lab", after=rooms)
        self.sw_tv = ui.switch(tv.tab_on(), lambda v: self._tab("tab_tv", v))
        self.sw_asktab = ui.switch(claudecode.tab_on(), lambda v: self._tab("tab_ask", v))
        add(ui.group("Tabs next to Home",
                     ui.setting_row("Media tab", self.sw_media, "What's playing, big, with your albums, your movies and shows, and what you have to watch with."),
                     ui.setting_row("TV tab", self.sw_tv, "An old TV with channels made of your own shows and movies. Shows up by itself if you have a Kodi library."),
                     ui.setting_row("Lab tab", self.sw_lab, "The gear you plug in, the nerdier pages, and what this PC is made of."),
                     ui.setting_row("Ask tab", self.sw_asktab, "Ask Claude about your PC. It runs Claude Code, Anthropic's program, which you install and sign in to "
                                    "yourself. Shows up by itself if you have it.")))

        edit = ui.setting_row("Your own order", ui.hbox(ui.button("Reset…", self.reset_side), ui.button("Edit home…", lambda: self.app.win.set_editing(True), "go")),
                              "Drag pages and categories around, rename them, make new ones, pin the pages you use most and hide the ones you never do.")
        self.side_info = ui.label("", "dim", "small", wrap=True)
        edit.get_children()[0].pack_start(self.side_info, False, False, 3)
        self.sw_list = ui.switch(su.conf_get("side_shown", True), lambda v: self._loading or self.app.win.show_list(v))
        self.sw_compact = self._keep("side_compact", False, lambda: ui.install_css(1))
        add(ui.group("Pages", edit,
                     ui.setting_row("Page list beside pages", self.sw_list, "The rest of the category you're in, one click away. The list button in the title bar "
                                    "does the same."),
                     ui.setting_row("Compact page list", self.sw_compact, "Tighter rows.")))

        self.start_page = ui.combo([("home", "Home")], su.conf_get("start_page", "home"), lambda v: self._loading or su.conf_set("start_page", v))
        add(ui.group("When you open Tech Station", ui.setting_row("Open on", self.start_page, "The first page you see.")))

    def _make_media(self, add):
        setup = lambda *a, **k: TvSetup(self.app.win, self.app.page("tv"), *a, **k).run()  # noqa: E731
        add(ui.group("The TV",
                     ui.setting_row("TV setup", ui.button("Set up…", setup), "Which channels there are, also by network or for one show, and which language it speaks. Also in "
                                    "the TV's own menu."),
                     ui.setting_row("TV channels of your own", ui.button("Make one…", lambda: setup(make=True)), "Old horror, short cartoons, whatever you like: by genre, year, "
                                    "length and more, and by variables you make up yourself, like a mood."),
                     ui.setting_row("Play this when…", ui.button("Choose…", lambda: setup(when=True)), "An episode or movie of yours gets on the TV when something is in the "
                                    "news, or on a holiday."),
                     ui.setting_row("Subtitles on the TV", ui.button("Set up…", lambda: setup("subtitles")), "On or off, your own subtitle files, the language, how big, and "
                                    "which color.")))

        self.watch_on = ui.combo([("tv", "The TV"), ("kodi", "Kodi")], su.conf_get("watch_on", "tv"), lambda v: su.conf_set("watch_on", v))
        self.sw_full, self.sw_back = self._keep("watch_full"), self._keep("watch_back")
        add(ui.group("Movies and shows",
                     ui.setting_row("Posters play on", self.watch_on, "The TV has its guide and channels a press away. Kodi is sharper on a big screen, and has surround "
                                    "sound. Click right on a poster for the other one, just that time. Your place goes along."),
                     ui.setting_row("Movies fill the screen", self.sw_full, "When you start something from its poster. F11 (OPTIONS on a controller) switches the TV "
                                    "between the two, and the \\ key does it in Kodi."),
                     ui.setting_row("Come back after a movie", self.sw_back, "When it's over, or you stop it, you're back at its poster. Kodi closes, if Tech Station "
                                    "opened it.")))

        self.sw_fresh = ui.switch(su.conf_get("lib_fresh", True), self._fresh)
        self.fresh, self._asks_fresh = ui.label("", "dim", "small", wrap=True), 0
        add(ui.group("Your library",
                     ui.setting_row("Keep Kodi up to date", self.sw_fresh, "What's new, renamed or deleted on your drive, and descriptions you changed (.nfo), get into "
                                    "Kodi, the posters and the TV guide. A Kodi you don't see does it, and looks up new titles online the way you set it up there."),
                     ui.hbox(self.fresh, ui.button("Look now", self._fresh_now), expand_first=True)))

    def _make_start(self, add):
        self.sw_login = ui.switch(autostart_on(), lambda v: self._loading or self._set_login(v))
        self.sw_tray = ui.switch(su.conf_get("tray", True), lambda v: self.app.set_tray(v))
        add(ui.group("Startup",
                     ui.setting_row("Start at login", self.sw_login, "Sits in the tray, ready; the window doesn't pop up."),
                     ui.setting_row("Keep running in the tray", self.sw_tray, "Closing the window hides it instead of quitting, so hotspot, backups and wardriving keep "
                                    "going.")))
        self.sw_every = ui.switch(su.everyday_on(), self._set_everyday)
        add(ui.group("Password prompts",
                     ui.setting_row("Don't ask for everyday settings", self.sw_every,
                                    "Power, graphics mode, memory helpers, drive health, Wi-Fi scans, firewall on and the like just "
                                    "happen. Any program you run could change those too without asking. It still asks before "
                                    "erasing drives, reading network traffic or keys, installing things, starting Windows, or "
                                    "turning protection off."),
                     about="Tech Station itself never runs as administrator. Only the one change you ask for does."))

    def _make_notify(self, add):
        n = su.conf_get("notify", {}) or {}
        self.sw_nall = ui.switch(n.get("all", True), lambda v: self._notify("all", v))
        test = ui.button("Send a test", lambda: self.app.notify("jays-tech-station-test", "Tech Station", "Notifications work."))
        add(ui.group(None, ui.setting_row("Show notifications", self.sw_nall), ui.setting_row("See if they work", test)))
        self.n_sw = {k: ui.switch(n.get(k, True), lambda v, k=k: self._notify(k, v)) for k, _label in NOTIFY_KINDS}
        for s in self.n_sw.values():
            s.set_sensitive(n.get("all", True))
        add(ui.group("Tell me about", *(ui.setting_row(label, self.n_sw[k]) for k, label in NOTIFY_KINDS)))

    def _make_pad(self, add):
        self.sw_pad = ui.switch(su.conf_get("pad_nav", True), self._pad_nav)
        self.sw_glide = self._keep("pad_glide")
        self.sw_pad_rooms = self._keep("pad_rooms")
        add(ui.group(None,
                     ui.setting_row("Control Tech Station with it", self.sw_pad, "It only listens while Tech Station is in front, so it never clicks anything while you "
                                    "play. DS4 Hub's mouse mode waits until you leave."),
                     ui.setting_row("L2 and R2 switch tabs", self.sw_pad_rooms, "Home, Media and Lab. Switch it off if your controller changes the page by itself. "
                                    "One that twitches is ignored anyway."),
                     ui.setting_row("The ring glides", self.sw_glide, "From button to button, and the page scrolls along. Off: it jumps. Try that if it leaves smudges "
                                    "behind on an NVIDIA card.")))

    def _make_data(self, add):
        self.with_secrets = Gtk.CheckButton(label="Include saved tokens (WiGLE etc.) in the copy")
        self.with_secrets.set_margin_top(4)
        copy = ui.setting_row("Take your settings along", ui.hbox(ui.button("Load a copy…", self.import_), ui.button("Save a copy…", self.export, "go")),
                              "Everything you set in Tech Station is one file. Save a copy before a reinstall, or move it to another PC.")
        copy.get_children()[0].pack_start(self.with_secrets, False, False, 0)
        add(ui.group("Back up & restore settings", copy,
                     ui.setting_row("Start over", ui.button("Reset all settings…", self.reset_all, "danger"),
                                    "Your files (reports, captures, the wardriving database) are kept.")))
        rk = Gtk.FileChooserButton(title="Repair kit folder", action=Gtk.FileChooserAction.SELECT_FOLDER)
        os.makedirs(su.repair_dir(), exist_ok=True)
        rk.set_filename(su.repair_dir())
        rk.connect("file-set", lambda w: (su.conf_set("repair_docs", w.get_filename()), self.refresh()))
        add(ui.group("Repair kit", ui.setting_row("Repair kit folder", rk, "Where job reports, rescues, wipe certificates and client diagnostics go.")))
        self.secret_box = ui.cls(Gtk.Box(orientation=Gtk.Orientation.VERTICAL), "card", "rows")
        add(ui.vbox(ui.label("Saved logins and tokens", "h"), self.secret_box))
        self.data_box = ui.cls(Gtk.Box(orientation=Gtk.Orientation.VERTICAL), "card", "rows")
        add(ui.vbox(ui.label("Where it all is", "h"), self.data_box))

    def _make_about(self, add):
        self.upd_l = ui.label("", "b", wrap=True)
        self.upd_notes = ui.hideable(ui.label("", "small", wrap=True, sel=True))
        self.upd_go = ui.hideable(ui.button("Update now", self.update_now, "go", tip="Opens a terminal: downloads the new "
                                                                                     "version and runs its installer"))
        self.upd_chk = ui.button("Check now", self.check_now)
        for b in (self.upd_go, self.upd_chk):
            b.set_valign(Gtk.Align.CENTER)
        self.sw_upd = ui.switch(updates.auto(), self._set_auto_update)
        add(ui.group("Updates",
                     ui.hbox(ui.vbox(self.upd_l, self.upd_notes, gap=4), self.upd_go, self.upd_chk, expand_first=True),
                     ui.setting_row("Check GitHub automatically", self.sw_upd,
                                    "Once a day, while Tech Station is running. It tells you, and never installs anything by "
                                    "itself. GitHub sees your IP address, like any website you open; nothing about you or this "
                                    "PC is sent.")))
        self._past_updates(add)
        self.about = ui.label("", "dim", wrap=True, sel=True)
        add(ui.group("About", self.about,
                     ui.hbox(ui.button("Read the README", self.readme), ui.button("Open settings folder", lambda: su.run(["xdg-open", su.CONF_DIR], timeout=3)))))
        add(ui.group("If something's off",
                     ui.setting_row("Run the installer", ui.button("Run it…", self.run_installer),
                                    "Puts Tech Station and everything it needs in place again. It opens in a terminal, and your settings are kept."),
                     ui.setting_row("Restart Tech Station", ui.button("Restart", self.app.restart))))

    def _pad_nav(self, on):
        su.conf_set("pad_nav", on)
        self.app.nav.changed()

    def _tab(self, key, on):
        if not self._loading:
            su.conf_set(key, on)
            self.app.win.show_rooms()

    # ------------------------------------------------------------ refresh
    def refresh(self):
        """Only the section you're looking at."""
        look = getattr(self, "_look_at_" + self.tabs.get_visible_child_name(), None)
        if look and self.app.win is not None and hasattr(self.app.win, "pages"):
            self._loading = True
            try:
                look()
            finally:
                self._loading = False

    def _look_at_home(self):
        self.sw_sharp.set_active(su.conf_get("home_sharp", False))  # Home has a button of its own for these two
        self.sw_ask.set_active(su.conf_get("home_ask", True))

    def _look_at_list(self):
        win = self.app.win
        cur = su.conf_get("start_page", "home")
        self.sw_list.set_active(su.conf_get("side_shown", True))
        self.start_page.remove_all()
        for pid, name in (("home", "Home"), ("media", "Media"), ("tv", "TV"), ("lab", "Lab"), ("ask", "Ask"), ("last", "The page you were on last")):
            self.start_page.append(pid, name)
        groups = layout.load(list(win.pages))
        for g in groups:
            for pid in g["pages"]:
                p = win.pages[pid]
                parts = getattr(p, "parts", {})
                for x in [pid] + [x for x in parts if x != pid]:  # pages with tabs: any tab can be the first thing
                    self.start_page.append(x, f"{g['name']} › {p.title}" +
                                           (f" › {p.tabs.child_get_property(parts[x].widget, 'title')}"
                                            if x in parts else ""))
        self.start_page.append("settings", "Settings")
        self.start_page.append("toolbox", "Settings › Tools")
        self.start_page.set_active_id(cur if cur else "home") or self.start_page.set_active_id("home")
        hid = layout.hidden()
        self.side_info.set_text(f"{len(groups)} categories · {sum(len(g['pages']) for g in groups)} pages"
                                + (f" · hidden: {', '.join(win.pages[p].title for p in hid if p in win.pages)}"
                                   if hid else "") + (" · customized" if layout.is_custom() else " · original"))

    def _look_at_media(self):
        self.fill_fresh()

    def _look_at_start(self):
        self.sw_login.set_active(autostart_on())
        self.sw_every.set_active(su.everyday_on())

    def _look_at_data(self):
        self._fill_secrets()
        su.background(lambda: [(n, p, os.path.exists(p), du(p) if os.path.exists(p) else 0)
                               for n, p in data_places()], self._fill_data)

    def _look_at_toolbox(self):
        if hasattr(self, "addon_box"):
            self._fill_addons()

    def _look_at_about(self):
        self._about()
        self.fill_updates()

    def _show_everyday(self):
        self._loading = True
        self.sw_every.set_active(su.everyday_on())
        self._loading = False

    def _set_everyday(self, on):
        if self._loading:
            return
        self.sw_every.set_sensitive(False)
        su.background(lambda: su.helper("everyday", "on" if on else "off"), self._did_everyday)

    def _did_everyday(self, r):
        self.sw_every.set_sensitive(True)
        self._show_everyday()
        self.status(r[1] if isinstance(r, tuple) else str(r))

    def _fill_data(self, rows):
        if isinstance(rows, Exception) or rows == self._data:
            return
        self._data = rows
        for ch in self.data_box.get_children():
            ch.destroy()
        for name, path, ok, size in rows:
            target = path if os.path.isdir(path) else os.path.dirname(path)
            btn = ui.button("Open", lambda t=target: su.run(["xdg-open", t], timeout=3))
            btn.set_sensitive(ok)
            much = ui.label(su.human(size) if ok else "Nothing yet", "dim", "small")
            row = ui.setting_row(name, ui.hbox(much, btn, gap=12), path.replace(su.HOME, "~"))
            self.data_box.pack_start(ui.cls(row, "srow"), False, False, 0)
        self.data_box.show_all()

    def _fill_secrets(self):
        for ch in self.secret_box.get_children():
            self.secret_box.remove(ch)
        any_ = False
        for key, label in SECRETS.items():
            v = su.conf_get(key)
            if key == "wigle":
                v = (v or {}).get("token")
            if not v:
                continue
            any_ = True
            self.secret_box.pack_start(ui.cls(ui.setting_row(label, ui.button("Forget", lambda k=key: self.forget(k))), "srow"), False, False, 0)
        if not any_:
            self.secret_box.pack_start(ui.label("Nothing saved.", "dim", "small", "srow"), False, False, 0)
        self.secret_box.show_all()

    def _fill_addons(self):
        import embed
        from pages.keys import installed as keys_installed
        for ch in self.addon_box.get_children():
            self.addon_box.remove(ch)
        for key, name, what, ok in (
                ("wifi-hub", "Wi-Fi Hub", "Swap between built-in Wi-Fi and a USB adapter; signal meters; Bluetooth "
                                          "radio switch", embed.wifi_installed()),
                ("ds4-hub", "DS4 Hub", "PlayStation 4 controller: sounds, lights, keybinds, desktop mouse mode",
                 embed.ds4_installed()),
                ("phone-keys", "Phone Keys", "Use your Android phone as a keyboard, touchpad and remote",
                 keys_installed()),
                ("scan-lab", "Scan Lab", "Flags police, surveillance, drone and tracker signals nearby, and shows the "
                                         "planes overhead", embed.scanlab_installed())):
            row = ui.hbox(ui.label("✔" if ok else "○", "ok" if ok else "dim"), gap=12)
            row.pack_start(ui.vbox(ui.label(name, "b"), ui.label(what, "dim", "small", wrap=True), gap=0), True, True, 0)
            row.pack_end(ui.button("Reinstall…" if ok else "Install…", lambda k=key: self.run_installer(f"--with {k}")), False, False, 0)
            self.addon_box.pack_start(ui.cls(row, "srow"), False, False, 0)
        self.addon_box.show_all()

    def _fresh(self, on):
        if self._loading:
            return
        su.conf_set("lib_fresh", on)
        if self.app.keeper:
            if on:
                self.app.keeper.look()
            self.fill_fresh()

    def _fresh_now(self):
        if self.app.keeper:
            self.app.keeper.look()
            self.fresh.set_text("Looking at your drive…")
            self.fill_fresh(True)

    def fill_fresh(self, asked=False):
        """How it's going. Again in a moment, as long as it's at it."""
        k = self.app.keeper
        if k is None:
            return self.fresh.set_text("Tech Station just started. Give it a few seconds.")
        if not asked:
            self.fresh.set_text(k.status())
        if (asked or k.doing or k.asked) and not self._asks_fresh:
            def again():
                self._asks_fresh = 0
                self.fill_fresh()
                return False
            self._asks_fresh = GLib.timeout_add_seconds(2, again)

    def _about(self):
        import techstation
        osr = {}
        for line in su.read("/etc/os-release").splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                osr[k] = v.strip('"')
        from gi.repository import Gtk as G
        self.about.set_text(f"Tech Station {techstation.VERSION} on {platform.node()}\n"
                            f"{osr.get('PRETTY_NAME', 'Linux')} · kernel {platform.release()}\n"
                            f"Python {sys.version.split()[0]} · GTK {G.get_major_version()}.{G.get_minor_version()}"
                            f".{G.get_micro_version()}\nApp files: {APP_DIR.replace(su.HOME, '~')}")

    # ------------------------------------------------------------ updates
    def fill_updates(self, problem=None):
        import techstation
        new, last = updates.waiting(techstation.VERSION), updates.state().get("last")
        if problem:
            text = problem
        elif new:
            text = f"Version {new[0][0]} is out. You have {techstation.VERSION}."
        elif last:
            text = f"No newer version found. You have {techstation.VERSION}. Checked " + \
                dt.datetime.fromtimestamp(last).strftime("%b %-d at %H:%M") + "."
        else:
            text = f"You have version {techstation.VERSION}. Not checked for a newer one yet."
        self.upd_l.set_text(text)
        notes = "\n".join(f"{v}\n{updates.markup(what)}" for v, what in new[:5])
        if not new and last and not problem:  # GitHub keeps handing out the old file for up to 5 minutes
            notes = "Just released something? GitHub can take about 5 minutes to show it, so check again in a bit."
        self.upd_notes.set_markup(notes)
        self.upd_notes.set_visible(bool(notes))
        self.upd_go.set_visible(bool(new))
        self.own_list.badge.set_visible(bool(new))

    def _past_updates(self, add):
        """What changed in the last 3 updates you got. The newest is open, the others fold out."""
        import techstation
        had, folds = updates.past(techstation.VERSION), []
        for n, (v, what) in enumerate(had):
            fold = Gtk.Expander(label=f"{v} (you have this one)" if v == techstation.VERSION else v, expanded=n == 0)
            notes = ui.label(updates.markup(what), "small", wrap=True, sel=True, markup=True)
            notes.set_margin_top(6)
            fold.add(notes)
            folds.append(fold)
        if folds:
            add(ui.group("Your last updates" if len(had) > 1 else "Your last update", *folds))

    def check_now(self):
        self.upd_chk.set_sensitive(False)
        self.upd_l.set_text("Asking GitHub…")

        def done(problem):
            self.upd_chk.set_sensitive(True)
            self.fill_updates(problem)
        self.app.check_updates(done)

    def _set_auto_update(self, on):
        su.conf_set("update_check", on)
        self.status("Tech Station looks for a new version once a day." if on else "No more automatic checks.")
        if on and updates.due():
            self.check_now()

    def update_now(self):
        if self.app.may_stop("Update now?", "Update anyway") and ui.confirm(self.app.win, "Update Tech Station?", "A terminal opens, downloads the new version from GitHub and runs "
                                                            "its installer, which asks for your password. Tech Station closes "
                                                            "and comes back by itself, so finish anything it's in the middle "
                                                            "of first. Your settings are kept.", ok="Update"):
            self.in_terminal(updates.command(), "Updating in a terminal.")

    # ------------------------------------------------------------ actions
    def _set_login(self, on):
        try:
            set_autostart(on)
            self.status("Tech Station starts at login." if on else "Tech Station won't start at login.")
        except OSError as e:
            self.status(f"Couldn't change that: {e}")

    def _accent(self, key):
        su.conf_set("accent", key)
        ui.install_css(1)
        self.accent_name.set_text(ui.ACCENTS[key][0])

    def _notify(self, k, v):
        n = su.conf_get("notify", {}) or {}
        n[k] = v
        su.conf_set("notify", n)
        for s in self.n_sw.values():
            s.set_sensitive(n.get("all", True))

    def forget(self, key):
        if key == "wigle":
            w = su.conf_get("wigle", {}) or {}
            w.pop("token", None)
            su.conf_set("wigle", w)
        else:
            su.conf_set(key, None)
        self.status(f"Forgot: {SECRETS[key]}.")
        self._fill_secrets()

    def reset_side(self):
        if ui.confirm(self.app.win, "Reset the categories?", "Every page goes back to its original category and "
                                                            "order, hidden pages come back. Your pins stay.", "Reset"):
            layout.reset()
            self.app.win.layout_changed()
            self.refresh()

    def export(self):
        fc = Gtk.FileChooserDialog(title="Save a copy of your Tech Station settings", transient_for=self.app.win,
                                   action=Gtk.FileChooserAction.SAVE)
        fc.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Save", Gtk.ResponseType.OK)
        fc.set_do_overwrite_confirmation(True)
        docs = os.path.join(su.HOME, "Documents")
        if os.path.isdir(docs):
            fc.set_current_folder(docs)
        fc.set_current_name(f"jays-tech-station-settings-{dt.date.today().isoformat()}.json")
        r = fc.run()
        path = fc.get_filename()
        fc.destroy()
        if r != Gtk.ResponseType.OK or not path:
            return
        try:
            cfg = dict(su.conf_file())
        except (OSError, ValueError) as e:  # better no copy than an empty one
            return self.status(f"Couldn't read your settings: {e}")
        if not self.with_secrets.get_active():
            for k in SECRETS:
                if k == "wigle" and isinstance(cfg.get("wigle"), dict):
                    cfg["wigle"] = {kk: vv for kk, vv in cfg["wigle"].items() if kk != "token"}
                else:
                    cfg.pop(k, None)
        cfg["_tech_hub_settings"] = 1
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w") as f:
                json.dump(cfg, f, indent=1, sort_keys=True)
        except OSError as e:
            return self.status(f"Couldn't save: {e}")
        self.status(f"Settings saved to {path.replace(su.HOME, '~')}.")

    def import_(self):
        fc = Gtk.FileChooserDialog(title="Load Tech Station settings", transient_for=self.app.win,
                                   action=Gtk.FileChooserAction.OPEN)
        fc.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Load", Gtk.ResponseType.OK)
        f = Gtk.FileFilter()
        f.set_name("Settings (.json)")
        f.add_pattern("*.json")
        fc.add_filter(f)
        r = fc.run()
        path = fc.get_filename()
        fc.destroy()
        if r != Gtk.ResponseType.OK or not path:
            return
        try:
            with open(path) as fh:
                cfg = json.load(fh)
            if not isinstance(cfg, dict) or not (cfg.get("_tech_hub_settings") or "last_page" in cfg):
                raise ValueError("that isn't a Tech Station settings file")
        except (OSError, ValueError) as e:
            return self.status(f"Couldn't load it: {e}")
        if not ui.confirm(self.app.win, "Replace your settings?", "Your current Tech Station settings are replaced by "
                                                                  "the ones in this file (saved tokens you have now "
                                                                  "are kept if the file has none). Tech Station "
                                                                  "restarts.", "Load and restart"):
            return
        if not self.app.may_stop("Restart Tech Station?", "Restart anyway"):
            return
        try:
            cur = su.conf_file()
        except OSError as e:
            return self.status(f"Couldn't read the settings you have now, so nothing changed: {e}")
        except ValueError:  # damaged. A copy is kept when it's replaced
            cur = su.load_conf()
        cfg.pop("_tech_hub_settings", None)
        for k in SECRETS:
            if k not in cfg and k in cur:
                cfg[k] = cur[k]
        if isinstance(cur.get("wigle"), dict) and cur["wigle"].get("token") and isinstance(cfg.get("wigle"), dict) \
                and not cfg["wigle"].get("token"):
            cfg["wigle"]["token"] = cur["wigle"]["token"]
        try:
            su.save_conf(cfg)
        except OSError as e:
            return self.status(f"Couldn't load it: {e}")
        self.app.restart()

    def reset_all(self):
        if not ui.confirm(self.app.win, "Reset every Tech Station setting?", "Sidebar, look, hotspot settings, presets, "
                                                                         "saved tokens… all back to how they were "
                                                                         "after install. A copy of the old settings "
                                                                         "is kept next to them. Tech Station restarts.",
                          "Reset and restart", danger=True) \
                or not self.app.may_stop("Restart Tech Station?", "Restart anyway"):
            return
        try:
            su.keep_conf("before-reset")  # each reset its own copy
            su.save_conf({})
        except OSError as e:
            return self.status(f"Couldn't reset: {e}")
        self.app.restart()

    def run_installer(self, extra=""):
        src = updates.source()
        if not src:
            return self.status("Couldn't find the Tech Station folder (where install.sh is). Download it again "
                               "from GitHub, or run install.sh from wherever you put it.")
        if not self.app.may_stop("Run the installer now?", "Run it anyway"):  # it restarts Tech Station
            return
        self.in_terminal(f"cd {shlex.quote(src)} && bash install.sh {extra}", "The installer is running in a terminal.")

    def in_terminal(self, cmd, said):
        by_hand, cmd = cmd, cmd + "; echo; read -p 'Press Enter to close…' _"
        for term in (["x-terminal-emulator", "-e", "bash", "-c", cmd], ["gnome-terminal", "--", "bash", "-c", cmd]):
            if shutil.which(term[0]):
                import subprocess
                subprocess.Popen(term, start_new_session=True)
                return self.status(said)
        self.status(f"No terminal app found. Run this in one: {by_hand}")

    def readme(self):
        su.run(["xdg-open", "https://github.com/EagerGoose32/Jays-tech-station#readme"], timeout=3)
