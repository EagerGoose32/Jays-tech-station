"""Phone page (any Android phone): info, mirror, files, photos, and a debloat list you can re-apply after updates."""
import os

from gi.repository import Gtk

import adb
import sysutil as su
import ui
from pages.adbpage import AdbPage

DEBLOAT = os.path.join(su.CONF_DIR, "debloat.txt")
PHOTOS = os.path.join(su.HOME, "Pictures", "Phone")


def load_list():
    try:
        with open(DEBLOAT) as f:
            return [ln.strip() for ln in f if ln.strip() and not ln.lstrip().startswith("#")]
    except OSError:
        return []


def save_list(pkgs):
    os.makedirs(su.CONF_DIR, exist_ok=True)
    with open(DEBLOAT, "w") as f:
        f.write("# Tech Station debloat list: one package per line. Disabled with 'pm disable-user --user 0'.\n")
        for p in sorted(set(pkgs)):
            f.write(p + "\n")


class PhonePage(AdbPage):
    id = "phone"
    title = "Phone"
    icon = "phone"
    kind = "phone"
    nice = "phone"
    how_to = "Plug it in by USB with USB debugging on (Settings → Developer options), and allow this PC."

    def __init__(self, app):
        super().__init__(app)
        self.build_top("Phone", "Your Android phone over ADB: mirror it, move files, and keep the bloat gone.")
        c = self.controls
        self.status_of = {}

        box, b = ui.card("Do stuff")
        b.pack_start(self.common_row(), False, False, 0)
        row = Gtk.Box(spacing=8)
        row.pack_start(ui.button("Mirror", lambda: self.act(lambda s: adb.mirror(s, "Phone")), "go"), False, False, 0)
        row.pack_start(ui.button("Mirror with screen off", lambda: self.act(
            lambda s: adb.mirror(s, "Phone", ["--turn-screen-off"]))), False, False, 0)
        row.pack_start(ui.button("Grab new photos", self.grab_photos), False, False, 0)
        row.pack_start(ui.button("Open photos folder", lambda: (os.makedirs(PHOTOS, exist_ok=True),
                                                                su.run(["xdg-open", PHOTOS], timeout=3))), False, False, 0)
        b.pack_start(row, False, False, 0)
        b.pack_start(ui.label("Mirroring lets you use the phone with the PC's mouse and keyboard. 'Grab new photos' "
                              "copies only camera shots you don't already have.", "dim", "small", wrap=True),
                     False, False, 0)
        c.pack_start(box, False, False, 0)

        box, b = ui.card("Debloat list", "Apps you never want running. Phone-maker and carrier updates like to switch "
                                         "them back on; this shows which came back and turns them off again. "
                                         "Uses 'disable for user 0', so anything can be undone.")
        add = Gtk.Box(spacing=8)
        self.add_entry = Gtk.Entry(placeholder_text="Package name, e.g. com.facebook.appmanager", hexpand=True)
        self.add_entry.connect("activate", lambda *_: self.add_pkg())
        comp = Gtk.EntryCompletion()
        self.comp_store = Gtk.ListStore(str)
        comp.set_model(self.comp_store)
        comp.set_text_column(0)
        comp.set_minimum_key_length(3)
        comp.set_match_func(lambda c, key, it: key.lower() in (self.comp_store[it][0] or "").lower())
        self.add_entry.set_completion(comp)
        add.pack_start(self.add_entry, True, True, 0)
        add.pack_start(ui.button("Add", self.add_pkg), False, False, 0)
        add.pack_start(ui.button("Import list…", self.import_list), False, False, 0)
        b.pack_start(add, False, False, 0)
        self.list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        b.pack_start(self.list_box, False, False, 0)
        row = Gtk.Box(spacing=8)
        self.apply_btn = ui.button("Turn off everything on the list", self.apply_list, "go")
        row.pack_start(self.apply_btn, False, False, 0)
        row.pack_start(ui.button("Check now", self.check_list), False, False, 0)
        self.sum_lbl = ui.label("", "dim")
        row.pack_end(self.sum_lbl, False, False, 0)
        b.pack_start(row, False, False, 0)
        c.pack_start(box, False, False, 0)
        self._fill_list()
        self._checked_serial = None

    # ------------------------------------------------------------ photos
    def grab_photos(self):
        self.status("Copying new photos…")
        self.act(lambda s: adb.pull_new(s, "/sdcard/DCIM/Camera", PHOTOS),
                 lambda r: f"Copied {r[0]} new photo(s) to ~/Pictures/Phone." if r[0] else "No new photos.")

    # ------------------------------------------------------------ debloat
    def extra_info(self, info):
        if self.dev and self._checked_serial != self.dev["serial"]:
            self._checked_serial = self.dev["serial"]
            self.check_list()

    def check_list(self):
        if not self.dev:
            return
        s = self.dev["serial"]

        def work():
            return adb.packages(s, "-e"), adb.packages(s, "-d"), adb.packages(s, "-u"), adb.packages(s)
        su.background(work, self._checked)

    def _checked(self, res):
        if isinstance(res, Exception):
            return
        enabled, disabled, every, installed = res
        self.comp_store.clear()
        for p in sorted(enabled):
            self.comp_store.append([p])
        st = {}
        for p in load_list():
            if p in enabled:
                st[p] = "on"
            elif p in disabled:
                st[p] = "off"
            elif p in every and p not in installed:
                st[p] = "removed"
            else:
                st[p] = "missing"
        self.status_of = st
        self._fill_list()

    def _fill_list(self):
        for ch in self.list_box.get_children():
            self.list_box.remove(ch)
        pkgs = load_list()
        if not pkgs:
            self.list_box.pack_start(ui.label("Your list is empty. Add packages above, or import the list you "
                                              "use on Windows (one package per line).", "dim", wrap=True),
                                     False, False, 0)
        words = {"on": ("CAME BACK", "bad"), "off": ("off", "ok"), "removed": ("removed for you", "ok"),
                 "missing": ("not on this phone", "dim")}
        back = 0
        for p in pkgs:
            st = self.status_of.get(p)
            back += st == "on"
            row = Gtk.Box(spacing=8)
            row.pack_start(ui.label(p, "mono"), True, True, 0)
            if st:
                w, cl = words[st]
                row.pack_start(ui.label(w, cl, "small", "b"), False, False, 0)
            if st == "off":
                row.pack_start(ui.button("Turn back on", lambda p=p: self.enable(p)), False, False, 0)
            row.pack_start(ui.button("✕", lambda p=p: self.remove_pkg(p), tip="Take it off the list"), False, False, 0)
            self.list_box.pack_start(row, False, False, 0)
        self.sum_lbl.set_text(f"{back} came back" if back else ("all off" if self.status_of else ""))
        self.list_box.show_all()

    def add_pkg(self):
        p = self.add_entry.get_text().strip()
        if not p or " " in p or "." not in p:
            return self.status("That doesn't look like a package name (like com.samsung.android.bixby.agent).")
        save_list(load_list() + [p])
        self.add_entry.set_text("")
        self.check_list() if self.dev else self._fill_list()

    def remove_pkg(self, p):
        save_list([x for x in load_list() if x != p])
        self.status_of.pop(p, None)
        self._fill_list()

    def import_list(self):
        files = self.pick_files("Import a debloat list", multiple=False)
        if not files:
            return
        got = []
        with open(files[0], errors="replace") as f:
            for line in f:
                for tok in line.replace(",", " ").split():
                    tok = tok.strip().removeprefix("package:")
                    if tok.count(".") >= 1 and tok[0].isalpha() and not tok.startswith(("adb", "pm", "shell")):
                        got.append(tok)
        save_list(load_list() + got)
        self.status(f"Imported {len(set(got))} package names.")
        self.check_list() if self.dev else self._fill_list()

    def apply_list(self):
        todo = [p for p, st in self.status_of.items() if st == "on"]
        if not todo:
            return self.status("Nothing to do: everything on the list is already off.")
        if not ui.confirm(self.app.win, f"Turn off {len(todo)} app(s)?",
                          "They stop running and disappear from the app drawer. Nothing is deleted; 'Turn back on' "
                          "undoes it.\n\n" + "\n".join(todo[:12]) + ("\n…" if len(todo) > 12 else ""), "Turn off"):
            return

        def work(s):
            bad = []
            for p in todo:
                rc, out, err = adb.sh(s, "pm", "disable-user", "--user", "0", p)
                if "disabled" not in out.lower():
                    bad.append(p)
            return bad
        self.act(work, lambda bad: (self.check_list(),
                                    "All turned off." if not bad else f"Couldn't turn off: {', '.join(bad)}")[1])

    def enable(self, p):
        self.act(lambda s: adb.sh(s, "pm", "enable", p), lambda r: (self.check_list(), f"{p} is back on.")[1])
