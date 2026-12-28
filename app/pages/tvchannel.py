"""Making a TV channel of your own: its name, its rules, and what that puts on it. And your own variables: what they're called, what they can be, and
which shows and movies are what. What the rules mean is in tvmine.py."""
from gi.repository import GLib, Gtk

import kodi
import tv
import tvmine
import ui

LINES = 60      # so many titles in the list of a variable at once. (Search finds the rest)
NEW = "\n"      # (a dropdown needs a name for it, and nobody can call a variable that)
WAIT = 350      # ms after you changed something before we count what fits
USUAL = {"year": 2000, "long": 30, "fans": 7, "days": 30, "season": 1}  # what a number starts at
UPTO = {"year": (1900, 2100, 1), "long": (1, 600, 1), "fans": (0, 10, 0.5), "days": (0, 5000, 1), "season": (0, 100, 1)}
FROM = (("Old horror", [["genre", "is", "horror"], ["year", "most", 1989]]), ("Short ones", [["kind", "is", "Show"], ["long", "most", 15]]),
        ("Not watched yet", [["seen", "is", "Not yet"]]), ("New on your drive", [["days", "most", 30]]))


def _dialog(parent, title, high=0.72):
    d = Gtk.Dialog(title=title, transient_for=parent, modal=True, resizable=False)
    d.get_content_area().set_border_width(18)
    d.get_content_area().set_spacing(12)
    area = ui.vbox(gap=14)
    area.set_margin_end(16)
    scroll = ui.scrolled(area)
    room = parent.get_allocated_height() if parent else 700
    scroll.set_size_request(ui.px(640), max(330, min(ui.px(600), int(room * high))))
    d.get_content_area().pack_start(scroll, True, True, 0)
    return d, area


def _more(area, title, what):
    area.add(ui.vbox(ui.label(title, "b"), ui.label(what, "dim", "small", wrap=True), gap=2))


class Channel:
    """run() returns its number, 0 if it's gone, or None if nothing changed."""

    def __init__(self, parent, lib, ch=None):
        self.lib, self.ch, self.taken = lib, ch, {n for n, *_x in tv.channels(lib)}
        self.d, area = d, area = _dialog(parent, "Your channel" if ch else "A new channel")
        if ch:
            d.add_button("Delete it", Gtk.ResponseType.REJECT)
        d.add_button("Cancel", Gtk.ResponseType.CANCEL)
        self.ok = ui.cls(d.add_button("Save", Gtk.ResponseType.OK), "go")
        self.name = Gtk.Entry(text=ch["name"] if ch else "", max_length=30, width_chars=24)
        self.name.connect("changed", lambda *_: self._soon())
        area.add(ui.setting_row("Name", self.name, "Leave it empty and it's named after its rules."))
        _more(area, "What's on it", "Everything here has to fit. If two lines say what the same thing is, either will do: Genre is horror, and Genre is mystery.")
        self.lines, self.rules = ui.vbox(gap=8), []
        area.add(self.lines)
        self.add = ui.button("Add a rule", lambda: self._line(["genre", tvmine.IS, ""], True))
        area.add(ui.hbox(self.add, ui.button("Your own variables…", self._variables, tip="Things Kodi doesn't know, like a mood, or who you watch it with")))
        self.start = ui.hideable(ui.vbox(ui.label("Or start with one of these", "dim", "small"), ui.hbox(*(ui.button(name, lambda r=rules: self._fill(r)) for name, rules in FROM))))
        area.add(self.start)
        self.order = ui.combo([(k or "habits", name) for k, name in tvmine.ORDERS.items()], (ch or {}).get("order") or "habits")
        area.add(ui.setting_row("When", self.order, "The first one is like a real channel: horror at 10, every night, and shows go on with their next episode."))
        self.said = ui.label("", wrap=True)
        area.add(self.said)
        self._timer = 0
        self._fill(ch["rules"] if ch else [])
        d.show_all()
        d.start_at = self.lines.get_children()[0].get_children()[0]

    # ------------------------------------------------------------ the rules
    def _fill(self, rules):
        for w in self.lines.get_children():
            w.destroy()
        self.rules = []
        for r in rules or [["genre", tvmine.IS, ""]]:
            self._line(r)
        self._soon(0)

    def _line(self, rule, focus=False):
        rule = list(rule)
        all_ = tvmine.variables()
        some = [(k, name) for k, (name, _ops) in tvmine.BASIC.items() if tvmine.values(k, self.lib, all_) != []]
        some += [(tvmine.OWN + n, f"★ {n}") for n in all_]
        if rule[0] not in dict(some):
            some.append((rule[0], tvmine.BASIC.get(rule[0], (rule[0].removeprefix(tvmine.OWN),))[0]))
        var, rest = ui.combo(some, rule[0], lambda k: k != rule[0] and self._other(rule, rest, k)), ui.hbox()
        ui.describe(var, "What the rule is about")
        off = ui.button("✕", lambda: self._drop(rule, row), tip="Take this rule out")
        row = ui.hbox(var, rest, off)
        row.set_child_packing(rest, True, True, 0, Gtk.PackType.START)
        self.rules.append(rule)
        self.lines.add(row)
        self._parts(rule, rest)
        row.show_all()
        if focus:
            var.grab_focus()
            self._soon()

    def _drop(self, rule, row):
        self.rules = [r for r in self.rules if r is not rule]
        row.destroy()
        self.add.grab_focus()
        self._soon()

    def _other(self, rule, rest, var):
        rule[:] = [var, tvmine.ops(var)[0], ""]
        self._parts(rule, rest)
        self._soon()

    def _parts(self, rule, rest):
        """The rest of the line: how, and what."""
        for w in rest.get_children():
            w.destroy()
        var, op, want = rule
        can = tvmine.ops(var)
        if not can:
            return rest.add(ui.label("isn't there any more", "dim"))
        if op not in can:
            op = rule[1] = can[0]

        def put(i, v):
            rule[i] = v
            self._soon()

        def how(k):
            number = lambda o: o in (tvmine.LEAST, tvmine.MOST)  # noqa: E731
            other = number(k) != number(rule[1])
            put(1, k)
            if other:
                GLib.idle_add(lambda: (self._parts(rule, rest), False)[1])
        what = ui.combo([(o, tvmine.OPS[o]) for o in can], op, how)
        ui.describe(what, "How")
        rest.add(what)
        some = tvmine.values(var, self.lib)
        if some is None and can == tvmine.NUMBER:
            low, high, step = UPTO[var]
            at = tvmine._number(want)
            value = ui.spin(USUAL[var] if at is None else at, low, high, step, lambda v: put(2, v), digits=int(step < 1))
            rule[2] = value.get_value()
        elif some is None:
            value = Gtk.Entry(text=str(want), width_chars=18)
            value.connect("changed", lambda w: put(2, w.get_text()))
        else:
            now = next((v for v in some if tvmine.key(v) == tvmine.key(want)), None)
            if now is None and want:
                some = [*some, want]  # (something your library doesn't have now)
                now = want
            now = now or some[0]
            rule[2] = now
            value = ui.combo([(v, v if len(v) < 34 else v[:32] + "…") for v in some], now, lambda k: put(2, k))
        ui.describe(value, "What")
        rest.pack_start(value, True, True, 0)
        rest.show_all()

    # ------------------------------------------------------------ what that puts on it
    def _soon(self, wait=WAIT):
        if self._timer:
            GLib.source_remove(self._timer)
        self._timer = GLib.timeout_add(wait, self._count)

    def _called(self):
        name = " ".join(self.name.get_text().split())
        if name:
            return name
        some = [str(int(w) if isinstance(w, float) and w == int(w) else w) for _v, _op, w in tvmine.whole(self.rules)]
        name = ", ".join(some) or "My channel"
        return (name[:1].upper() + name[1:])[:30]

    def _count(self):
        self._timer = 0
        shows, movies = tv.try_out(self.lib, self.rules)
        episodes = sum(len(eps) for _s, eps in shows)
        many = " and ".join(f"{n} {one}{'s' * (n != 1)}{more}" for n, one, more in ((len(shows), "show", f" ({episodes} episode{'s' * (episodes != 1)})"), (len(movies), "movie", "")) if n)
        names = [s["title"] for s, _eps in shows] + [m["title"] for m in movies]
        some = ", ".join(names[:6]) + (f" and {len(names) - 6} more" if len(names) > 6 else "")
        self.said.set_text(f"On “{self._called()}”: {many}. {some}" if many else "Nothing you have fits all of that. Change or take out a rule.")
        self.name.set_placeholder_text(self._called())
        self.ok.set_sensitive(bool(many))
        self.start.set_visible(not self.ch and len(self.rules) < 2)
        return False

    def _variables(self):
        Variables(self.d, self.lib).run()
        rules = [list(r) for r in self.rules]
        self._fill([r for r in rules if tvmine.ops(r[0])])

    def run(self):
        r, out = self.d.run(), None
        if r == Gtk.ResponseType.REJECT:
            if ui.confirm(self.d, f"Delete {self.ch['name']}?", "Only the channel. Your shows and movies stay where they are.", ok="Delete it", danger=True):
                tvmine.remove(self.ch["id"])
                out = 0
        elif r == Gtk.ResponseType.OK:
            order = self.order.get_active_id()
            out = tvmine.save({"id": self.ch["id"] if self.ch else None, "name": self._called(), "rules": [list(x) for x in tvmine.whole(self.rules)],
                               "order": "" if order == "habits" else order}, self.taken)
            if out is None:
                out = -1
        if self._timer:
            GLib.source_remove(self._timer)
        self.d.destroy()
        return out


class Variables:
    """Your own: Mood can be chill or loud, and King of the Hill is chill."""

    def __init__(self, parent, lib):
        self.lib, self.now = lib, ""
        self.d, area = d, area = _dialog(parent, "Your own variables")
        d.add_button("Close", Gtk.ResponseType.CANCEL)
        area.add(ui.label("Things only you know: a mood, who you watch it with, how good you think it is. Make one, say which shows and movies are what, "
                          "and use it in the rules of a channel.", "dim", "small", wrap=True))
        self.pick = ui.hbox()
        area.add(self.pick)
        self.name = Gtk.Entry(max_length=24, width_chars=24, placeholder_text="Mood")
        self.values = Gtk.Entry(width_chars=24, placeholder_text="chill, loud, weird")
        area.add(ui.setting_row("Name", self.name))
        area.add(ui.setting_row("What it can be", self.values, "With commas in between. Only numbers, like 1, 2, 3? Then a rule can say “at least”."))
        self.save, self.wrong = ui.button("Save", self._save, "go"), ui.label("", "small", wrap=True)
        self.off = ui.hideable(ui.button("Delete it", self._delete))
        area.add(ui.hbox(self.save, self.off, self.wrong))
        self.find = Gtk.SearchEntry(placeholder_text="Find a show or movie")
        self.find.aside = True
        self.find.connect("search-changed", lambda *_: self._list())
        self.which, self.value, self.list_ = ui.hbox(), None, ui.vbox(gap=4)
        self.titles = ui.hideable(ui.vbox(ui.label("Which ones are that", "b"), self.which, self.find, self.list_, gap=10))
        area.add(self.titles)
        names = list(tvmine.variables())
        self._show(names[0] if names else "")
        d.show_all()

    def _show(self, name):
        """This variable. "": a new one."""
        self.now, its = name, tvmine.variables().get(name, {"values": []})
        for w in self.pick.get_children():
            w.destroy()
        names = list(tvmine.variables())
        if names:
            self.pick.add(ui.describe(ui.combo([*((n, n) for n in names), (NEW, "A new one…")], name or NEW, lambda k: k != (self.now or NEW) and GLib.idle_add(lambda: (self._show("" if k == NEW else k), False)[1])), "Which variable"))
        self.pick.show_all()
        self.name.set_text(name)
        self.values.set_text(", ".join(its["values"]))
        self.wrong.set_text("")
        self.save.set_label("Save" if name else "Make it")
        self.off.set_visible(bool(name))
        for w in self.which.get_children():
            w.destroy()
        self.titles.set_visible(bool(name))
        if name:
            self.value = ui.combo([(v, v) for v in its["values"]], its["values"][0], lambda _k: self._list())
            ui.describe(self.value, f"Which {name}")
            self.which.add(ui.label(name))
            self.which.add(self.value)
            self.which.show_all()
            self._list()

    def _save(self):
        name = " ".join(self.name.get_text().split())
        trouble = tvmine.variable(name, self.values.get_text().split(","), self.now)
        if trouble:
            return self.wrong.set_text(trouble)
        self._show(name)
        self.wrong.set_text("Saved.")

    def _delete(self):
        used = tvmine.uses(self.now)
        if ui.confirm(self.d, f"Delete {self.now}?", (f"The rules about it go too, in {', '.join(used)}. " if used else "") + "Your shows and movies stay as they are.", ok="Delete it", danger=True):
            tvmine.forget(self.now)
            self._show(next(iter(tvmine.variables()), ""))

    def _list(self):
        """The titles, those that are it first."""
        for w in self.list_.get_children():
            w.destroy()
        value, want = self.value.get_active_id(), tvmine.key(self.find.get_text())
        on = tvmine.variables().get(self.now, {"on": {}})["on"]
        is_ = lambda t: value in on.get(tvmine.known_as(t), ())  # noqa: E731
        some = [t for t in self.lib["shows"] + self.lib["movies"] if want in tvmine.key(tvmine.name_of(t))]
        some.sort(key=lambda t: (not is_(t), t["kind"] != "show", kodi.sort_name(t["title"])))
        for t in some[:LINES]:
            b = Gtk.CheckButton(label=tvmine.name_of(t), active=is_(t))
            b.connect("toggled", lambda w, t=t: tvmine.label(self.now, t, value, w.get_active()))
            self.list_.add(b)
        if len(some) > LINES:
            self.list_.add(ui.label(f"And {len(some) - LINES} more. Search for them.", "dim", "small"))
        self.list_.show_all()

    def run(self):
        self.d.run()
        self.d.destroy()
