"""Security tools: the well-known security tools on this PC — spot what's installed, launch it, see its version, check for
updates and (re)install it. The list is dual-use gear you point at your own network or your own data (scanners,
analyzers, password-hash auditors). Tools whose job is to deceive or break into other people aren't offered here."""
import shutil

from gi.repository import GLib, Gtk

import sysutil as su
import tools
import ui


class ToolboxPage(ui.Page):
    id = "toolbox"
    title = "Security tools"
    icon = "applications-utilities"

    def __init__(self, app):
        super().__init__(app)
        self.rows = {}
        self.header("Security tools", "Security tools this PC can run. Launch what's installed, check for updates, and add what "
                               "you're missing. These are standard, dual-use tools — you point them at your own network "
                               "or your own data.")
        bar = Gtk.Box(spacing=8)
        bar.pack_start(ui.button("↻ Check for updates", self.refresh), False, False, 0)
        self.hint = ui.label("", "dim", "small", wrap=True)
        bar.pack_start(self.hint, True, True, 0)
        self.body.pack_start(bar, False, False, 0)
        c, self.listbox = ui.card(None)
        self.body.pack_start(c, False, False, 0)
        for t in tools.CATALOG:
            self.listbox.pack_start(self._row(t), False, False, 0)
        self.body.pack_start(ui.label("Updating or installing uses your system's package manager (apt) and asks for your "
                                      "password. Tech Station will only ever install the tools on this page, nothing else.",
                                      "dim", "small", wrap=True), False, False, 0)

    def _row(self, t):
        box = Gtk.Box(spacing=10)
        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        left.pack_start(ui.label(f"{t['name']}  ·  {t['cat']}", "b"), False, False, 0)
        left.pack_start(ui.label(t["what"], "dim", "small", wrap=True), False, False, 0)
        state = ui.label("", "small")
        left.pack_start(state, False, False, 0)
        box.pack_start(left, True, True, 0)
        controls = Gtk.Box(spacing=4)
        box.pack_start(controls, False, False, 0)
        self.rows[t["id"]] = {"tool": t, "state": state, "controls": controls}
        return box

    def refresh(self):
        self.hint.set_text("Checking versions…")
        for info in self.rows.values():
            self._paint(info["tool"], None)
        su.background(self._scan, self._scanned)

    def _scan(self):
        out = {}
        for t in tools.CATALOG:
            bins = tools.installed(t)
            ver = tools.version(bins[0]) if bins else ""
            out[t["id"]] = (bool(bins), ver, tools.update_label(t["pkg"]))
        return out

    def _scanned(self, out):
        if not isinstance(out, dict):
            return self.hint.set_text("Couldn't check right now.")
        self.hint.set_text("")
        for tid, data in out.items():
            self._paint(self.rows[tid]["tool"], data)

    def _paint(self, t, data):
        info = self.rows[t["id"]]
        for ch in info["controls"].get_children():
            info["controls"].remove(ch)
        if data is None:
            info["state"].set_text("checking…")
            return
        have, ver, (word, detail) = data
        if have:
            info["state"].set_markup("<span foreground='#7ee0a1'>installed</span>" + (f" · v{ver}" if ver else "") +
                                     (f" · <span foreground='#ffcf6e'>{word} ({detail})</span>" if word == "update available" else ""))
            info["controls"].pack_start(ui.button("▶ Launch", lambda t=t: self._launch(t), "go"), False, False, 0)
            label = "Update" if word == "update available" else "Reinstall"
            info["controls"].pack_start(ui.button(label, lambda t=t: self._install(t, reinstall=(label == "Reinstall"))),
                                        False, False, 0)
        else:
            info["state"].set_markup("<span foreground='#a79fab'>not installed</span>")
            info["controls"].pack_start(ui.button("Install", lambda t=t: self._install(t)), False, False, 0)
        info["controls"].show_all()

    def _launch(self, t):
        bins = tools.installed(t)
        gui = t["gui"] if t["gui"] and su.have(t["gui"]) else None
        target = gui or (bins[0] if bins else None)
        if not target:
            return self.status(f"{t['name']} isn't installed.")
        if gui or not self._is_cli(target):
            su.background(lambda: _spawn([target]))
            self.status(f"Launched {t['name']}.")
        else:  # a command-line tool: open it in a terminal so you can see it
            term = _terminal(target)
            if not term:
                return self.status(f"{t['name']} is a command-line tool — run `{target}` in a terminal.")
            su.background(lambda: _spawn(term))
            self.status(f"Opened {t['name']} in a terminal.")

    @staticmethod
    def _is_cli(binary):
        return binary in ("nmap", "tcpdump", "tshark", "aircrack-ng", "airodump-ng", "john", "hashcat", "gpg", "gpg2")

    def _install(self, t, reinstall=False):
        pkg = t["pkg"]
        verb = "Reinstall" if reinstall else ("Update" if tools.update_label(pkg)[0] == "update available" else "Install")
        if not ui.confirm(self.app.win, f"{verb} {t['name']}?", f"This runs apt to {verb.lower()} “{pkg}” and asks for "
                          "your password.", ok=verb):
            return
        self.status(f"{verb}ing {t['name']}… (a password prompt will pop up)")
        args = ["tool-install", pkg] + (["reinstall"] if reinstall else [])
        su.background(lambda: su.helper(*args), lambda r: (self.status(r[1]), self.refresh()))


def _terminal(cmd):
    for term, flag in (("x-terminal-emulator", "-e"), ("gnome-terminal", "--"), ("konsole", "-e"), ("xterm", "-e")):
        if shutil.which(term):
            return [term, flag, "bash", "-lc", f"{cmd} --help 2>&1 | less; exec bash"] if term != "gnome-terminal" else \
                   [term, "--", "bash", "-lc", f"{cmd} --help 2>&1 | less; exec bash"]
    return None


def _spawn(argv):
    try:
        GLib.spawn_async(argv, flags=GLib.SpawnFlags.SEARCH_PATH | GLib.SpawnFlags.STDOUT_TO_DEV_NULL |
                         GLib.SpawnFlags.STDERR_TO_DEV_NULL)
    except GLib.Error:
        pass
