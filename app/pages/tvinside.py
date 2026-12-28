"""What's on a TV channel that's there by itself (Cartoons, Movies, a network, one show all day): tick what belongs on it, down to the seasons. What you
change is kept as a change (tvmine.altered()), so what you add to your library still finds its way."""
from gi.repository import Gtk

import kodi
import tv
import tvmine
import ui
from pages import tvchannel

LINES = 60    # so many titles at once, and as many more when you ask
ACROSS = 4    # seasons next to each other


class Inside:
    """run() returns True if you saved it."""

    def __init__(self, parent, lib, n, name):
        """n: our number (tv.ours())."""
        self.lib, self.n, self.called = lib, n, name
        shows, movies = tv.everything(lib)
        self.units = {}  # {what we know it by: [(show, its episodes) or a movie]}. (Two with the same name go together)
        for u in shows + movies:
            self.units.setdefault(tvmine.known_as(tvmine.title_of(u)), []).append(u)
        usual = tv.by_itself(lib, n)
        self.fits = {tvmine.known_as(tvmine.title_of(u)) for u in usual}
        self.was = tv.picks()["changed"].get(tv.which(n, name), {})
        self.one = tv.which(n, name).startswith("show:")
        self.many, self.open = LINES, {k for k in self.fits if self.one}  # open: the shows with their seasons in sight
        self.d, area = d, area = tvchannel._dialog(parent, f"What's on {name}")
        d.add_button("Cancel", Gtk.ResponseType.CANCEL)
        self.ok = ui.cls(d.add_button("Save", Gtk.ResponseType.OK), "go")
        area.add(ui.label("Tick what belongs on it. Nothing gets deleted, and the other channels stay as they are.", "dim", "small", wrap=True))
        self.auto = ui.switch(not self.was.get("fixed"))
        if not self.one:
            area.add(ui.setting_row("New ones get on by themselves", self.auto, f"Get something new that fits {name}, and it's on here too. Off: only what you tick."))
        self.said = ui.label("", wrap=True)
        area.add(self.said)
        self.back = ui.button("Back to how it was", self._back, tip="What's on it if you change nothing")
        self.none = ui.button("Untick everything", self._none, tip="To start from nothing")
        area.add(ui.hbox(self.back, self.none))
        self.find = Gtk.SearchEntry(placeholder_text="Find a show or movie")
        self.find.aside = True  # (the controller doesn't start in it)
        self.find.connect("search-changed", lambda *_: self._list())
        area.add(self.find)
        self.list_ = ui.vbox(gap=6)
        area.add(self.list_)
        self._take(self.was)
        d.show_all()
        d.start_at = next((w.box for w in self.list_.get_children() if hasattr(w, "box")), self.none)

    def _take(self, ch):
        """Tick what's on it with this change."""
        want = (set() if ch.get("fixed") else self.fits) | set(ch.get("add", ()))
        self.on = (want - set(ch.get("drop", ()))) & self.units.keys()
        self.off = {k: set(v) for k, v in ch.get("seasons", {}).items() if k in self.units}  # {show: its seasons that stay off}
        self._list()

    def _back(self):
        self.auto.set_active(True)
        self._take({})

    def _none(self):
        self.on, self.off = set(), {}
        self._list()

    # ------------------------------------------------------------ the list
    def _seasons(self, k):
        return sorted({e["season"] for u in self.units[k] if not isinstance(u, dict) for e in u[1]})

    def _list(self):
        """The titles, those that are on it first. They stay where they are while you tick."""
        want = tvmine.key(self.find.get_text())
        first = lambda k: tvmine.title_of(self.units[k][0])  # noqa: E731
        some = sorted((k for k in self.units if want in tvmine.key(tvmine.name_of(first(k)))), key=lambda k: (k not in self.on, first(k)["kind"] != "show", kodi.sort_name(first(k)["title"])))
        self.many = LINES
        self.order = some
        self._fill()

    def _fill(self):
        for w in self.list_.get_children():
            w.destroy()
        if not self.order:
            self.list_.add(ui.label("Nothing you have is called that.", "dim", "small"))
        for k in self.order[:self.many]:
            self.list_.add(self._line(k))
        more = len(self.order) - self.many
        if more > 0:
            self.list_.add(ui.hbox(ui.button(f"Show {min(more, LINES)} more", self._more), ui.label(f"{more} not shown", "dim", "small")))
        self.list_.show_all()
        self._count()

    def _more(self):
        at, self.many = self.many, self.many + LINES
        self._fill()
        self.list_.get_children()[at].box.grab_focus()

    def _line(self, k):
        t, all_ = tvmine.title_of(self.units[k][0]), self._seasons(k)
        line = ui.vbox(gap=6)
        line.box = Gtk.CheckButton(label=tvmine.name_of(t), active=k in self.on)
        line.box.get_child().set_ellipsize(3)
        row = ui.hbox(line.box, expand_first=True)
        line.add(row)
        line.which = grid = None
        if len(all_) > 1:
            grid = Gtk.Grid(column_spacing=18, row_spacing=4, margin_start=28)
            line.ticks = {}
            for i, s in enumerate(all_):
                line.ticks[s] = b = Gtk.CheckButton(label=f"Season {s}", active=s not in self.off.get(k, ()))
                ui.describe(b, f"{t['title']}, season {s}")
                b.connect("toggled", self._season, k, s, line)
                grid.attach(b, i % ACROSS, i // ACROSS, 1, 1)
            grid = ui.hideable(grid)
            line.add(grid)
            line.which = ui.button("", lambda: self._unfold(k, grid), tip="Which seasons are on")
            row.add(line.which)
            self._called(k, line)
            line.which.set_sensitive(k in self.on)
            grid.set_visible(k in self.open and k in self.on)
        line.box.connect("toggled", self._tick, k, line, grid)
        return line

    def _called(self, k, line):
        all_ = self._seasons(k)
        on = len(all_) - len(self.off.get(k, set()) & set(all_))
        line.which.set_label(f"All {on} seasons" if on == len(all_) else f"{on} of {len(all_)} seasons")

    def _unfold(self, k, grid):
        self.open ^= {k}
        grid.set_visible(k in self.open)

    def _tick(self, b, k, line, grid):
        if b.get_active():
            self.on.add(k)
            if line.which and set(self._seasons(k)) <= self.off.get(k, set()):  # (you took them all off: then it means all of them again)
                self.off.pop(k)
                for tick in line.ticks.values():
                    tick.set_active(True)
        else:
            self.on.discard(k)
        if line.which:
            line.which.set_sensitive(k in self.on)
            grid.set_visible(k in self.open and k in self.on)
            self._called(k, line)
        self._count()

    def _season(self, b, k, s, line):
        off = self.off.setdefault(k, set())
        (off.discard if b.get_active() else off.add)(s)
        if not off:
            self.off.pop(k)
        self._called(k, line)
        if k in self.on and set(self._seasons(k)) <= off:  # nothing of it is left
            line.box.set_active(False)
            line.box.grab_focus()
        self._count()

    # ------------------------------------------------------------ what that makes
    def change(self):
        """What to keep. {}: it's how it was."""
        return tvmine.change_of(self.was, self.fits, self.on, self.off, not self.one and not self.auto.get_active(), self.lib)

    def _count(self):
        some = tvmine.altered(tv.by_itself(self.lib, self.n), self.change(), *tv.everything(self.lib))
        episodes = sum(len(u[1]) for u in some if not isinstance(u, dict))
        self.said.set_text(f"On it now: {tv.many(some)}{f' ({episodes} episode' + 's' * (episodes != 1) + ')' if episodes else ''}." if some else
                           "Tick at least one. (To get rid of a channel, switch it off in TV setup)")
        self.ok.set_sensitive(bool(some))
        self.none.set_sensitive(bool(self.on))
        self.back.set_sensitive(self.on != self.fits or bool(self.off) or not self.auto.get_active())

    def run(self):
        r = self.d.run()
        change = self.change()
        self.d.destroy()
        if r != Gtk.ResponseType.OK or change == self.was:
            return False
        tv.change(self.n, self.called, change)
        return True
