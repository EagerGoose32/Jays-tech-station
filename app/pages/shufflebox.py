"""The shuffle options: which songs, how many, and what comes up more often. Kept as you change them."""
from gi.repository import Gtk

import fooyin
import mix
import players
import ratings
import sysutil as su
import ui


class ShuffleOptions:
    def __init__(self, parent):
        d = self.d = Gtk.Dialog(title="Shuffle options", transient_for=parent, modal=True, resizable=False)
        d.add_button("Close", Gtk.ResponseType.CANCEL)
        ui.cls(d.add_button("Shuffle these", Gtk.ResponseType.OK), "go")
        now = mix.options()

        def keep(name, kind=lambda v: v):
            return lambda v: mix.choose(**{name: kind(v)})
        self.source = ui.combo(mix.FROM, now["from"], lambda v: (mix.choose(**{"from": v}), self._fit()))
        self.stars = ui.spin(now["stars"], 1, ratings.STARS, 1, keep("stars", int))
        self.count = ui.spin(now["count"], mix.FEWEST, mix.MOST, 5, keep("count", int))
        self.favor, self.skip, self.spread = (ui.switch(now[k], keep(k)) for k in ("favor", "skip", "spread"))
        area = d.get_content_area()
        area.set_border_width(18)
        area.set_spacing(14)
        area.add(ui.label("Shuffle your way", "h"))
        self.least = ui.hideable(ui.setting_row("At least this many stars", self.stars))
        self.often = ui.hideable(ui.setting_row("Favorites more often", self.favor, "Songs with a heart or more stars come up more."))
        self.never = ui.hideable(ui.setting_row("Leave out one-star songs", self.skip, "Unless they have a heart."))
        for row in (ui.setting_row("Shuffle", self.source), self.least, ui.setting_row("How many songs", self.count, "Albums are never cut "
                    "short, so whole albums can be a few more."), self.often, self.never,
                    ui.setting_row("Mix up the artists", self.spread, "Not the same one twice in a row. Goes by the folders in your music folder.")):
            area.add(row)
        if fooyin.able():
            kinds = (("tracks", "By song"), ("albums", "By album"), ("random", "Random"))
            area.add(Gtk.Separator())
            area.add(ui.setting_row("The shuffle button in Fooyin", ui.combo(kinds, players.kind(), self._kind), "Random picks any song every time, "
                                    "so one can come back soon."))
        note = ui.label("“Shuffle these” puts a new list on in your music player. The hearts and stars only count for songs that are files on this "
                        "PC. The shuffle button next to the song is your player's own: it mixes what's on now.", "dim", "small", wrap=True)
        note.set_max_width_chars(58)
        area.add(note)
        d.show_all()
        self._fit()

    @staticmethod
    def _kind(kind):
        su.conf_set("shuffle_kind", kind)
        su.background(lambda: fooyin.switch_kind(kind))

    def _fit(self):
        """Only the rows that do something for what you picked."""
        what = self.source.get_active_id()
        self.least.set_visible(what == "stars")
        self.often.set_visible(what != "albums")
        self.never.set_visible(what in ("all", "loved"))

    def run(self):
        """True: shuffle now."""
        r = self.d.run()
        self.d.destroy()
        return r == Gtk.ResponseType.OK
