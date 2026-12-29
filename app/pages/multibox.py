"""Which devices your headphones are connected to, on their card on Home: press one to connect it, or to let it go. For
headphones that hold on to more than one at once (multipoint) and whose driver says which."""
from gi.repository import GLib, Gtk, Pango

import ui
from headphones import multi
from headphones.base import Trouble
from headphones.quick import DEVICES
from pages.headphones import sure, sure_swap

MOST = 6  # that many get a button. The rest are on the Headphones page


def pick(devs, most=MOST):
    """The ones that get a button: this PC first, then in the headphones' own order. What's connected is always there."""
    first = sorted(devs, key=lambda d: (not d["here"], not d["on"], d["place"]))[:max(most, sum(d["on"] for d in devs))]
    return sorted(first, key=lambda d: (not d["here"], d["place"]))


class MultiBox:
    def __init__(self, app, quick, moved):
        self.app, self.quick, self.moved = app, quick, moved
        self.chips, self.names, self.doing, self._quiet = [], None, ("", ""), False
        self.title = ui.label("", "dim", "small")
        self.flow = ui.Flow(gap=6, row_gap=6)
        self.title.set_valign(Gtk.Align.CENTER)
        self.widget = Gtk.Box(spacing=12)
        self.widget.pack_start(self.title, False, False, 0)
        self.widget.pack_start(self.flow, True, True, 0)
        ui.hideable(self.widget)

    def show(self):
        s = self.quick.state
        devs = s.get(DEVICES, ())
        there = len(devs) > 1 and s.get("devices_max", 2) > 1  # only this PC: nothing to choose from
        if there:
            self._draw(devs, s.get("devices_max", 2))
        if there != self.widget.get_visible():
            self.widget.set_visible(there)
            self.moved()

    def _draw(self, devs, most):
        text = f"{'Dual connection' if most == 2 else 'Connections'} · {sum(d['on'] for d in devs)} of {most} in use"
        if self.title.get_text() != text:
            self.title.set_text(text)
        show = pick(devs)
        names = [(d["name"], d["here"]) for d in show] + [len(devs) - len(show)]
        if names != self.names:
            self._make(names)
        busy = self.quick.busy == DEVICES or DEVICES in self.quick.want
        self._quiet = True
        for b, d in zip(self.chips, show):
            b.device = d
            name = "This PC" if d["here"] else d["name"]
            word = f"{self.doing[1]} {name}…" if busy and d["name"] == self.doing[0] else ("✓ " if d["on"] else "") + name
            if b.get_label() != word:
                b.set_label(word)
                ui.describe(b, word.removeprefix("✓ "), "One of the devices your headphones know")
                b.get_child().set_ellipsize(Pango.EllipsizeMode.END)
                b.get_child().set_max_width_chars(30)
                b.set_tooltip_text(f"{d['name']}. Disconnect is in the ⋮ menu" if d["here"] else
                                   f"Press to disconnect {d['name']}" if d["on"] else f"Press to connect {d['name']}")
            b.set_active(d["on"])
            b.set_sensitive(not busy and not d["here"])
        self._quiet = False

    def _make(self, names):
        """New buttons, only when other devices are in the list. Whatever had the controller's ring keeps it, if it's still there."""
        had = next((n for b, n in zip(self.chips, self.names or ()) if b.is_focus()), None)
        self.flow.clear()
        self.names, self.chips = names, []
        for n in names[:-1]:
            b = ui.cls(Gtk.ToggleButton(label=""), "chip")
            if n[1]:
                ui.cls(b, "here")
            b.connect("toggled", self._pressed)
            self.chips.append(b)
            self.flow.put(b)
        if names[-1]:
            self.flow.put(ui.button(f"{names[-1]} more", lambda: self.app.open_page("headphones"), "chip"))
        self.flow.show_all()
        if had in names[:-1]:
            self.chips[names.index(had)].grab_focus()
        self.moved()

    # ------------------------------------------------------------ pressing one
    def _pressed(self, b):
        if self._quiet:
            return
        d = b.device
        self._quiet = True
        b.set_active(d["on"])  # it changes once the headphones say so
        self._quiet = False
        if self.quick.busy == DEVICES or DEVICES in self.quick.want:
            return
        s, win = self.quick.state, self.app.win
        if d["on"]:
            if sure(win, d, s):
                self._do(d, "Disconnecting", lambda drv: multi.drop(drv, d))
            return
        old = multi.in_the_way(s)
        if old is None:
            self._do(d, "Connecting", lambda drv: multi.connect(drv, d))
        elif not old:
            self.app.say("Every connection is in use. Disconnect one first.")
        elif sure_swap(win, old[0], d, s):
            self._do(d, "Connecting", lambda drv: multi.swap(drv, old[0], d))

    def _do(self, d, word, work):
        def job(drv):  # (in the background)
            r = work(drv)
            if not r.ok:
                raise Trouble(r.text)
            GLib.idle_add(self.app.say, r.text)
            return r.state
        self.doing = d["name"], word
        self.quick.change(DEVICES, job)
        self.show()
