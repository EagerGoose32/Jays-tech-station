"""Settings: startup & tray, Home and the page list, look, notifications, your data, back up / restore settings,
the tools Tech Station relies on, and about."""
import datetime as dt
import json
import os
import platform
import shlex
import shutil
import sys

from gi.repository import GLib, Gtk

import claudecode
import daily
import layout
import longterm
import places
import sysutil as su
import tools
import tv
import ui
import updates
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


class SettingsPage(ui.Page):
    id = "settings"
    title = "Settings"
    icon = "emblem-system"

    def __init__(self, app):
        super().__init__(app)
        self.header("Settings", "How Tech Station itself behaves: startup, Home, the look, and your data.")
        self._loading = False
        b = self.body

        # ---- updates
        c, x = ui.card("Updates")
        self.upd_l = ui.label("", "b", wrap=True)
        x.pack_start(self.upd_l, False, False, 0)
        self.upd_notes = ui.hideable(ui.label("", "small", wrap=True, sel=True))
        x.pack_start(self.upd_notes, False, False, 0)
        self.upd_go = ui.hideable(ui.button("Update now", self.update_now, "go", tip="Opens a terminal: downloads the new "
                                                                                     "version and runs its installer"))
        self.upd_chk = ui.button("Check now", self.check_now)
        x.pack_start(ui.hbox(self.upd_go, self.upd_chk), False, False, 0)
        self.sw_upd = ui.switch(updates.auto(), self._set_auto_update)
        x.pack_start(ui.setting_row("Check GitHub automatically", self.sw_upd,
                                    "Once a day, while Tech Station is running. It tells you, and never installs anything by "
                                    "itself. GitHub sees your IP address, like any website you open; nothing about you or this "
                                    "PC is sent."), False, False, 0)
        self._past_updates(x)
        b.pack_start(c, False, False, 0)

        # ---- easier
        c, x = ui.card("Easier to see and use")
        self.size = ui.combo([(k, v[0]) for k, v in ui.SIZES.items()], su.conf_get("text_size", "normal"),
                             lambda v: (su.conf_set("text_size", v), ui.install_css(1)))
        x.pack_start(ui.setting_row("Text size", self.size, "Everywhere in Tech Station. On a full screen everything grows along."), False, False, 0)
        self.sw_contrast = ui.switch(su.conf_get("contrast", False), lambda v: self._loading or (su.conf_set("contrast", v), ui.install_css(1), self.app.win and self.app.win.queue_draw()))
        x.pack_start(ui.setting_row("Strong contrast", self.sw_contrast, "White on black, with an edge around everything you can press. No lamps in the background."), False, False, 0)
        self.sw_calm = ui.switch(su.conf_get("calm", False), lambda v: self._loading or (su.conf_set("calm", v), ui.keep_still()))
        x.pack_start(ui.setting_row("Less movement and flicker", self.sw_calm, "Nothing glides or fades, and the TV shows a still screen instead of static. Goes by itself if your "
                                    "desktop has animations off."), False, False, 0)
        x.pack_start(ui.setting_row("Subtitles on the TV", ui.button("Set up…", lambda: TvSetup(self.app.win, self.app.page("tv"), "subtitles").run()), "On or off, your own subtitle files, "
                                    "the language, how big, and which color."), False, False, 0)
        b.pack_start(c, False, False, 0)

        # ---- startup & tray
        c, x = ui.card("Startup & tray")
        self.sw_login = ui.switch(autostart_on(), self._set_login)
        x.pack_start(ui.setting_row("Start at login", self.sw_login, "Sits in the tray, ready; the window "
                                                                      "doesn't pop up."), False, False, 0)
        self.sw_tray = ui.switch(su.conf_get("tray", True), lambda v: self.app.set_tray(v))
        x.pack_start(ui.setting_row("Keep running in the tray", self.sw_tray,
                                    "Closing the window hides it instead of quitting, so hotspot, backups and "
                                    "wardriving keep going."), False, False, 0)
        self.start_page = ui.combo([("home", "Home")], su.conf_get("start_page", "home"),
                                   lambda v: self._loading or su.conf_set("start_page", v))
        x.pack_start(ui.setting_row("Open on", self.start_page), False, False, 0)
        b.pack_start(c, False, False, 0)

        # ---- passwords
        c, x = ui.card("Password prompts", "Tech Station itself never runs as administrator. Only the one change you ask for does.")
        self.sw_every = ui.switch(su.everyday_on(), self._set_everyday)
        x.pack_start(ui.setting_row("Don't ask for everyday settings", self.sw_every,
                                    "Power, graphics mode, memory helpers, drive health, Wi-Fi scans, firewall on and the like just "
                                    "happen. Any program you run could change those too without asking. It still asks before "
                                    "erasing drives, reading network traffic or keys, installing things, starting Windows, or "
                                    "turning protection off."), False, False, 0)
        b.pack_start(c, False, False, 0)

        # ---- home
        c, x = ui.card("Home & page list", "Drag pages and categories into your own order, rename categories, make new ones, pin "
                                           "the pages you use most and hide the ones you never do.")
        x.pack_start(ui.hbox(ui.button("Edit home…", lambda: self.app.win.set_editing(True), "go"),
                             ui.button("Reset to original", self.reset_side)), False, False, 0)
        self.side_info = ui.label("", "dim", "small", wrap=True)
        x.pack_start(self.side_info, False, False, 0)
        self.name = Gtk.Entry(width_chars=16, max_length=30)
        name = su.conf_get("home_name")
        self.name.set_text(daily.account_name() if name is None else name)
        self.name.connect("changed", lambda e: su.conf_set("home_name", " ".join(e.get_text().split())))
        x.pack_start(ui.setting_row("Your name", self.name, "For the hello at the top of Home. Empty is fine too. It stays on this "
                                    "PC."), False, False, 0)
        self.sw_hellos = ui.switch(su.conf_get("home_hellos", True), lambda v: su.conf_set("home_hellos", v))
        x.pack_start(ui.setting_row("Different hellos", self.sw_hellos, "A new one when you open Tech Station or come back to Home after a "
                                    "while. Off: just the time of day."), False, False, 0)
        self.sw_say = ui.switch(su.conf_get("home_say", True), lambda v: su.conf_set("home_say", v))
        x.pack_start(ui.setting_row("A line a day", self.sw_say, "One at the top of Home, a new one each day. They come "
                                    "with the app, so nothing goes online."), False, False, 0)
        self.sw_sharp = ui.switch(su.conf_get("home_sharp", False), lambda v: self._loading or su.conf_set("home_sharp", v))
        x.pack_start(ui.setting_row("Sharp instead of kind", self.sw_sharp, "Sun Tzu, Machiavelli, Gracián and La Rochefoucauld on standing "
                                    "your ground and seeing through people. The small button next to the line on Home swaps them too."), False, False, 0)
        x.pack_start(ui.setting_row("Weather", ui.button("Set up…", lambda: self.app.page("home").weather.ask()), "At the top of "
                                    "Home. Off until you turn it on, because it has to go online."), False, False, 0)
        self.sw_music = ui.switch(su.conf_get("home_music", True), lambda v: su.conf_set("home_music", v))
        x.pack_start(ui.setting_row("Now playing", self.sw_music, "The song, its cover and pause / next at the top of Home, from "
                                    "Spotify, your browser or any other player."), False, False, 0)
        self.sw_media = ui.switch(su.conf_get("tab_media", True), lambda v: self._tab("tab_media", v))
        x.pack_start(ui.setting_row("Media tab", self.sw_media, "Next to Home: what's playing, big, with your albums, your movies and shows, "
                                    "and what you have to watch with."), False, False, 0)
        self.sw_tv = ui.switch(tv.tab_on(), lambda v: self._tab("tab_tv", v))
        x.pack_start(ui.setting_row("TV tab", self.sw_tv, "Next to Media: an old TV with channels made of your own shows and movies. Shows up by itself "
                                    "if you have a Kodi library."), False, False, 0)
        x.pack_start(ui.setting_row("TV setup", ui.button("Set up…", lambda: TvSetup(self.app.win, self.app.page("tv")).run()), "Which channels there "
                                    "are, also by network or for one show, and which language it speaks. Also in the TV's own menu."), False, False, 0)
        x.pack_start(ui.setting_row("TV channels of your own", ui.button("Make one…", lambda: TvSetup(self.app.win, self.app.page("tv"), make=True).run()), "Old horror, short "
                                    "cartoons, whatever you like: by genre, year, length and more, and by variables you make up yourself, like a mood."), False, False, 0)
        x.pack_start(ui.setting_row("Play this when…", ui.button("Choose…", lambda: TvSetup(self.app.win, self.app.page("tv"), when=True).run()), "An episode or movie of yours gets on "
                                    "the TV when something is in the news, or on a holiday."), False, False, 0)
        self.sw_lab = ui.switch(su.conf_get("tab_lab", True), lambda v: self._tab("tab_lab", v))
        x.pack_start(ui.setting_row("Lab tab", self.sw_lab, "Next to Home: the gear you plug in, the nerdier pages, and what this PC is made "
                                    "of."), False, False, 0)
        self.sw_asktab = ui.switch(claudecode.tab_on(), lambda v: self._tab("tab_ask", v))
        x.pack_start(ui.setting_row("Ask tab", self.sw_asktab, "Next to Home: ask Claude about your PC. It runs Claude Code, Anthropic's program, "
                                    "which you install and sign in to yourself. Shows up by itself if you have it."), False, False, 0)
        self.sw_albums = ui.switch(su.conf_get("home_albums", True), lambda v: self._home("home_albums", v))
        x.pack_start(ui.setting_row("Albums when it's quiet", self.sw_albums, "A few from your music folder when nothing plays. Click one to "
                                    "put it on. The ⋮ next to them picks the folder and the player."), False, False, 0)
        self.sw_near = ui.switch(su.conf_get("home_devices", True), lambda v: self._home("home_devices", v))
        x.pack_start(ui.setting_row("Connected devices", self.sw_near, "Your Bluetooth things at the top of Home, with noise control "
                                    "for headphones that have a driver."), False, False, 0)
        self.sw_glow = ui.switch(su.conf_get("home_glow", True), lambda v: self._home("home_glow", v))
        x.pack_start(ui.setting_row("The cover lights the room", self.sw_glow, "While music plays, Home glows in the colors of the album "
                                    "cover."), False, False, 0)
        self.sw_volume = ui.switch(su.conf_get("home_volume", True), lambda v: self._home("home_volume", v))
        x.pack_start(ui.setting_row("Volume with the music", self.sw_volume, "A slider and where the sound goes, on the Now playing "
                                    "card."), False, False, 0)
        self.sw_strip = ui.switch(su.conf_get("home_strip", True), lambda v: self._home("home_strip", v))
        x.pack_start(ui.setting_row("Volume and brightness", self.sw_strip, "One slim card with both sliders and night light. It only shows "
                                    "what this PC has."), False, False, 0)
        self.sw_moods = ui.switch(su.conf_get("home_moods", True), lambda v: self._home("home_moods", v))
        x.pack_start(ui.setting_row("Screen moods", self.sw_moods, "Movie, Night, Gaming and Quiet, and your own presets from the Display "
                                    "page. Press one again and everything goes back to how it was."), False, False, 0)
        self.sw_watch = ui.switch(su.conf_get("home_watch", True), lambda v: self._home("home_watch", v))
        x.pack_start(ui.setting_row("Movies and shows", self.sw_watch, "Posters and TV channels from your Kodi library, on Home and on the Media tab. "
                                    "Only there if you have one. They're already on this PC, so nothing goes online."), False, False, 0)
        self.sw_fresh = ui.switch(su.conf_get("lib_fresh", True), self._fresh)
        self.fresh, self._asks_fresh = ui.label("", "dim", "small", wrap=True), 0
        x.pack_start(ui.setting_row("Keep Kodi up to date", self.sw_fresh, "Something new, renamed or deleted on your drive, or a description you changed (.nfo): "
                                    "Kodi's library, the posters here and the TV guide follow. It happens in a Kodi you don't see, which looks up new titles online the way "
                                    "you set it up there."), False, False, 0)
        x.pack_start(ui.hbox(self.fresh, ui.button("Look now", self._fresh_now), expand_first=True), False, False, 0)
        self.watch_on = ui.combo([("tv", "The TV"), ("kodi", "Kodi")], su.conf_get("watch_on", "tv"), lambda v: su.conf_set("watch_on", v))
        x.pack_start(ui.setting_row("Posters play on", self.watch_on, "The TV is the one in the TV tab, so its guide and channels are a press away. Kodi is sharper on a big "
                                    "screen, and has surround sound. Click right on a poster for the other one, just that time. Your place in a movie or show goes along."), False, False, 0)
        self.sw_full = ui.switch(su.conf_get("watch_full", True), lambda v: su.conf_set("watch_full", v))
        x.pack_start(ui.setting_row("Movies fill the screen", self.sw_full, "The TV or Kodi goes full screen when you start something from its poster. F11 "
                                    "(OPTIONS on a controller) switches the TV between the two, and the \\ key does it in Kodi."), False, False, 0)
        self.sw_back = ui.switch(su.conf_get("watch_back", True), lambda v: su.conf_set("watch_back", v))
        x.pack_start(ui.setting_row("Come back after a movie", self.sw_back, "When it's over, or you stop it, you're back at its poster. Kodi closes, "
                                    "if Tech Station opened it."), False, False, 0)
        self.sw_usb = ui.switch(su.conf_get("home_usb", True), lambda v: self._home("home_usb", v))
        x.pack_start(ui.setting_row("Plugged-in drives", self.sw_usb, "USB drives and sticks, with the space that's left and an Eject "
                                    "button. Gone again when you unplug them."), False, False, 0)
        self.sw_keys = ui.switch(su.conf_get("home_keys", True), lambda v: self._home("home_keys", v))
        x.pack_start(ui.setting_row("Phone Keys reminder", self.sw_keys, "Your phone can be this PC's keyboard and touchpad. Says if it's "
                                    "connected. Only if you have the add-on."), False, False, 0)
        self.sw_ask = ui.switch(su.conf_get("home_ask", True), lambda v: self._home("home_ask", v))
        x.pack_start(ui.setting_row("“What do you need?”", self.sw_ask, "Common problems on Home, in plain words. One line once you have pinned "
                                    "something yourself."), False, False, 0)
        self.sw_list = ui.switch(su.conf_get("side_shown", True), lambda v: self._loading or self.app.win.show_list(v))
        x.pack_start(ui.setting_row("Page list beside pages", self.sw_list, "The rest of the category you're in, one click away. "
                                    "The list button in the title bar does the same."), False, False, 0)
        self.sw_compact = ui.switch(su.conf_get("side_compact", False),
                                    lambda v: (su.conf_set("side_compact", v), ui.install_css(1)))
        x.pack_start(ui.setting_row("Compact page list", self.sw_compact, "Tighter rows."), False, False, 0)
        b.pack_start(c, False, False, 0)

        # ---- controller
        c, x = ui.card("Game controller", "Plug one in or connect it over Bluetooth, then press any button while Tech Station is in "
                                          "front. The bar at the bottom shows what the buttons do.")
        self.sw_pad = ui.switch(su.conf_get("pad_nav", True), self._pad_nav)
        x.pack_start(ui.setting_row("Control Tech Station with it", self.sw_pad, "It only listens while Tech Station is in front, so it "
                                    "never clicks anything while you play. DS4 Hub's mouse mode waits until you leave."), False, False, 0)
        self.sw_glide = ui.switch(su.conf_get("pad_glide", True), lambda v: su.conf_set("pad_glide", v))
        x.pack_start(ui.setting_row("The ring glides", self.sw_glide, "From button to button, and the page scrolls along. Off: it jumps. Try that "
                                    "if it leaves smudges behind on an NVIDIA card."), False, False, 0)
        b.pack_start(c, False, False, 0)

        # ---- look
        c, x = ui.card("Look")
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
        sw.pack_start(self.accent_name, False, False, 6)
        x.pack_start(ui.setting_row("Accent color", sw, "Buttons, switches, the selected page."), False, False, 0)
        self.sw_start_full = ui.switch(su.conf_get("start_full", False), lambda v: su.conf_set("start_full", v))
        x.pack_start(ui.setting_row("Open full screen", self.sw_start_full, "F11 or the button in the title bar switches any time, and so "
                                    "does OPTIONS on a controller."), False, False, 0)
        self.sw_full_big = ui.switch(su.conf_get("full_big", True), lambda v: (su.conf_set("full_big", v), self.app.win and self.app.win.fit_screen()))
        x.pack_start(ui.setting_row("Bigger on a full screen", self.sw_full_big, "Text, buttons and covers grow with the screen. Off: the same "
                                    "size as in a window, so more fits."), False, False, 0)
        b.pack_start(c, False, False, 0)

        # ---- notifications
        c, x = ui.card("Notifications", "Desktop pop-ups for things that happen while the window is closed.")
        n = su.conf_get("notify", {}) or {}
        self.sw_nall = ui.switch(n.get("all", True), lambda v: self._notify("all", v))
        x.pack_start(ui.setting_row("Show notifications", self.sw_nall), False, False, 0)
        self.n_sw = {}
        for k, label in NOTIFY_KINDS:
            s = ui.switch(n.get(k, True), lambda v, k=k: self._notify(k, v))
            self.n_sw[k] = s
            x.pack_start(ui.setting_row("    " + label, s), False, False, 0)
        x.pack_start(ui.hbox(ui.button("Send a test", lambda: self.app.notify(
            "jays-tech-station-test", "Tech Station", "Notifications work."))), False, False, 0)
        b.pack_start(c, False, False, 0)

        # ---- data
        c, x = ui.card("Your data", "Where Tech Station keeps things. Nothing here is uploaded anywhere.")
        self.data_grid = Gtk.Grid(column_spacing=16, row_spacing=6)
        x.pack_start(self.data_grid, False, False, 0)
        rk = Gtk.FileChooserButton(title="Repair kit folder", action=Gtk.FileChooserAction.SELECT_FOLDER)
        os.makedirs(su.repair_dir(), exist_ok=True)
        rk.set_filename(su.repair_dir())
        rk.connect("file-set", lambda w: (su.conf_set("repair_docs", w.get_filename()), self.refresh()))
        x.pack_start(ui.setting_row("Repair kit folder", rk, "Where job reports, rescues, wipe certificates and "
                                                             "client diagnostics go."), False, False, 0)
        x.pack_start(ui.label("Saved logins and tokens", "b"), False, False, 4)
        self.secret_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        x.pack_start(self.secret_box, False, False, 0)
        b.pack_start(c, False, False, 0)

        # ---- backup / restore
        c, x = ui.card("Back up & restore settings", "Everything you set in Tech Station is one file. Save a copy "
                                                     "before a reinstall, or move it to another PC.")
        self.with_secrets = Gtk.CheckButton(label="Include saved tokens (WiGLE etc.) in the copy")
        x.pack_start(ui.hbox(ui.button("Save a copy…", self.export, "go"), ui.button("Load a copy…", self.import_),
                             self.with_secrets), False, False, 0)
        x.pack_start(ui.hbox(ui.button("Reset all settings…", self.reset_all, "danger"),
                             ui.label("Your files (reports, captures, the wardriving database) are kept.", "dim",
                                      "small")), False, False, 0)
        b.pack_start(c, False, False, 0)

        # ---- add-ons
        c, x = ui.card("Add-ons", "Extra apps that come with Tech Station. Install them from the Tech Station "
                                  "folder whenever you like.")
        self.addon_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        x.pack_start(self.addon_box, False, False, 0)
        b.pack_start(c, False, False, 0)

        # ---- tools
        c, x = ui.card("Tools Tech Station uses", "Kodi, FFmpeg, ADB, Nmap and the rest: see what you have, install, update, reinstall or remove them, and find "
                                                  "Kali Linux tools.")
        self.tools_l = ui.label("", wrap=True)
        x.pack_start(self.tools_l, False, False, 0)
        x.pack_start(ui.hbox(ui.button("Manage tools", lambda: self.app.open_page("toolbox"), "go"),
                             ui.button("Run the installer", lambda: self.run_installer(), tip="Opens a terminal: puts Tech Station and everything it needs in place again"),
                             ui.button("Restart Tech Station", self.app.restart)), False, False, 0)
        b.pack_start(c, False, False, 0)

        # ---- about
        c, x = ui.card("About")
        self.about = ui.label("", "dim", wrap=True, sel=True)
        x.pack_start(self.about, False, False, 0)
        x.pack_start(ui.hbox(ui.button("Read the README", self.readme),
                             ui.button("Open settings folder", lambda: su.run(["xdg-open", su.CONF_DIR], timeout=3))),
                     False, False, 0)
        b.pack_start(c, False, False, 0)

    def _pad_nav(self, on):
        su.conf_set("pad_nav", on)
        self.app.nav.changed()

    def _tab(self, key, on):
        if not self._loading:
            su.conf_set(key, on)
            self.app.win.show_rooms()

    def _home(self, key, on):
        if not self._loading:
            su.conf_set(key, on)
            self.app.win.pages["home"].fill()

    # ------------------------------------------------------------ refresh
    def refresh(self):
        win = self.app.win
        if win is not None and hasattr(win, "pages"):
            cur = su.conf_get("start_page", "home")
            self._loading = True
            self.sw_list.set_active(su.conf_get("side_shown", True))
            self.sw_sharp.set_active(su.conf_get("home_sharp", False))  # and for this one
            self.sw_ask.set_active(su.conf_get("home_ask", True))  # Home has its own button for this one
            self.start_page.remove_all()
            self.start_page.append("home", "Home")
            self.start_page.append("media", "Media")
            self.start_page.append("tv", "TV")
            self.start_page.append("lab", "Lab")
            self.start_page.append("ask", "Ask")
            self.start_page.append("last", "The page you were on last")
            for g in layout.load(list(win.pages)):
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
            self._loading = False
            self.fill_fresh()
            groups = layout.load(list(win.pages))
            hid = layout.hidden()
            self.side_info.set_text(f"{len(groups)} categories · {sum(len(g['pages']) for g in groups)} pages"
                                    + (f" · hidden: {', '.join(win.pages[p].title for p in hid if p in win.pages)}"
                                       if hid else "") + (" · customized" if layout.is_custom() else " · original"))
        self.sw_login.set_active(autostart_on())
        self._show_everyday()
        self._fill_secrets()
        self._fill_addons()
        su.background(lambda: tools.scan(), self._fill_tools)
        su.background(lambda: [(n, p, os.path.exists(p), du(p) if os.path.exists(p) else 0)
                               for n, p in data_places()], self._fill_data)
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
        if isinstance(rows, Exception):
            return
        for ch in self.data_grid.get_children():
            self.data_grid.remove(ch)
        for i, (name, path, ok, size) in enumerate(rows):
            self.data_grid.attach(ui.label(name, "b"), 0, i, 1, 1)
            self.data_grid.attach(ui.label(path.replace(su.HOME, "~"), "dim", "small", "mono"), 1, i, 1, 1)
            self.data_grid.attach(ui.label(su.human(size) if ok else "not yet", "dim", "small"), 2, i, 1, 1)
            target = path if os.path.isdir(path) else os.path.dirname(path)
            btn = ui.button("Open", lambda t=target: su.run(["xdg-open", t], timeout=3))
            btn.set_sensitive(ok)
            self.data_grid.attach(btn, 3, i, 1, 1)
        self.data_grid.show_all()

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
            self.secret_box.pack_start(ui.hbox(ui.label(label), ui.button("Forget", lambda k=key: self.forget(k)),
                                               expand_first=True), False, False, 0)
        if not any_:
            self.secret_box.pack_start(ui.label("Nothing saved.", "dim", "small"), False, False, 0)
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
            row = ui.hbox(ui.label("✔" if ok else "○", "ok" if ok else "dim"),
                          ui.vbox(ui.label(name, "b"), ui.label(what, "dim", "small", wrap=True), gap=0))
            row.pack_end(ui.button("Reinstall…" if ok else "Install…", lambda k=key: self.run_installer(f"--with {k}")), False, False, 0)
            self.addon_box.pack_start(row, False, False, 0)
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

    def _fill_tools(self, states):
        if isinstance(states, Exception):
            return self.tools_l.set_text("Couldn't look at what you have.")
        have, lost, new = tools.summary(states)
        said = [f"{have} of {sum(t['id'] in states for t in tools.CATALOG)} installed", *([f"{len(new)} with an update"] if new else []), *([f"missing: {', '.join(lost)}"] if lost else [])]
        if not os.path.exists(su.HELPER) and not su.FAKE:
            said.append("the part that runs as administrator is missing too: run the installer")
        self.tools_l.set_text(" · ".join(said))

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

    def _past_updates(self, x):
        """What changed in the last 3 updates you got. The newest is open, the others fold out."""
        import techstation
        had = updates.past(techstation.VERSION)
        if not had:
            return
        x.pack_start(ui.label("Your last updates" if len(had) > 1 else "Your last update", "b"), False, False, 0)
        for n, (v, what) in enumerate(had):
            fold = Gtk.Expander(label=f"{v} (you have this one)" if v == techstation.VERSION else v, expanded=n == 0)
            notes = ui.label(updates.markup(what), "small", wrap=True, sel=True, markup=True)
            notes.set_margin_top(4)
            fold.add(notes)
            x.pack_start(fold, False, False, 0)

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
