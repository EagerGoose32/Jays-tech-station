"""TV setup: which language you hear, and the sound of what's on now. Kept as you change it."""
from gi.repository import Gtk

import mpvlib
import sysutil as su
import tv
import ui

AS_IS = "file"  # (a dropdown needs a name for "whatever the file says")


class TvSetup:
    def __init__(self, parent, page):
        self.page = page
        d = self.d = Gtk.Dialog(title="TV setup", transient_for=parent, modal=True, resizable=False)
        d.add_button("Close", Gtk.ResponseType.CANCEL)
        area = d.get_content_area()
        area.set_border_width(18)
        area.set_spacing(14)
        area.add(ui.label("Sound", "h"))
        langs = [(k, name) for k, (name, _codes, _called) in mpvlib.LANGUAGES.items()] + [(AS_IS, "Whatever the file says")]
        self.speak = ui.combo(langs, su.conf_get("tv_audio", tv.SPEAK) or AS_IS, self._speak)
        area.add(ui.setting_row("Language", self.speak, "If a movie or episode has it. If it doesn't, you get the original. English also gets you English subtitles then, "
                                "if there are any."))
        self.now, self.holder = None, Gtk.Box()
        self.row = ui.hideable(ui.setting_row("What's on now", self.holder, "Still the wrong language? Then its tracks are mixed up. Pick another, and it's kept for this file."))
        area.add(self.row)
        self.subs = ui.switch(page.cc, page.want_subs)
        area.add(ui.setting_row("Subtitles", self.subs, "English ones, on everything that has them."))
        d.show_all()
        self._tracks()

    def _tracks(self):
        """The sound tracks of what's on, if there's something to pick."""
        p = self.page.player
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
        self.d.run()
        self.d.destroy()
