"""Settings → Tools: every program Tech Station uses, the security tools, and a search through Kali's. See what you have and its
version, install, update, reinstall or remove it. What there is and how to get it is in tools.py; this draws it and runs it."""
import datetime as dt
import shutil
import subprocess

from gi.repository import Gtk

import privacy
import sysutil as su
import tools
import ui

SHOW = [("all", "Everything"), ("new", "Updates waiting"), ("lost", "Not installed"), ("have", "Installed")]
DOING = {"install": "Installing", "update": "Updating", "reinstall": "Reinstalling", "remove": "Removing"}


class ToolboxPage(ui.Page):
    id = "toolbox"
    title = "Tools"
    icon = "applications-utilities"

    def __init__(self, app):
        super().__init__(app)
        self.rows, self.states, self.job, self._scanning, self._again = {}, {}, None, False, False
        self.header("Tools", "Every program from outside that Tech Station uses, in one place, with the security tools. Install, update, "
                             "reinstall or remove them here.")
        # ---- on top
        c, x = ui.card()
        self.sum = ui.label("Looking at what you have…", "b", wrap=True)
        self.hint = ui.label("", "dim", "small", wrap=True)
        x.pack_start(ui.vbox(self.sum, self.hint, gap=2), False, False, 0)
        self.b_check = ui.button("Check for updates", self.check, tip="Asks your software sources, Flathub and the makers what's new")
        self.b_all = ui.hideable(ui.button("Update all", self.update_all, "go"))
        self.b_lost = ui.hideable(ui.button("Install what's missing", self.install_missing, "go"))
        x.pack_start(ui.hbox(self.b_all, self.b_lost, self.b_check), False, False, 0)
        self.spin, self.job_l = Gtk.Spinner(), ui.label("", "small", wrap=True)
        self.strip = ui.hideable(ui.hbox(self.spin, self.job_l))
        x.pack_start(self.strip, False, False, 0)
        self.body.pack_start(c, False, False, 0)

        # ---- Kali's
        c, x = ui.card("Find Kali Linux tools", f"Search {sum(not t['out'] for t in tools.KALI)} of them by name or by what they do. What Linux Mint has too installs from here. "
                                                "For the rest there's the maker's site.")
        self.find = Gtk.SearchEntry(placeholder_text="maltego, wifi, forensics, password…")
        ui.name_it(self.find, "Find Kali Linux tools")
        self.find.connect("search-changed", lambda _e: self._search())
        x.pack_start(self.find, False, False, 0)
        self.hits = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        x.pack_start(self.hits, False, False, 0)
        self.none = ui.hideable(ui.label("", "dim", wrap=True))
        x.pack_start(self.none, False, False, 0)
        self.body.pack_start(c, False, False, 0)

        # ---- yours
        self.show = ui.combo(SHOW, "all", lambda _v: self._filter())
        ui.name_it(self.show, "Show")
        self.body.pack_start(ui.hbox(ui.label("Show"), self.show), False, False, 0)
        self.cards = {}
        self.nothing = ui.hideable(ui.label("Nothing here.", "dim"))
        self.body.pack_start(self.nothing, False, False, 0)
        for gid, name in tools.GROUPS:
            c, x = ui.card(name)
            self.cards[gid] = c, x
            self.body.pack_start(ui.hideable(c), False, False, 0)
            for t in tools.CATALOG:
                if t["group"] == gid:
                    self.rows[t["id"]] = Row(self, t)
                    x.pack_start(self.rows[t["id"]].widget, False, False, 0)
        self.body.pack_start(ui.label(
            "It uses your own software sources (apt), Flathub and the makers' sites, and asks for your password. The part that runs as administrator only "
            "installs what's on this page. Phishing kits, backdoors, exploit frameworks, login guessers and jammers can't be installed here. If you have one already, "
            "it shows up and you can update or remove it. Everyday parts of Linux, like systemd, aren't "
            "listed: your Update Manager looks after those.", "dim", "small", wrap=True), False, False, 0)

    # ------------------------------------------------------------ looking
    def refresh(self):
        if self._scanning:
            self._again = True
            return
        self._scanning = True
        su.background(tools.scan, self._scanned)

    def _scanned(self, states):
        self._scanning = False
        if self._again:
            self._again = False
            self.refresh()
        if isinstance(states, Exception):
            print("tools:", states)
            return self.sum.set_text("Couldn't look at what you have. Try again.")
        self.states = states
        mine = [t for t in tools.KALI if states[t["id"]]["have"]]
        box = self.cards["kali"][1]
        for i in [i for i, r in self.rows.items() if r.tool["group"] == "kali" and not states[i]["have"]]:
            box.remove(self.rows.pop(i).widget)
        for t in mine:
            if t["id"] not in self.rows:
                self.rows[t["id"]] = Row(self, t)
                box.pack_start(self.rows[t["id"]].widget, False, False, 0)
        for r in [*self.rows.values(), *self.hits.get_children()]:
            r = getattr(r, "row", r)
            r.paint(states.get(r.tool["id"]))
        self._top()
        self._filter()

    def _top(self):
        have, lost, new = tools.summary(self.states)
        total = sum(t["id"] in self.states for t in tools.CATALOG)
        said = [f"{have} of {total} installed"]
        if new:
            said.append("1 update waiting" if len(new) == 1 else f"{len(new)} updates waiting")
        self.sum.set_text(" · ".join(said) + (f"\nMissing: {', '.join(lost)}. Some things here don't work without that." if lost else ""))
        when = tools.checked().get("when")
        self.hint.set_text(f"Last checked {dt.datetime.fromtimestamp(when):%b %-d at %H:%M}." if when else
                           "Not checked for updates yet. What you see is what your PC already knew.")
        n = len(tools.all_updates(self.states)[1])
        self.b_all.set_label(f"Update all ({n})")
        self.b_all.set_visible(n > 1)
        self.b_lost.set_visible(bool(tools.all_missing(self.states)[1]))

    def _filter(self):
        want, any_ = self.show.get_active_id() or "all", False
        for gid, (c, _x) in self.cards.items():
            some = False
            for r in self.rows.values():
                if r.tool["group"] != gid:
                    continue
                s = self.states.get(r.tool["id"])
                on = s is not None and {"all": True, "new": s["have"] and bool(s["new"]), "lost": not s["have"], "have": s["have"]}[want]
                r.widget.set_visible(on)
                some = some or on
            c.set_visible(some)
            any_ = any_ or some
        self.nothing.set_visible(bool(self.states) and not any_)

    def _search(self):
        said = self.find.get_text().strip()
        found = tools.search(said)
        for ch in self.hits.get_children():
            self.hits.remove(ch)
        for t in found:
            r = Row(self, t)
            r.widget.row = r
            r.paint(self.states.get(t["id"]))
            self.hits.pack_start(r.widget, False, False, 0)
        own = [t["name"] for t in tools.CATALOG if said and said.lower() in t["name"].lower()]
        out = [t for t in tools.KALI if t["out"] and said and said.lower() in f"{t['name']} {t['pkgs'][0]}".lower()]
        mine = [t["name"] for t in out if (self.states.get(t["id"]) or {}).get("have")]
        told = [f"{', '.join(own + mine)}: you'll find that further down."] if own or mine else []
        if len(out) > len(mine):
            told.append(f"{', '.join(t['name'] for t in out if t['name'] not in mine)}: can't be installed from here. If you have it, it shows up below, and you can update it.")
        self.none.set_text("\n".join(told) or f"No Kali tool on this list has “{said}” in it.")
        self.none.set_visible(bool(said) and (bool(told) or not found))

    # ------------------------------------------------------------ checking
    def check(self):
        if self.job:
            return
        why = privacy.why_not("tools")
        if why:
            return self.status(f"Didn't check. {why}.")
        privacy.note("tools", "your software sources")
        self._begin("Checking for updates", None)

        def refreshed(ok, said):
            self.job_l.set_text("Asking the makers of the others…")

            def done(bad):
                if isinstance(bad, Exception):
                    bad = [str(bad)]
                told = "" if ok else said
                if bad:
                    told += (" " if told else "") + f"Couldn't check: {', '.join(bad)}."
                self._end(told or "Checked.")
            su.background(lambda: tools.look_online(tools.scan()), done)
        self._run(("helper", ["tool-refresh"]), refreshed)

    # ------------------------------------------------------------ doing
    def act(self, t, do):
        s = self.states.get(t["id"])
        if self.job or s is None:
            return
        step = tools.step(t, s, do)
        if step is None:
            return self.status("Couldn't find the Tech Station folder (where install.sh is). Download it again from GitHub first." if s["how"] == "ventoy" or
                               s["can"] == "ventoy" else f"{t['name']} can't be changed from here.")
        kind, what = step
        if kind == "helper":
            names = [w for w in what[1:] if w not in ("reinstall", "upgrade")]
            text = f"apt will {do} {', '.join(names)}. It asks for your password."
        elif kind == "run":
            text = f"It comes from {'Flathub' if what[0] == 'flatpak' else 'PyPI, where Python programs come from'}." if do != "remove" else "Its settings are kept."
        else:
            text = "This runs in a terminal, so you can see what happens. It may ask for your password."
        if not ui.confirm(self.app.win, f"{do.capitalize()} {t['name']}?", " ".join(filter(None, [text, t["warn"]])), ok=do.capitalize(), danger=do == "remove"):
            return
        self._go([step], [t["id"]], f"{DOING[do]} {t['name']}", go_online=do != "remove")

    def update_all(self):
        steps, ids = tools.all_updates(self.states)
        self._many("Update", steps, ids, "Updating your tools")

    def install_missing(self):
        steps, ids = tools.all_missing(self.states)
        self._many("Install", steps, ids, "Installing what's missing")

    def _many(self, verb, steps, ids, title):
        if self.job or not ids:
            return
        warn = [tools.ALL[i]["warn"] for i in ids if tools.ALL[i]["warn"]]
        if ui.confirm(self.app.win, f"{verb} {len(ids)} tools?" if len(ids) > 1 else f"{verb} {tools.ALL[ids[0]]['name']}?",
                      ", ".join(tools.ALL[i]["name"] for i in ids) + ".\n\n" + " ".join(["It asks for your password.", *warn]), ok=verb):
            self._go(steps, ids, title)

    def _go(self, steps, ids, title, go_online=True):
        if go_online:
            why = privacy.why_not("tools")
            if why:
                return self.status(f"Didn't do that. {why}.")
            privacy.note("tools", "your software sources")
        if steps[0][0] == "terminal":
            self.app.page("settings").in_terminal(steps[0][1], f"{title} in a terminal.")
            return
        self._begin(title, steps[0][0])
        left, bad = list(steps), []

        def following(ok=True, said=""):
            if not ok:
                bad.append(said)
            if left and said != CANCELLED:
                self.job = title, left[0][0]
                return self._run(left.pop(0), following)
            if not bad:
                for i in ids:
                    tools.forget(i)
            self._end(" ".join(bad) or (said if len(steps) == 1 and steps[0][0] == "helper" else f"{title}: done.") +
                      (" If a page still says it's missing, restart Tech Station." if go_online else ""))
        following()

    def _run(self, step, done):
        """One step. done(did it work?, the last thing it said)."""
        kind, what = step
        last = [""]

        def line(text):
            text = text.strip()
            if text:
                last[0] = text
                self.job_l.set_text(f"{self.job[0]}… {text[:140]}")

        def over(rc):
            if kind == "helper" and rc in (126, 127):  # pkexec: closed the password window
                return done(False, CANCELLED)
            done(rc == 0, last[0] or ("Done." if rc == 0 else f"It didn't work ({rc})."))
        (su.helper_stream if kind == "helper" else su.stream)(what, line, over)

    def _begin(self, title, kind):
        self.job = title, kind
        self.job_l.set_text(f"{title}…")
        self.strip.set_visible(True)
        self.spin.start()
        self._busy(True)

    def _end(self, said):
        self.job = None
        self.spin.stop()
        self.strip.set_visible(False)
        self._busy(False)
        self.app.tell("Tools", said)
        self.refresh()

    def _busy(self, on):
        for w in (self.b_check, self.b_all, self.b_lost, self.hits, *(x for _c, x in self.cards.values())):
            w.set_sensitive(not on)

    def doing(self):
        if not self.job or not self.job[1]:
            return None
        return self.job[0], "It finishes by itself." if self.job[1] == "helper" else "It stops halfway. You can start it again later."

    # ------------------------------------------------------------ opening
    def open(self, t):
        s = self.states.get(t["id"]) or {}
        if t["kind"] == "claude":
            return self.app.open_page("ask")
        if s.get("how") == "flatpak":
            cmd, window = ["flatpak", "run", t["flatpak"]], True
        else:
            name, window = tools.starter(t)
            cmd = [tools.find(name) or name]
        try:
            if window:
                subprocess.Popen(cmd, start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return self.status(f"Opening {t['name']}…")
            term = _terminal(cmd[0])
            if term is None:
                return self.status(f"No terminal app found. Run this in one: {cmd[0]}")
            subprocess.Popen(term, start_new_session=True)
            self.status(f"Opened {t['name']} in a terminal.")
        except OSError as e:
            self.status(f"Couldn't open {t['name']}: {e.strerror}")

    def site(self, t):
        su.run(["xdg-open", t["home"] or f"https://www.kali.org/tools/{t['kali']}/"], timeout=3)
        self.status(f"{t['name']}'s own site is opening in your browser.")


CANCELLED = "Cancelled (no password given)."


class Row:
    """One tool: its name, how it's doing, what it's for, and what you can do with it."""

    def __init__(self, page, t):
        self.page, self.tool, self._was = page, t, None
        self.dot, self.state = ui.label("", "b"), ui.label("", "small", wrap=True)
        self.buttons = Gtk.Box(spacing=6, valign=Gtk.Align.CENTER)
        what = t["what"] + (f"  ·  {t['cat']}" if t["group"] == "kali" and not t["out"] else "")
        text = ui.vbox(ui.label(t["name"], "b"), ui.label(what, "dim", "small", wrap=True), self.state, gap=1)
        self.dot.set_valign(Gtk.Align.START)
        self.widget = Gtk.Box(spacing=10)
        self.widget.pack_start(self.dot, False, False, 0)
        self.widget.pack_start(text, True, True, 0)
        self.widget.pack_end(self.buttons, False, False, 0)
        ui.hideable(self.widget)
        self.widget.show()

    def paint(self, s):
        if s is None or s == self._was:  # drawing the same again would take the ring off the button you're on
            return
        self._was, t = s, self.tool
        kali = t["group"] == "kali"
        lost = t["need"] and not s["have"]
        for w, name in ((self.dot, "ok" if s["have"] else "bad" if lost else "dim"), (self.state, "bad" if lost else "ok" if s["new"] and s["have"] else "dim")):
            for c in ("ok", "bad", "dim"):
                w.get_style_context().remove_class(c)
            ui.cls(w, name)
        self.dot.set_text("✔" if s["have"] else "✖" if lost else "○")
        self.state.set_text(says(t, s))
        for b in self.buttons.get_children():
            self.buttons.remove(b)

        def add(text, fn, *cls):
            b = ui.button(text, fn, *cls)
            self.buttons.pack_start(ui.describe(b, f"{text} {t['name']}"), False, False, 0)
        p = self.page
        if s["have"]:
            if t["kind"] == "claude" or tools.starter(t):
                add("Open", lambda: p.open(t))
            by_hand = s["how"] == "hand"
            if s["new"] and by_hand and kali:
                add("Get the new one", lambda: p.site(t), "go")
            elif s["new"] and not by_hand:
                add("Update", lambda: p.act(t, "update"), "go")
            elif s["again"]:
                add("Reinstall", lambda: p.act(t, "reinstall"))
            elif by_hand and kali:
                add("Its site", lambda: p.site(t))
            if tools.removable(t, s):
                add("Remove", lambda: p.act(t, "remove"))
        elif t["page"]:
            add("Set it up", lambda: p.app.open_page(t["page"]))
        elif s["can"]:
            add("Install", lambda: p.act(t, "install"), *(["go"] if lost else []))
        elif kali:
            add("Get it", lambda: p.site(t))
        self.buttons.show_all()


def says(t, s):
    """How it's doing, in words."""
    if s["have"]:
        v = tools.short(s["version"])
        text = f"Installed{', ' + v if v else ''}"
        if s["new"]:
            return text + f" · Update: {tools.change(s['version'], s['new']) if s['new'] != 'newer' else 'there is a newer one'}"
        return text + {"flatpak": " · from Flathub", "hand": " · you put it there yourself, so it updates the way you got it"}.get(s["how"], "")
    if s["part"]:
        return "Part of it is missing"
    if s["can"] or t["page"]:
        return "Missing" if t["need"] else "Not installed"
    if t["flatpak"]:
        return "Not installed. Install Flatpak first (further up)"
    return "Not installed. Linux Mint doesn't have it, so get it from its maker" if t["group"] == "kali" else "Not installed, and your software sources don't have it"


def _terminal(cmd):
    """A terminal with what the command can do, and then a prompt to use it."""
    show = ["bash", "-c", '"$0" --help 2>&1 | less; exec bash', cmd]
    for term, flag in (("gnome-terminal", "--"), ("x-terminal-emulator", "-e"), ("konsole", "-e"), ("xterm", "-e")):
        if shutil.which(term):
            return [term, flag, *show]
    return None
