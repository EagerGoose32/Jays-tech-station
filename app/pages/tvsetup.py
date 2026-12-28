"""TV setup, in three tabs: which channels there are, which subtitles you see and how, and the sound and the picture. Kept as you change it.
What you change while you watch is also in the TV's own menu (tvmenu.py)."""
import os

from gi.repository import Gdk, GLib, Gtk

import kodi
import livenews
import mpvlib
import privacy
import subhunt
import sysutil as su
import tube
import tunes
import tv
import tvlook
import tvmine
import ui
import weather
from pages import tvbreak, tvchannel, tvinside, tvrain, tvwhen, weatherbox

TABS = (("channels", "Channels"), ("subtitles", "Subtitles"), ("picture", "Sound & picture"))
STEPS = (0.1, 0.5)  # seconds the subtitles move: a little, or a lot
MANY = 10       # with more shows than this you can search
NO_ROOM = "All the numbers are taken. Switch another one off first."
BEST = "best"   # the subtitles we'd pick
AS_IS = "file"  # (a dropdown needs a name for "whatever the file says")


class TvSetup:
    def __init__(self, parent, page, tab="channels", make=False, when=False):
        """make: go straight to making a channel. when: to "Play this when…"."""
        self.page, self.make, self.when = page, make, when
        d = self.d = Gtk.Dialog(title="TV setup", transient_for=parent, modal=True, resizable=False)
        d.add_button("Close", Gtk.ResponseType.CANCEL)
        d.get_content_area().set_border_width(18)
        d.get_content_area().set_spacing(14)
        high = parent.get_allocated_height() if parent else 700
        self.stack, areas = Gtk.Stack(), []
        for name, title in TABS:
            area = ui.vbox(gap=14)
            area.set_margin_end(16)  # (room for the scroll bar)
            scroll = ui.scrolled(area)
            scroll.set_size_request(ui.px(600), max(330, min(ui.px(600), int(high * 0.72))))
            self.stack.add_titled(scroll, name, title)
            areas.append(area)
        tabs = Gtk.StackSwitcher(stack=self.stack, halign=Gtk.Align.CENTER)
        d.get_content_area().pack_start(tabs, False, False, 0)
        d.get_content_area().pack_start(self.stack, True, True, 0)
        d.flip = self._flip  # (L1 and R1: padnav.py)
        d.connect("key-press-event", self._key)
        channels, subs, area = areas
        self._subtitles(subs)
        area.add(ui.label("Sound", "h"))
        langs = [(k, name) for k, (name, _codes, _called) in mpvlib.LANGUAGES.items()] + [(AS_IS, "Whatever the file says")]
        self.speak = ui.combo(langs, su.conf_get("tv_audio", tv.SPEAK) or AS_IS, self._speak)
        area.add(ui.setting_row("Language", self.speak, "If a movie or episode has it. If it doesn't, you get the original. English also gets you English subtitles then, "
                                "if there are any."))
        self.now, self.holder = None, Gtk.Box()
        self.row = ui.hideable(ui.setting_row("What's on now", self.holder, "Still the wrong language? Then its tracks are mixed up. Pick another, and it's kept for this file."))
        area.add(self.row)
        self.voices = ui.combo([(k or AS_IS, name) for k, (name, _f) in tvlook.VOICES.items()], tvlook.voices() or AS_IS, lambda k: page.want_sound("tv_voices", "" if k == AS_IS else k))
        area.add(ui.setting_row("Voices", self.voices, "Clear voices lifts them out of the music. Late night keeps the loud parts down and what people say up."))
        for k, what in tvlook.TONES:
            area.add(ui.setting_row(what, ui.slider(tvlook.tone(k), -tvlook.TONE, tvlook.TONE, 1, lambda v, k=k: page.want_sound(f"tv_{k}", round(v), soon=True))))
        page.look_where()
        lips = ui.button("On the TV…", self._on_the_tv)
        area.add(ui.setting_row("Lip sync", lips, "Do the lips move too early or too late? That's in the TV's own menu, under Sound, so you see it while you change it. "
                                "It's kept for each pair of speakers or headphones." + " Switch the TV on first." * (not page.on)))
        lips.set_sensitive(page.on)
        area.add(ui.setting_row("Speaker", ui.combo([("full", "All there is"), ("speaker", "Like a TV's own speaker")], "speaker" if su.conf_get("tv_speaker", False) else "full",
                                                          lambda k: page.want_speaker(k == "speaker")), "A TV's own speaker had no real bass, no real treble and hardly any stereo. Just as loud."))
        area.add(ui.setting_row("Sounds of the set", ui.switch(su.conf_get("tv_clicks", True), lambda on: su.conf_set("tv_clicks", on)), "A click and a hum when it goes on, "
                                "a click and a crackle when it goes off. As loud as the TV is."))
        area.add(ui.label("Picture", "h"))
        self._looks(area)
        area.add(ui.setting_row("The picture lights the room", ui.switch(page.light, page.want_light), "The wall and the set catch its colors, slowly, so nothing flashes."))
        area.add(ui.setting_row("Next to old shows too, on a full screen", ui.switch(su.conf_get("tv_light_full", False), page.want_beside), "A faint light where it's black now."))
        self.fit = ui.combo([(k or AS_IS, name) for k, (name, _said) in page.fits.items()], su.conf_get("tv_fit", "") or AS_IS,
                            lambda k: page.fit("" if k == AS_IS else k))
        area.add(ui.setting_row("Old shows on a full screen", self.fit, "They were made for a square TV, so there's black next to them. Zoomed in cuts off a bit "
                                "of the top and bottom. Z on a keyboard switches too."))
        self.logos = ui.switch(page.logos, page.want_logos)
        area.add(ui.setting_row("Channel logo in the corner", self.logos, "See-through, and out of the way of the subtitles and of what the TV writes itself."))
        area.add(ui.setting_row("Your own logos", ui.button("Open the folder", self._logo_folder), "Put a picture in it and call it after the channel's number or its name, "
                                "like 4.png. By its name it stays with the channel when you move that. A see-through .png looks best. It's there the next time you switch to that channel."))
        self.sky = ui.vbox(gap=14)
        channels.add(self.sky)
        self._weather()
        self.live = ui.vbox(gap=14)
        channels.add(self.live)
        self._live()
        self.lists = ui.vbox(gap=14)
        self.lists.add(ui.label("Looking at your Kodi library…", "dim", "small"))
        channels.add(ui.vbox(ui.label("Special days", "b"), ui.label("Something of yours that goes with today, in the evening. The guide says TODAY, and why.", "dim", "small", wrap=True), gap=2))
        channels.add(ui.setting_row("Holidays", ui.switch(su.conf_get("tv_holidays", True), lambda on: page.want_today("tv_holidays", on)), "Christmas episodes at Christmas, scary ones for "
                                    "Halloween, and some smaller days."))
        self.news = ui.switch(su.conf_get("tv_news", False), lambda on: page.want_today("tv_news", on))
        channels.add(ui.setting_row("What's in the news", self.news, "Reads Wikipedia's news every 2 hours, and the last 30 days of it count. An actor who's in "
                                    "the news gets one of their movies on. Hackers get a hacker movie, and AI gets machines that turn on people. Wikipedia doesn't hear what you have."))
        self.whens = ui.button("Choose…", self._whens)
        self.whens.set_sensitive(False)  # (until it knows what you have)
        self.when_said = ui.setting_row("Play this when…", self.whens, "One of your episodes or movies for something in the news, or for a holiday. Like The Sopranos when Americans bomb Iran.")
        channels.add(self.when_said)
        channels.add(self.lists)
        self.lib, self.open, self.rows = None, True, {}
        d.show_all()
        self.stack.set_visible_child_name(tab)
        d.start_at = tabs.get_children()[[name for name, _title in TABS].index(tab)]
        self._tracks()
        if page.putting:  # (you closed this while it was at it)
            page.put_then = self._put_done
            GLib.timeout_add(700, self._far)
        if page.lib:
            self._channels(page.lib)
        else:  # (from Settings, before the TV was ever open)
            su.background(kodi.read, lambda r: self.open and self._channels(None if isinstance(r, Exception) else r))

    def _flip(self, by):
        kids = self.stack.get_children()
        self.stack.set_visible_child(kids[(kids.index(self.stack.get_visible_child()) + by) % len(kids)])

    def _key(self, _w, ev):
        """Ctrl+Page Up and Page Down, like tabs everywhere."""
        by = {Gdk.KEY_Page_Up: -1, Gdk.KEY_Page_Down: 1}.get(ev.keyval)
        if by and ev.state & Gdk.ModifierType.CONTROL_MASK:
            self._flip(by)
            return True
        return False

    def _on_the_tv(self):
        """The TV's own menu, at Sound."""
        self.d.response(Gtk.ResponseType.CANCEL)
        page = self.page
        GLib.idle_add(lambda: (page.on and page.open_menu("sound"), False)[1])

    # ------------------------------------------------------------ how it looks
    def _looks(self, area):
        """What the look and its sliders are, for the channel that's on. You see what you do, behind the window."""
        page, self.slides, self.filling = self.page, {}, False
        self.look = ui.combo([(k or AS_IS, name) for k, (name, *_x) in tvlook.LOOKS.items()], tvlook.look(page.n) or AS_IS,
                             lambda k: self._paint(lambda: tvlook.want_look(page.n, "" if k == AS_IS else k)))
        area.add(ui.setting_row("Look", self.look, "Each one keeps its own sliders."))
        for k, what, more in tvlook.SLIDERS:
            self.slides[k] = ui.slider(tvlook.moved(page.n)[k], -tvlook.MOST, tvlook.MOST, 1, lambda v, k=k: self._paint(lambda: tvlook.move(page.n, k, v)))
            area.add(ui.setting_row(what, self.slides[k], more))
        self.normal = ui.button("Put them back", lambda: self._paint(lambda: tvlook.back_to_normal(page.n)))
        area.add(ui.setting_row("The sliders of this look", self.normal))
        self.only = ui.switch(tvlook.own(page.n), lambda on: self._paint(lambda: tvlook.only_here(page.n, on)))
        if page.on:
            area.add(ui.setting_row(f"Only for channel {page.n}", self.only, "The channel that's on now gets a picture of its own. Off again, and it's like the others."))

    def _paint(self, do):
        if self.filling:
            return
        do()
        self.page.repaint()
        self.filling = True  # (now the rest of the window says it too, and that isn't you)
        self.look.set_active_id(tvlook.look(self.page.n) or AS_IS)
        for k, to in tvlook.moved(self.page.n).items():
            self.slides[k].set_value(to)
        self.filling = False

    @staticmethod
    def _logo_folder():
        os.makedirs(tv.logos(), exist_ok=True)
        su.background(lambda: su.run(["xdg-open", tv.logos()], timeout=8))

    # ------------------------------------------------------------ subtitles
    def _subtitles(self, area):
        page = self.page
        area.add(ui.label("Always", "h"))
        self.subs = ui.switch(page.cc, page.want_subs)
        area.add(ui.setting_row("Show subtitles", self.subs, "On everything that has them. Also in the TV's own menu, and a button on the set."))
        area.add(ui.setting_row("Get missing ones from the internet", ui.switch(page.getting, page.want_getting), "For episodes that don't have any. It tells a "
                                "subtitle site (Gestdown) which episode, and puts the file next to the video, so Kodi has it too. Movies aren't on there."))
        area.add(ui.setting_row("Line them up with the voices", ui.switch(page.lining, page.want_lining), "Too early or too late? It listens when people talk, and moves them. "
                                "On this PC, and your files stay as they are. If it can't tell, or you moved them yourself, it leaves them alone."))
        self.first = ui.combo([(BEST, "Whatever fits best"), ("file", "Separate files first"), ("inside", "Those in the video first")], su.conf_get("tv_sub_first", "") or BEST,
                              lambda k: self._read("tv_sub_first", "" if k == BEST else k))
        area.add(ui.setting_row("If there are more", self.first, "Separate files are .srt, .ass and the like, next to the video or in a folder called Subs."))
        self.lang = ui.combo([(k, name) for k, (name, _codes, _called) in mpvlib.LANGUAGES.items()], tv.reading()["want"], lambda k: self._read("tv_sub_lang", k))
        area.add(ui.setting_row("Subtitle language", self.lang))
        self.sounds = ui.switch(tv.reading()["sounds"], lambda on: self._read("tv_sub_sounds", on))
        area.add(ui.setting_row("Describe sounds too", self.sounds, "Who's talking, and things like [DOOR CREAKS]. Made for deaf and hard of hearing people. Only if there are any like that."))
        self.size = ui.combo([(k, name) for k, (name, _n) in page.sub_sizes.items()], su.conf_get("tv_sub_size", "normal"), lambda k: page.restyle("tv_sub_size", k))
        area.add(ui.setting_row("Size", self.size, "On the TV tab. Kodi has its own size and look, in its settings."))
        self.sub_look = ui.combo([(k, name) for k, (name, _n) in page.sub_looks.items()], su.conf_get("tv_sub_look", "box"), lambda k: page.restyle("tv_sub_look", k))
        area.add(ui.setting_row("Look", self.sub_look))
        # what's on now
        area.add(ui.label("What's on now", "h"))
        self.pick, self.pick_holder = None, Gtk.Box()
        self.file = ui.button("Choose a file…", self._choose_file, tip="A subtitle file you downloaded, wherever it is")
        self.pick_said = ui.label("", "dim", "small", wrap=True)
        self.hunt = ui.button("", self._hunt)
        self.inside = ui.button("Put them inside the video…", self._put_inside, tip="So they go wherever the video goes")
        self.line = ui.button("Line them up", self._line, tip="Listens when people talk, and moves them so they fit")
        self.shift_said = ui.label("", x=0.5)
        self.shift_said.set_width_chars(15)
        small, big = STEPS
        self.nudges = {by: ui.button(f"{'−' if by < 0 else '+'}{abs(by):g}", lambda by=by: self._shift(by)) for by in (-big, -small, small, big)}
        for by, b in self.nudges.items():
            ui.describe(b, f"Subtitles {abs(by):g} seconds {'later' if by > 0 else 'sooner'}")
        self.sub_row = ui.hideable(ui.vbox(
            ui.setting_row("Which ones", ui.hbox(self.pick_holder, self.file), "Those in the video, the files next to it, or one you choose. "
                           "It's kept for this movie or episode."),
            ui.hbox(self.line, self.hunt, self.inside), self.pick_said,
            ui.setting_row("Timing", ui.hbox(self.nudges[-big], self.nudges[-small], self.shift_said, self.nudges[small], self.nudges[big]),
                           "Too late? − brings them sooner. Too early? + holds them back. In seconds, and kept for this one, on the TV tab."), gap=14))
        area.add(self.sub_row)
        self.sub_none = ui.hideable(ui.label("Switch the TV on, and here you can choose a subtitle file for what's on.", "dim", "small", wrap=True))
        area.add(self.sub_none)

    def _read(self, key, value):
        self.page.read(key, value)
        self._sub_list()

    def _sub_list(self, trouble=""):
        """The subtitles of what's on, to pick from."""
        p = self.page.player
        on = bool(p and self.page.mode == "video")
        self.sub_row.set_visible(on)
        self.sub_none.set_visible(not on)
        if self.pick:
            self.pick.destroy()
            self.pick = None
        if not on:
            return
        now, some = p.reads()
        mine, self.path = p.own.get(p.path, {}), p.path
        if some:
            names = [(k, name if len(name) < 42 else name[:18] + "…" + name[-22:]) for k, name in some]
            best = next((name for k, name in names if k == now), "") if mine.get("pick") is None else ""
            self.pick = ui.combo([(BEST, f"Automatic: {best}" if best else "Automatic"), *names], BEST if mine.get("pick") is None else mine["pick"],
                                 lambda k: self._show(None if k == BEST else next(x for x, _name in some if str(x) == k)))
            ui.describe(self.pick, "Which subtitles, for what's on now")
            self.pick_holder.add(self.pick)
            self.pick.show()
        x, show = self.page.now[0][self.page.now[1]][2:4]
        got = subhunt.known().get(self.path, {}).get("file")
        self.hunt.set_label("Try others from the internet" if got else "Look on the internet")
        self.hunt.set_visible(bool(show) and self.path == x["file"])
        job = self.page.putting
        self.inside.set_label(f"Stop ({round(job.far * 100)}%)" if job else "Put them inside the video…")
        self.inside.set_visible(bool(job) or subhunt.PutInside.can(self.path, now))
        self.pick_said.set_text(trouble or ("" if some else "There aren't any with this one yet."))
        self.pick_said.set_visible(bool(self.pick_said.get_text()))
        self.shift_said.set_text(self.page.timing())
        self.line.set_visible(now is not None)
        self.subs.set_active(self.page.cc)

    def _same(self):
        """Is it still the one you're choosing for? The next one can start behind the window."""
        p = self.page.player
        if p and self.page.mode == "video" and p.path == self.path:
            return True
        self._sub_list()
        return False

    def _show(self, pick):
        if self._same():
            self.page.show_subs(pick, lambda ok: self.open and self._sub_list("" if ok or pick is None else "That one can't be used. Is it a subtitle file?"))

    def _line(self):
        if not self._same():
            return
        self.line.set_sensitive(False)
        self.pick_said.set_text("Listening… that takes a few seconds, and longer for a movie.")
        self.pick_said.show()

        def then(said, _short):
            if self.open:
                self.line.set_sensitive(True)
                self._sub_list(said)
        self.page.line_up(then)

    def _hunt(self):
        if not self._same():
            return
        why = privacy.why_not("subs")
        if why:
            return self._sub_list(why + ".")
        self.hunt.set_sensitive(False)
        self.pick_said.set_text("Looking…")
        self.pick_said.show()

        def then(trouble):
            if self.open:
                self.hunt.set_sensitive(True)
                self._sub_list(trouble or "Watch a bit and see if they're right. If not, try others.")
        self.page.hunt(bool(subhunt.known().get(self.path, {}).get("file")), then)

    def _put_inside(self):
        if self.page.putting:
            return self.page.putting.stop()
        if not self._same():
            return
        size = os.path.getsize(self.path) / 1e9 if os.path.exists(self.path) else 0
        if not ui.confirm(self.d, "Put these subtitles inside the video?", "Watch a bit first, to be sure they're right.\n\nThis writes your video again with the subtitles in it. "
                          "Picture and sound are copied, not converted. The new one is compared with your old one, and only takes its place if everything is still "
                          f"in it. It needs {size:.1f} GB free on that drive for a moment, and can take a few minutes.", ok="Put them inside"):
            return
        if self._same():
            self.page.put_inside(self._put_done)
            self._sub_list()
            GLib.timeout_add(700, self._far)

    def _put_done(self, said):
        if self.open:
            self._sub_list(said)

    def _far(self):
        job = self.page.putting
        if self.open and job:
            self.inside.set_label(f"Stop ({round(job.far * 100)}%)")
        return bool(self.open and job)

    def _shift(self, by):
        if self._same():
            self.page.shift_subs(round(self.page.player.delay() + by, 1))
            self._sub_list()

    def _choose_file(self):
        if not self._same():
            return
        d = Gtk.FileChooserDialog(title="Choose a subtitle file", transient_for=self.d, modal=True, action=Gtk.FileChooserAction.OPEN)
        d.add_button("Cancel", Gtk.ResponseType.CANCEL)
        ui.cls(d.add_button("Use it", Gtk.ResponseType.OK), "go")
        d.set_default_response(Gtk.ResponseType.OK)
        for name, kinds in (("Subtitles", mpvlib.SUBS), ("All files", ("",))):
            f = Gtk.FileFilter()
            f.set_name(name)
            for k in kinds:
                f.add_pattern("*" + "".join(f"[{c}{c.upper()}]" if c.isalpha() else c for c in k))
            d.add_filter(f)
        last = su.conf_get("tv_sub_folder", "")
        d.set_current_folder(last if last and os.path.isdir(last) else os.path.dirname(self.path))
        ok, file = d.run() == Gtk.ResponseType.OK, d.get_filename()
        d.destroy()
        if ok and file and self.open:
            su.conf_set("tv_sub_folder", os.path.dirname(file))
            self._show(file)

    # ------------------------------------------------------------ the weather channel
    def _weather(self):
        """As it is now: other rows while the weather is off."""
        page = self.page
        for w in self.sky.get_children():
            w.destroy()
        self.sky.add(ui.vbox(ui.label("Weather channel", "b"), ui.label(f"On channel {tv.WEATHER}: your weather like it was on TV around 2005, page after page, with music.",
                                                                     "dim", "small", wrap=True), gap=2))
        town = ui.button("Change…" if weather.on() else "Set up…", lambda: weatherbox.TownWindow(page.app, None, self.d, self._weathered))
        if not weather.on():
            self.sky.add(ui.setting_row("The weather is off", town, "It has to go online, so it's your choice. It's the same weather as at the top of Home."))
            return self.sky.show_all()
        self.sky.add(ui.setting_row("On the TV", ui.switch(su.conf_get("tv_weather", True), lambda on: su.conf_set("tv_weather", on))))
        tries = ui.button("Try it", self._try_rain)
        tries.set_sensitive(page.on)
        self.sky.add(ui.setting_row("Rain and snow alerts", ui.hbox(tries, ui.combo(list(tvrain.HOW.items()), tvrain.how(), lambda k: su.conf_set("tv_rain", k)), gap=8),
                                    "On any channel: from when to when, once up to 12 hours before and once shortly before it starts. Not a storm warning, so keep the alerts on your phone on."))
        now = weather.town()
        self.sky.add(ui.setting_row("Your town", town, f"{now['name']}." if now else "Where this PC is, by the places it knows."))
        its = ui.combo(list(tunes.WHICH.items()), tunes.which(), self._music)
        self.sky.add(ui.setting_row("Music", its, tunes.CREDIT + "."))
        where = tunes.folder()
        self.sky.add(ui.setting_row("Your own music", ui.button("Choose a folder…", self._music_folder), (f"{where}. " if where else "") +
                                    "Everything in it and in its folders, in any order. It's only played, never copied or changed."))
        self.sky.show_all()

    def _try_rain(self):
        """On the TV itself, so this window goes."""
        self.d.response(Gtk.ResponseType.CANCEL)
        page = self.page
        GLib.timeout_add(500, lambda: (page.on and page.rain.sample(), False)[1])

    def _weathered(self):
        """You picked a town, or switched it off."""
        if self.open:
            self._weather()

    def _music(self, k):
        if k in ("mine", "both") and not tunes.folder():
            return self._music_folder(k)
        self.page.weather.want_music(k)

    def _music_folder(self, k="mine"):
        d = Gtk.FileChooserDialog(title="Music for the weather channel", transient_for=self.d, modal=True, action=Gtk.FileChooserAction.SELECT_FOLDER)
        d.add_button("Cancel", Gtk.ResponseType.CANCEL)
        ui.cls(d.add_button("Use it", Gtk.ResponseType.OK), "go")
        d.set_default_response(Gtk.ResponseType.OK)
        start = tunes.folder() or su.conf_get("music_dir", "") or os.path.join(su.HOME, "Music")
        if os.path.isdir(start):
            d.set_current_folder(start)
        ok, where = d.run() == Gtk.ResponseType.OK, d.get_filename()
        d.destroy()
        if not self.open:
            return
        if ok and where:
            su.conf_set("tv_weather_folder", where)
            self.page.weather.want_music(k if k == "both" or tunes.which() != "both" else "both")
        GLib.idle_add(lambda: (self._weathered(), False)[1])  # (the row that asked is in there)

    # ------------------------------------------------------------ live news
    def _live(self):
        page = self.page
        for w in self.live.get_children():
            w.destroy()
        page.live.number([c["id"] for c in tv.guide(page.lib)])  # (which one that is)
        self.live.add(ui.vbox(ui.label("Live news", "b"), ui.label(f"Real local news on channel {page.live.n}, as it's being broadcast. The stations are from New York, and they cover New Jersey and "
                                                                "Connecticut too. Live somewhere else? Put in an address of your own.", "dim", "small", wrap=True), gap=2))
        self.live.add(ui.setting_row("On the TV", ui.switch(livenews.on(), self._live_on), "It plays from the internet, 1 to 2 GB an hour. The station and whoever sends its video and ads see your "
                                     "IP address, like when you watch on their site."))
        if livenews.on():
            self.behind = ui.label("Your VPN is on now, and stations often refuse those. If they do, you get the headlines with news radio until you pause it.", "small", wrap=True)
            self.behind.set_no_show_all(True)
            self.live.add(self.behind)
            su.background(livenews.vpn, lambda on, w=self.behind: on is True and self.open and w.get_parent() and w.show())
            self.live.add(ui.setting_row("Watch", ui.combo(list(livenews.SHOWS.items()), livenews.show(), page.live.want_show), "Live video, or headlines with live news radio: about 40 MB an hour. "
                                         "On the TV: hold L1 or R1, press H, or it's in its menu."))
            self.live.add(ui.setting_row("Station", ui.combo(livenews.choices(), livenews.station(), page.live.want), "Is it off the air? Then you get the next one, and if none of them answers the "
                                         "headlines with news radio. Stations often refuse a VPN. L1 and R1 switch while you watch."))
            self.live.add(ui.setting_row("Radio", ui.combo([(k, x[0]) for k, x in livenews.RADIO.items()], livenews.radio()[0][0], page.live.want_radio), "What you hear with the headlines."))
            self.address = Gtk.Entry(text=su.conf_get("tv_live_own", ""), width_chars=26, placeholder_text="https://…/live.m3u8")
            self.address.connect("activate", lambda *_: self._live_own())
            self.live.add(ui.setting_row("Your own station", ui.hbox(self.address, ui.button("Use it", self._live_own), gap=8), "The address of a free live stream. Most end in .m3u8. Empty it to be without."))
            self.said = ui.label("", "small", wrap=True)
            self.said.set_no_show_all(True)
            self.live.add(self.said)
        self.live.add(ui.setting_row("ABC 7 New York", ui.button("Watch in your browser", self._abc), "Free too, around the clock, but it only plays in their own player."))
        if livenews.on():
            self._breaks()
        self.live.show_all()

    def _breaks(self):
        """We interrupt this program."""
        page = self.page
        self.live.add(ui.vbox(ui.label("We interrupt this program", "b"), ui.label("When something big happens, your show stops, counts down from 10 and goes to the live news. ○ stays with your show, "
                                                                                   "and later it brings you back to the second it stopped.", "dim", "small", wrap=True), gap=2))
        self.checks = {}
        for kind, title, about in (("weather", "Weather warnings", "From the National Weather Service, for within a few miles of your town. Tornadoes, flash floods and the like cut to the news, slower "
                                    "ones like river floods are a note. Each kind once a day, and at night only the worst cut in. Don't count on it for your safety: keep the alerts on your phone on."),
                                   ("news", "Big stories", "What at least 4 national newsrooms have at the same time, or 2 from around New York if it's serious. No more than 2 a day.")):
            self.live.add(ui.setting_row(title, ui.combo(list(tvbreak.HOW.items()), tvbreak.how(kind), lambda k, kind=kind: self._want_break(kind, k)), about))
            self.checks[kind] = ui.label("", "dim", "small", wrap=True)
            self.checks[kind].set_no_show_all(True)
            self.live.add(self.checks[kind])
        self._checked()
        tries = ui.button("Try it", self._try_break)
        tries.set_sensitive(page.on)
        self.live.add(ui.setting_row("See what it's like", tries, "It really goes to the news and back." + " Switch the TV on first." * (not page.on)))

    def _checked(self):
        """When it last looked, or why it can't. Never "nothing's wrong": it can't know that."""
        for kind, w in self.checks.items():
            ok, at, what = self.page.brk.checked.get(kind, (None, 0, ""))
            w.set_text("" if ok is None else f"Last checked at {tube.clock(at, weather.fahrenheit())}" + (f", for {what}." if what else ".") if ok else what)
            w.set_visible(ok is not None and tvbreak.how(kind) != "off")

    def _want_break(self, kind, k):
        tvbreak.want(kind, k)
        self.page.brk.next[kind] = 0
        self._checked()

    def _try_break(self):
        """On the TV itself, so this window goes."""
        self.d.response(Gtk.ResponseType.CANCEL)
        page = self.page
        GLib.timeout_add(700, lambda: (page.on and page.player and page.brk.sample(), False)[1])

    def _live_on(self, on):
        su.conf_set("tv_live", on)
        GLib.idle_add(lambda: (self.open and self._live(), False)[1])  # (the switch that asked is in there)

    def _live_own(self):
        text = self.address.get_text().strip()
        if text and not livenews.address(text):
            self.said.set_text("That doesn't look like the address of a stream. It starts with https://")
            return self.said.show()
        was = livenews.station()
        su.conf_set("tv_live_own", text)
        if text:
            self.page.live.want(livenews.OWN)
        elif was == livenews.OWN:
            self.page.live.want(livenews.station())
        GLib.idle_add(lambda: (self.open and self._live(), False)[1])

    def _abc(self):
        """In the browser, so the TV goes quiet."""
        if self.page.on and not self.page.paused:
            self.page.pause()
        su.background(lambda: su.run(["xdg-open", livenews.ABC], timeout=8), lambda _r: None)

    # ------------------------------------------------------------ channels
    def _channels(self, lib):
        self.lib = lib
        self.rows = {}
        for w in self.lists.get_children():
            w.destroy()
        some = tv.choices(lib) if lib else {"own": [], "net": [], "show": []}
        self.order, self.spots = ui.vbox(gap=6), {}
        self.back = ui.button("Put them all back", self._put_back)
        self.back.set_halign(Gtk.Align.START)
        self.moving = ui.hideable(ui.vbox(ui.vbox(ui.label("Your lineup", "b"), ui.label("The order they're in on the TV and in the guide. Move one and it trades numbers "
                                  "with the one next to it. What's on it moves along. Change… is for what's on it.", "dim", "small", wrap=True), gap=2), self.order, self.back, gap=10))
        self.lists.add(self.moving)
        self._lineup()
        if some["own"] or some["show"]:
            self._made()
        if some["own"]:
            self.lists.add(ui.vbox(ui.label("Which ones there are", "b"), ui.label("Off doesn't delete anything.", "dim", "small", wrap=True), gap=2))
        if not some["own"] and not some["show"]:
            self.lists.add(ui.label("They're made of the shows and movies in your Kodi library, and there's nothing in it yet.", "dim", "small", wrap=True))
        into = self.lists
        for kind, title, more in (("own", "", ""), ("net", "By network", "Everything of yours that was on it, dramas too."),
                                  ("show", "One show, all day", "In order, and round again.")):
            if title and some["show"]:
                if kind == "net" and not some["net"]:
                    more = "Kodi doesn't know who aired your shows. It looks that up when you refresh a show there."
                if kind == "show" and len(some[kind]) > MANY:  # (a long list: only if you want it)
                    fold = Gtk.Expander(label=f"{title} ({len(some[kind])} to pick from)")
                    into = ui.vbox(gap=14)
                    into.set_margin_top(12)
                    fold.add(into)
                    self.lists.add(fold)
                    into.add(ui.label(more, "dim", "small", wrap=True))
                else:
                    into.add(ui.vbox(ui.label(title, "b"), ui.label(more, "dim", "small", wrap=True), gap=2))
            if kind == "show" and len(some["show"]) > MANY:
                find = Gtk.SearchEntry(placeholder_text="Find a show")
                find.aside = True  # (the controller doesn't start in it)
                find.connect("search-changed", lambda w: self._find(w.get_text()))
                into.add(find)
            for k, name, what, n in some[kind]:
                into.add(self._row(kind, k, name, what, n))
        self.lists.show_all()
        self.whens.set_sensitive(bool(lib))
        if self.when and lib:
            self.when = False
            GLib.idle_add(lambda: (self.open and self._whens(), False)[1])
        if self.make and lib:
            self.make = False
            GLib.idle_add(lambda: (self.open and self._edit(), False)[1])

    def _whens(self):
        tvwhen.Whens(self.d, self.lib, self.news.set_active, self.page.look_today).run()

    def _made(self):
        """The channels you made."""
        self.lists.add(ui.vbox(ui.label("Your own channels", "b"), ui.label("You say what's on them: by genre, year, length, who it's for and more, or by things only you "
                                                                               "know, like a mood.", "dim", "small", wrap=True), gap=2))
        on = {n for n, *_x in tv.channels(self.lib)}
        for ch in tvmine.made():
            what = " · ".join(tvmine.said(r) for r in ch["rules"]) or "No rules yet"
            n = f"Channel {tv.place(ch['id'])}" if ch["id"] in on else "Nothing you have fits, so it's off"
            self.lists.add(ui.setting_row(ch["name"], ui.button("Change…", lambda ch=ch: self._edit(ch)), f"{n}. {what}"))
        self.trouble = ui.hideable(ui.label("", "small", wrap=True))
        self.lists.add(ui.hbox(ui.button("Make a channel…", self._edit), ui.button("Your own variables…", self._variables)))
        self.lists.add(self.trouble)

    def _edit(self, ch=None):
        n = tvchannel.Channel(self.d, self.lib, ch).run()
        if n is not None:
            self._channels(self.lib)
        if n == -1:
            self.trouble.set_text(NO_ROOM)
            self.trouble.show()

    def _variables(self):
        tvchannel.Variables(self.d, self.lib).run()
        self._channels(self.lib)

    def _row(self, kind, k, name, what, n):
        said = lambda n, what: f"{what} · channel {n}" if n else what  # noqa: E731
        sw = Gtk.Switch(active=n is not None)
        ui.describe(sw, name, what)
        row = ui.setting_row(name, sw, said(n, what))
        small = row.get_children()[0].get_children()[1]

        def flip(*_):
            on = sw.get_active()
            if on == sw.was:
                return
            n = tv.choose(self.lib, kind, k, on)
            sw.was = n is not None
            if on and n is None:
                sw.set_active(False)
            self._lineup()
            if on and n is None:
                small.set_text(NO_ROOM)
        sw.was = n is not None
        sw.connect("notify::active", flip)
        self.rows[kind, k] = row, sw, lambda n, what: small.set_text(said(n, what))
        return row

    # their order
    def _lineup(self):
        """Every channel that's on, with ▲ and ▼, and what's on it."""
        for w in self.order.get_children():
            w.destroy()
        on = tv.lineup(self.lib) if self.lib else []
        self.spots = {}
        for n, name in on:
            number, up, down = ui.label("", "b", x=1), Gtk.Button(label="▲"), Gtk.Button(label="▼")
            number.set_width_chars(3)
            change = ui.describe(Gtk.Button(label="Change…"), f"Change what's on {name}")
            row = ui.hbox(number, ui.label(name), change, up, down, gap=10)
            change.connect("clicked", self._inside, row)
            row.set_child_packing(row.get_children()[1], True, True, 0, Gtk.PackType.START)
            for b, way in ((up, -1), (down, 1)):
                b.connect("clicked", self._move, row, way)
            row.parts = name, number, up, down
            self.spots[n] = row
            self.order.add(row)
        self.order.show_all()
        self.moving.set_visible(bool(on))
        self._numbers()

    def _numbers(self):
        """The numbers and which way each can go. The rows stay what they are, so you can keep pressing the same button."""
        some = sorted(self.spots)
        for i, n in enumerate(some):
            row = self.spots[n]
            name, number, up, down = row.parts
            self.order.reorder_child(row, i)
            number.set_text(str(n))
            for b, can, other, said in ((up, i > 0, down, "up"), (down, i < len(some) - 1, up, "down")):
                ui.describe(b, f"Move {name} {said}", f"Channel {n}")
                if not can and b.is_focus():  # at the end: the other button, or you'd be nowhere
                    other.set_sensitive(True)
                    other.grab_focus()
                b.set_sensitive(can)
        self.back.set_visible(bool(tv.picks()["places"]))
        for kind, all_ in tv.choices(self.lib).items() if self.lib else ():
            for k, _name, what, n in all_:
                if (kind, k) in self.rows:
                    self.rows[kind, k][2](n, what)

    def _inside(self, _b, row):
        """What's on that channel. One you made has its rules."""
        n, name = tv.ours(next(n for n, r in self.spots.items() if r is row)), row.parts[0]
        ch = next((ch for ch in tvmine.made() if ch["id"] == n), None)
        if ch:
            self._edit(ch)
        elif tvinside.Inside(self.d, self.lib, n, name).run():
            self._numbers()
            ui.announce(self.d, f"{name} is changed")

    def _move(self, _b, row, way):
        n = next(n for n, r in self.spots.items() if r is row)
        now = tv.move(self.lib, n, way)
        if now:
            self.spots = {now.get(k, k): r for k, r in self.spots.items()}
            self._numbers()
            self.page.renumbered(now)
            ui.announce(self.d, f"{row.parts[0]} is channel {now[n]}")

    def _put_back(self):
        self.page.renumbered(tv.put_back())
        self._lineup()

    def _find(self, text):
        want = tv.key(text)
        for (kind, k), (row, *_rest) in self.rows.items():
            if kind == "show":
                row.set_visible(want in k)

    # ------------------------------------------------------------ sound

    def _tracks(self):
        """The sound tracks of what's on, if there's something to pick, and its subtitles."""
        p = self.page.player
        self._sub_list()
        some = mpvlib.heard_as(p.tracks) if p and self.page.mode == "video" else []
        self.row.set_visible(len(some) > 1)
        if self.now:
            self.now.destroy()
            self.now = None
        if len(some) > 1:
            file = p.path

            def pick(k):
                if p is self.page.player and p.path == file:  # (or the next one started already)
                    self.page.hear(int(k))
            self.now = ui.combo([(str(n), name) for n, name in some], str(p.track), pick)
            self.holder.add(self.now)
            self.now.show()

    def _speak(self, k):
        self.page.speak("" if k == AS_IS else k)
        self._tracks()

    def run(self):
        self.page.changed = lambda: self.open and self._tracks()  # (the next one started)
        self.d.run()
        self.open, self.page.changed = False, None
        self.d.destroy()
