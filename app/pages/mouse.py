"""Mouse page: pointer settings for any mouse, plus a settings panel for mice that have a driver
(built in, or one you add — see docs/mouse-drivers.md)."""
import os

from gi.repository import Gio, Gtk

import mice
import sysutil as su
import ui

DOCS_URL = "https://github.com/EagerGoose32/Jays-tech-station/blob/main/docs/mouse-drivers.md"
SCHEMAS = ("org.cinnamon.desktop.peripherals.mouse", "org.gnome.desktop.peripherals.mouse")


def pointer_settings():
    src = Gio.SettingsSchemaSource.get_default()
    for sid in SCHEMAS:
        if src and src.lookup(sid, True):
            return Gio.Settings.new(sid), src.lookup(sid, True)
    return None, None


class MousePage(ui.Page):
    id = "mouse"
    title = "Mouse"
    icon = "input-mouse"
    poll_ms = 5000

    def __init__(self, app):
        super().__init__(app)
        self.panel = None
        self.panel_key = None
        self.header("Mouse", "Pointer settings for any mouse, and the extras (DPI, buttons, lighting) for mice "
                             "that have a driver.")
        self.body.pack_start(self._pointer_card(), False, False, 0)

        c, b = ui.card("Your mice")
        self.mice_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        b.pack_start(self.mice_box, False, False, 0)
        b.pack_start(ui.hbox(ui.button("Look again", lambda: (mice.reload(), self.refresh(force=True))),
                             ui.button("Open my drivers folder", self.open_user_dir),
                             ui.button("How to add a mouse", lambda: su.run(["xdg-open", DOCS_URL], timeout=3))),
                     False, False, 0)
        self.body.pack_start(c, False, False, 0)
        self.panel_area = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        self.body.pack_start(self.panel_area, False, False, 0)

    # ------------------------------------------------------------ pointer (any mouse)
    def _pointer_card(self):
        c, b = ui.card("Pointer", "Works for every mouse. Same settings as your desktop's mouse settings.")
        self.gs, schema = pointer_settings()
        if not self.gs:
            b.pack_start(ui.label("Your desktop doesn't use the Cinnamon/GNOME mouse settings; use its own settings "
                                  "app.", "dim", wrap=True), False, False, 0)
            return c

        def has(k):
            return schema.has_key(k)
        if has("speed"):
            s = ui.slider(self.gs.get_double("speed"), -1, 1, 0.05, lambda v: self.gs.set_double("speed", v),
                          digits=2)
            b.pack_start(ui.setting_row("Speed", s, "How far the pointer moves. 0 is the default."), False, False, 0)
        if has("accel-profile"):
            cb = ui.combo([("default", "Default"), ("flat", "Flat (no acceleration, best for games)"),
                           ("adaptive", "Adaptive (speeds up when you move fast)")],
                          self.gs.get_string("accel-profile"), lambda v: self.gs.set_string("accel-profile", v))
            b.pack_start(ui.setting_row("Acceleration", cb), False, False, 0)
        for key, title, hint in (("natural-scroll", "Natural scrolling", "Content moves the way your finger does, "
                                                                          "like a phone."),
                                 ("left-handed", "Left-handed", "Swaps the left and right buttons.")):
            if has(key):
                sw = ui.switch(self.gs.get_boolean(key), lambda v, k=key: self.gs.set_boolean(k, v))
                b.pack_start(ui.setting_row(title, sw, hint), False, False, 0)
        if has("double-click"):
            dc = ui.slider(self.gs.get_int("double-click"), 100, 1000, 50,
                           lambda v: self.gs.set_int("double-click", int(v)), on_release=True)
            b.pack_start(ui.setting_row("Double-click time (ms)", dc, "Lower means you have to click faster."),
                         False, False, 0)
        return c

    # ------------------------------------------------------------ mice with drivers
    def refresh(self, force=False):
        su.background(lambda: (mice.detect(), mice.unknown_mice()), lambda r: self._got(r, force))

    def _got(self, res, force):
        if isinstance(res, Exception):
            return self.status(f"Couldn't look for mice: {res}")
        found, unknown = res
        for ch in self.mice_box.get_children():
            self.mice_box.remove(ch)
        for cls, info, src in found:
            ok = su.FAKE or os.access(info["node"], os.R_OK | os.W_OK)
            row = ui.hbox(ui.vbox(ui.label(cls.name, "b"),
                                  ui.label(f"{info['vid']:04x}:{info['pid']:04x} · driver {src}"
                                           + (f" · {cls.notes}" if cls.notes else ""), "dim", "small", wrap=True),
                                  gap=0), expand_first=True)
            if not ok:
                row.pack_start(ui.button("Allow access", lambda c=cls: self.allow(c), "go",
                                         tip="Adds a permission rule so Tech Station can change its settings"),
                               False, False, 0)
            self.mice_box.pack_start(row, False, False, 0)
        for vid, pid, name in unknown:
            self.mice_box.pack_start(ui.hbox(ui.vbox(
                ui.label(name or "USB mouse", "b"),
                ui.label(f"{vid:04x}:{pid:04x} · no driver yet, so only the pointer settings above apply. You (or "
                         "someone) can add one: see 'How to add a mouse'.", "dim", "small", wrap=True), gap=0),
                expand_first=True), False, False, 0)
        if not found and not unknown:
            self.mice_box.pack_start(ui.label("No USB mouse with extra settings found. Bluetooth mice and touchpads "
                                              "use the pointer settings above.", "dim", wrap=True), False, False, 0)
        self.mice_box.show_all()
        key = (found[0][0], found[0][1]["node"]) if found else None
        if key != self.panel_key or force:
            for ch in self.panel_area.get_children():
                self.panel_area.remove(ch)
            self.panel, self.panel_key = None, key
            if found:
                cls, info, _src = found[0]
                drv = cls(info["node"])
                self.panel = drv.panel(self)
                if self.panel is None:
                    from mice.generic import GenericPanel
                    self.panel = GenericPanel(self, cls, info["node"])
                c, b = ui.card(cls.name)
                b.pack_start(self.panel.body, False, False, 0)
                self.panel_area.pack_start(c, False, False, 0)
                self.panel_area.show_all()
                self.panel.refresh()  # read the mouse once; after that only on request (edits stay put)

    def allow(self, cls):
        ids = " ".join(f"{v:04x}:{p:04x}" for v, p in cls.ids)

        def done(res):
            ok, msg = res if isinstance(res, tuple) else (False, str(res))
            self.status(msg + (" Unplug the mouse and plug it back in." if ok else ""))
        su.background(lambda: su.helper("mouse-access", *ids.split()), done)

    def open_user_dir(self):
        os.makedirs(mice.USER_DIR, exist_ok=True)
        su.run(["xdg-open", mice.USER_DIR], timeout=3)
