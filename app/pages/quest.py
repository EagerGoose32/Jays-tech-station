"""VR Headset page (Meta Quest, Pico and other Android-based standalone headsets): battery, sideload, mirror, media, display tweaks, installed apps."""
import os

from gi.repository import Gtk

import adb
import sysutil as su
import ui
from pages.adbpage import AdbPage

# where headsets keep captures (Quest, then Pico); missing folders are skipped
QUEST_MEDIA = [("/sdcard/Oculus/Screenshots", "Screenshots"), ("/sdcard/Oculus/VideoShots", "Videos"),
               ("/sdcard/Pictures/Screenshots", "Screenshots"), ("/sdcard/Movies/ScreenRecording", "Videos")]


class QuestPage(AdbPage):
    id = "quest"
    title = "VR Headset"
    icon = "applications-games"
    kind = "quest"
    nice = "headset"
    how_to = ("Plug it in with a USB-C cable, put it on, and allow USB debugging. Developer mode has to be on "
              "(Meta Quest: Meta Horizon app → Devices → Headset settings → Developer mode. Pico: Settings → "
              "General → About → tap the software version 7 times, then Developer → USB debugging).")

    def __init__(self, app):
        super().__init__(app)
        self.build_top("VR Headset", "Meta Quest, Pico and other standalone headsets: sideload, mirror, grab your "
                                     "clips, and tweak the headset over ADB.")
        c = self.controls

        box, b = ui.card("Do stuff")
        b.pack_start(self.common_row(), False, False, 0)
        row = Gtk.Box(spacing=8)
        row.pack_start(ui.button("Mirror", lambda: self.act(lambda s: adb.mirror(s, "VR headset")), "go"), False, False, 0)
        row.pack_start(ui.button("Mirror one eye", self.mirror_eye), False, False, 0)
        row.pack_start(ui.button("Grab screenshots & videos", self.grab_media), False, False, 0)
        row.pack_start(ui.button("Open headset folder", lambda: (os.makedirs(self.media_dir(), exist_ok=True),
                                                               su.run(["xdg-open", self.media_dir()], timeout=3))),
                       False, False, 0)
        b.pack_start(row, False, False, 0)
        b.pack_start(ui.label("Mirroring works best over the cable; it shows both eyes side by side unless you "
                              "pick one eye.", "dim", "small", wrap=True), False, False, 0)
        c.pack_start(box, False, False, 0)

        box, b = ui.card("Headset tweaks", "Experimental (Meta Quest): these use developer properties Meta can change "
                                           "or ignore in a Horizon OS update. They reset when the headset restarts.")
        self.rate = ui.combo([("0", "Default"), ("72", "72 Hz"), ("90", "90 Hz"), ("120", "120 Hz")], "0",
                             lambda v: self.setprop("debug.oculus.refreshRate", v))
        b.pack_start(ui.setting_row("Refresh rate", self.rate, "Higher = smoother, more battery and heat."),
                     False, False, 0)
        self.tex = ui.combo([("0", "Default"), ("1440", "1440 (lighter)"), ("2016", "2016"), ("2560", "2560 (sharper, heavier)")],
                            "0", self.set_texture)
        b.pack_start(ui.setting_row("Render resolution (width per eye)", self.tex,
                                    "For games running on the headset. PC VR (Link, Steam VR) uses the PC-side settings instead."),
                     False, False, 0)
        c.pack_start(box, False, False, 0)

        box, self.apps_box = ui.card("Installed apps", "Everything that isn't part of Horizon OS: Store apps and "
                                                       "the ones you sideloaded.")
        c.pack_start(box, False, False, 0)
        self._apps_sig = None

    def media_dir(self):
        return os.path.join(su.HOME, "Pictures", "VR Headset")

    def mirror_eye(self):
        def work(s):
            size = adb.screen_size(s)
            extra = []
            if size:
                w, h = size
                extra = ["--crop", f"{w // 2}:{h}:0:0"]
            return adb.mirror(s, "VR headset (left eye)", extra)
        self.act(work)

    def grab_media(self):
        self.status("Copying new screenshots and videos…")

        def work(s):
            tot = 0
            for remote, sub in QUEST_MEDIA:
                n, _skip = adb.pull_new(s, remote, os.path.join(self.media_dir(), sub))
                tot += n
            return tot
        self.act(work, lambda n: f"Copied {n} new file(s) to ~/Pictures/VR Headset." if n else "Nothing new on the headset.")

    def setprop(self, key, val):
        self.act(lambda s: adb.sh(s, "setprop", key, val),
                 f"Set {key.split('.')[-1]} to {val if val != '0' else 'default'}. Restart the app to see it.")

    def set_texture(self, v):
        w = int(v)
        h = round(w * 1.07) if w else 0  # headset eye buffers are a little taller than wide
        self.act(lambda s: (adb.sh(s, "setprop", "debug.oculus.textureWidth", str(w)),
                            adb.sh(s, "setprop", "debug.oculus.textureHeight", str(h))),
                 "Render resolution set. Restart the game to see it.")

    def extra_info(self, info):
        su.background(lambda: adb.packages(self.dev["serial"], "-3") if self.dev else set(), self._fill_apps)

    def os_text(self, info):
        return "Horizon OS" + (f" (Android {info['ver']})" if info.get("ver") else "")

    def _fill_apps(self, pkgs):
        if isinstance(pkgs, Exception):
            return
        sig = tuple(sorted(pkgs))
        if sig == self._apps_sig:
            return
        self._apps_sig = sig
        b = self.apps_box
        for ch in b.get_children()[2:]:
            b.remove(ch)
        hide = ("com.oculus.", "com.meta.", "com.facebook.", "android", "com.android.")
        mine = [p for p in sorted(pkgs) if not p.startswith(hide)]
        if not mine:
            b.pack_start(ui.label("None.", "dim"), False, False, 0)
        for p in mine:
            row = Gtk.Box(spacing=8)
            row.pack_start(ui.label(p, "mono"), True, True, 0)
            row.pack_end(ui.button("Uninstall", lambda p=p: self.uninstall(p)), False, False, 0)
            b.pack_start(row, False, False, 0)
        b.show_all()

    def uninstall(self, pkg):
        if ui.confirm(self.app.win, f"Uninstall {pkg}?", "Removes the app and its data from the headset.",
                      "Uninstall", danger=True):
            self.act(lambda s: su.run(["adb", "-s", s, "uninstall", pkg], timeout=60),
                     lambda r: (setattr(self, "_apps_sig", None), f"Uninstalled {pkg}.")[1])
