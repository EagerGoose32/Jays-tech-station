"""The "Town or ZIP" box over a map. What you type goes to OpenStreetMap once, when you press Enter: never as you type."""
from gi.repository import Gtk

import privacy
import sysutil as su
import ui
import weather


class TownFind(Gtk.SearchEntry):
    def __init__(self, view, hint):
        """view = the map to move. hint() = the small line to show there once it has moved, if any."""
        super().__init__(placeholder_text="Go to a town or ZIP", width_chars=22)
        self.view, self.hint, self.asked = view, hint, 0
        self.set_tooltip_text("Press Enter to search. Sends what you typed to OpenStreetMap, once")
        self.connect("activate", lambda *_: self.look())
        self.list = ui.vbox(gap=4)
        self.list.set_border_width(10)
        self.pop = Gtk.Popover(relative_to=self, position=Gtk.PositionType.BOTTOM)
        self.pop.add(self.list)

    def look(self):
        text = self.get_text().strip()
        if not text:
            return
        self.asked += 1
        mine = self.asked
        self._show(ui.label("Looking…", "dim"))
        su.background(lambda: weather.find_town(text), lambda r: self._found(r) if mine == self.asked else None)

    def _show(self, *widgets):
        for c in self.list.get_children():
            c.destroy()
        for w in widgets:
            self.list.pack_start(w, False, False, 0)
        self.list.show_all()
        self.pop.popup()

    def _found(self, res):
        if isinstance(res, privacy.Blocked):
            return self._show(ui.label(f"{res}.", wrap=True))
        if isinstance(res, Exception):
            print("town:", repr(res))
            return self._show(ui.label("Couldn't look that up. Are you online?"))
        if not res:
            return self._show(ui.label("Nothing by that name. Try adding the state."))
        if len(res) == 1:
            return self.go(res[0])
        rows = []
        for t in res:
            b = ui.button(t["full"], lambda t=t: self.go(t))
            b.get_child().set_line_wrap(True)
            b.get_child().set_xalign(0)
            b.get_child().set_max_width_chars(56)
            rows.append(b)
        self._show(ui.label("Which one?", "b"), *rows)

    def go(self, t):
        self.pop.popdown()
        self.view.show_box(t["lat"], t["lon"], t.get("box"))
        if not self.view.ask:  # don't cover "Click where you are"
            self.view.say(t["name"], self.hint(), 6)
