"""Keyboard page: RGB lighting (through OpenRGB, a driver, or a laptop backlight), shortcuts that run
stuff, changing what keys do, quick Caps Lock fixes, and typing speed."""
import os

from gi.repository import Gio, Gtk

import keyboards
import sysutil as su
import ui
from keyboards import keymap
from keyboards import openrgb
from keyboards.lighting import LightingPanel

DOCS_URL = "https://github.com/EagerGoose32/Jays-tech-station/blob/main/docs/keyboards.md"
KIND = {"usb": "USB", "bluetooth": "Bluetooth", "builtin": "Built-in", "other": "Other"}
DOES = [("app", "Open an app"), ("open", "Open a website, file or folder"), ("type", "Type some text"),
        ("keys", "Press other keys (e.g. ctrl+c)"), ("command", "Run a command")]


class KeyboardPage(ui.Page):
    id = "keyboard"
    title = "Keyboard"
    icon = "input-keyboard"

    def __init__(self, app):
        super().__init__(app)
        self.kbs = []
        self.lights = []
        self.panel = None
        self.pending = {}  # keyboard id → {scancode: keyname} not saved yet
        self.header("Keyboard", "RGB lighting, shortcuts that run stuff, and changing what keys do. Works with "
                                "any keyboard; RGB keyboards light up through OpenRGB or a driver.")

        c, b = ui.card("Your keyboards")
        self.kb_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        b.pack_start(self.kb_box, False, False, 0)
        self.body.pack_start(c, False, False, 0)

        self.body.pack_start(self._lighting_card(), False, False, 0)
        self.body.pack_start(self._shortcuts_card(), False, False, 0)
        self.body.pack_start(self._remap_card(), False, False, 0)
        self.body.pack_start(self._fixes_card(), False, False, 0)
        self.body.pack_start(self._typing_card(), False, False, 0)

    # ================================================================== keyboards
    def refresh(self):
        su.background(keyboards.keyboards, self._got_kbs)
        self.refresh_lights()
        self._fill_shortcuts()

    def _got_kbs(self, kbs):
        if isinstance(kbs, Exception):
            return self.status(f"Couldn't list keyboards: {kbs}")
        self.kbs = kbs
        for ch in self.kb_box.get_children():
            self.kb_box.remove(ch)
        for kb in kbs:
            ids = f" · {kb['vid']:04x}:{kb['pid']:04x}" if kb["kind"] in ("usb", "bluetooth") else ""
            row = ui.hbox(ui.vbox(ui.label(kb["name"], "b"),
                                  ui.label(KIND[kb["kind"]] + ids, "dim", "small"), gap=0), expand_first=True)
            if kb["kind"] == "usb":
                row.pack_start(ui.button("Allow lighting access", lambda k=kb: self.allow(k),
                                         tip="Lets OpenRGB and keyboard drivers talk to this keyboard without "
                                             "running as root (a permission rule for this model only)"),
                               False, False, 0)
            self.kb_box.pack_start(row, False, False, 0)
        if not kbs:
            self.kb_box.pack_start(ui.label("No keyboards found.", "dim"), False, False, 0)
        self.kb_box.show_all()
        # remap picker follows the list
        cur = self.remap_kb.get_active_id()
        self.remap_kb.remove_all()
        for kb in kbs:
            self.remap_kb.append(kb["id"], f"{kb['name']} ({KIND[kb['kind']]})")
        if cur and any(k["id"] == cur for k in kbs):
            self.remap_kb.set_active_id(cur)
        else:
            usb = next((k for k in kbs if k["kind"] == "usb"), None)
            self.remap_kb.set_active_id((usb or (kbs[0] if kbs else {"id": None}))["id"])

    def allow(self, kb):
        def done(res):
            ok, msg = res if isinstance(res, tuple) else (False, str(res))
            self.status(msg + (" Unplug the keyboard and plug it back in, then press Look again." if ok else ""))
        su.background(lambda: su.helper("hid-access", f"{kb['vid']:04x}:{kb['pid']:04x}"), done)

    # ================================================================== lighting
    def _lighting_card(self):
        c, b = ui.card("Lighting", "RGB keyboards light up through OpenRGB, a free app that knows hundreds of them. "
                                   "Tech Station runs it quietly in the background, for this PC only.")
        self.orgb_row = Gtk.Box(spacing=8)
        b.pack_start(self.orgb_row, False, False, 0)
        self.light_pick = ui.combo([], None, lambda v: self._show_light(v))
        self.light_pick_row = ui.setting_row("Light up", self.light_pick)
        b.pack_start(self.light_pick_row, False, False, 0)
        self.panel_area = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        b.pack_start(self.panel_area, False, False, 0)
        self.other_lbl = ui.label("", "dim", "small", wrap=True)
        b.pack_start(self.other_lbl, False, False, 0)
        b.pack_start(Gtk.Separator(), False, False, 4)
        b.pack_start(ui.setting_row(
            "Backlight trick (Scroll Lock)",
            ui.switch(su.conf_get("kb_scroll_trick", False), self._scroll_trick),
            "Lots of cheap rainbow keyboards stay dark on Linux until the Scroll Lock light is on. If yours does, "
            "flip this; it comes back on at login."), False, False, 0)
        b.pack_start(ui.hbox(ui.button("Look again", lambda: (keyboards.reload(), self.refresh())),
                             ui.button("Open my drivers folder", self.open_user_dir),
                             ui.button("Keyboard not listed?", lambda: su.run(["xdg-open", DOCS_URL], timeout=3))),
                     False, False, 0)
        return c

    def refresh_lights(self):
        def work():
            return (openrgb.command() is not None, openrgb.running(), openrgb.ours()) + keyboards.lights()
        su.background(work, self._got_lights)

    def _got_lights(self, res):
        if isinstance(res, Exception):
            return self.status(f"Couldn't look for lights: {res}")
        installed, up, mine, found, other, err = res
        for ch in self.orgb_row.get_children():
            self.orgb_row.remove(ch)
        if not installed:
            txt, btns = "OpenRGB isn't installed.", [("Install OpenRGB (Flathub)", self.install_openrgb, "go")]
        elif not up:
            txt, btns = "OpenRGB is installed but not running.", [("Start it in the background", self.start_openrgb,
                                                                   "go")]
        else:
            txt = "OpenRGB is running" + (" (started by Tech Station)." if mine else ".")
            btns = [("Stop it", self.stop_openrgb, None)] if mine else []
        if err:
            txt += f" Couldn't talk to it: {err}"
        self.orgb_row.pack_start(ui.label(txt, wrap=True), True, True, 0)
        for t, fn, cls in btns:
            self.orgb_row.pack_start(ui.button(t, fn, *(cls,) if cls else ()), False, False, 0)
        self.orgb_row.show_all()
        self.lights = found
        cur = self.panel.light.key if self.panel else None
        self.light_pick.remove_all()
        for i, li in enumerate(found):
            self.light_pick.append(str(i), li.name)
        self.light_pick_row.set_visible(len(found) > 1)
        self.light_pick_row.set_no_show_all(len(found) <= 1)
        if found:
            keys = [li.key for li in found]
            if cur not in keys:
                self._clear_panel()
            self.light_pick.set_active_id(str(keys.index(cur) if cur in keys else 0))  # shows it if needed
        else:
            self._clear_panel()
            hint = ("No RGB keyboard found yet. If yours is RGB: start OpenRGB, press 'Allow lighting access' next "
                    "to it above, unplug/replug it, then Look again. Check it's on openrgb.org's supported list, "
                    "or try the Scroll Lock trick below.") if installed else \
                "Install OpenRGB to light up an RGB keyboard, or try the Scroll Lock trick below."
            self.panel_area.pack_start(ui.label(hint, "dim", wrap=True), False, False, 0)
            self.panel_area.show_all()
        self.other_lbl.set_text("OpenRGB also sees: " + ", ".join(other) + ". (Mice have their own page.)"
                                if other else "")

    def _clear_panel(self):
        for ch in self.panel_area.get_children():
            self.panel_area.remove(ch)
        self.panel = None

    def _show_light(self, idx):
        try:
            li = self.lights[int(idx)]
        except (ValueError, IndexError, TypeError):
            return
        if self.panel and self.panel.light.key == li.key:
            return
        self._clear_panel()
        self.panel_area.pack_start(ui.label(li.notes, "dim", "small"), False, False, 0)
        self.panel = LightingPanel(self, li)
        self.panel_area.pack_start(self.panel.body, False, False, 0)
        self.panel_area.show_all()
        self.panel.refresh()

    def install_openrgb(self):
        if not su.have("flatpak"):
            return self.status("Flatpak isn't installed. In a terminal: sudo apt install flatpak")
        self.status("Installing OpenRGB from Flathub (it may ask for your password)…")

        def line(t):
            t = t.strip()
            if t:
                self.status("OpenRGB: " + t[-120:])

        def done(rc):
            self.status("OpenRGB installed. Press 'Start it in the background'." if rc == 0
                        else "Installing OpenRGB didn't work (see the message above).")
            self.refresh_lights()
        su.stream(["flatpak", "install", "-y", "--noninteractive", "flathub", openrgb.FLATPAK_ID], line, done)

    def start_openrgb(self):
        self.status("Starting OpenRGB and looking for devices (takes a few seconds)…")

        def done(res):
            ok, msg = res if isinstance(res, tuple) else (False, str(res))
            self.status(msg)
            self.refresh_lights()
        su.background(openrgb.start, done)

    def stop_openrgb(self):
        ok, msg = openrgb.stop()
        self.status(msg)
        self._clear_panel()
        self.refresh_lights()

    def _scroll_trick(self, on):
        from keyboards import backlight
        su.background(lambda: backlight.scroll_lock_trick(on),
                      lambda r: self.status(r[1] if isinstance(r, tuple) else str(r)))

    def open_user_dir(self):
        os.makedirs(keyboards.USER_DIR, exist_ok=True)
        su.run(["xdg-open", keyboards.USER_DIR], timeout=3)

    # ================================================================== shortcuts
    def _shortcuts_card(self):
        c, b = ui.card("Shortcuts that run stuff", "Press a key combo to open an app, a website, type text you "
                                                   "use a lot, or run a command. Same as your desktop's own "
                                                   "custom shortcuts.")
        self.sc_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        b.pack_start(self.sc_box, False, False, 0)
        b.pack_start(ui.hbox(ui.button("New shortcut", lambda: self.edit_shortcut(None), "go")), False, False, 0)
        return c

    def _fill_shortcuts(self):
        for ch in self.sc_box.get_children():
            self.sc_box.remove(ch)
        try:
            items = keymap.shortcuts()
        except Exception as e:  # noqa: BLE001
            items = []
            self.sc_box.pack_start(ui.label(f"Couldn't read shortcuts: {e}", "dim"), False, False, 0)
        for sc in items:
            kind, val = keymap.describe_command(sc["command"])
            what = dict(DOES).get(kind, "Run")
            pretty = self._accel_label(sc["accel"]) or "no keys set"
            row = ui.hbox(ui.vbox(ui.label(sc["name"] or "Unnamed", "b"),
                                  ui.label(f"{pretty}  ·  {what}: {val}", "dim", "small", wrap=True), gap=0),
                          expand_first=True)
            row.pack_start(ui.button("Edit", lambda s=sc: self.edit_shortcut(s)), False, False, 0)
            row.pack_start(ui.button("Remove", lambda s=sc: self._del_shortcut(s)), False, False, 0)
            self.sc_box.pack_start(row, False, False, 0)
        if not items:
            self.sc_box.pack_start(ui.label("No custom shortcuts yet.", "dim"), False, False, 0)
        self.sc_box.show_all()

    @staticmethod
    def _accel_label(accel):
        if not accel:
            return ""
        k, m = Gtk.accelerator_parse(accel)
        return Gtk.accelerator_get_label(k, m) if k else accel

    def _del_shortcut(self, sc):
        ok, msg = keymap.delete_shortcut(sc["id"])
        self.status(msg)
        self._fill_shortcuts()

    def edit_shortcut(self, sc):
        sc = dict(sc or {"id": None, "name": "", "command": "", "accel": ""})
        kind, val = keymap.describe_command(sc["command"]) if sc["command"] else ("app", "")
        d = Gtk.Dialog(title="Shortcut", transient_for=self.app.win, modal=True)
        d.set_default_size(560, -1)
        d.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Save", Gtk.ResponseType.OK)
        area = d.get_content_area()
        area.set_border_width(14)
        area.set_spacing(10)
        name = Gtk.Entry(text=sc["name"], placeholder_text="e.g. Open my browser")
        area.pack_start(ui.setting_row("Name", name), False, False, 0)
        does = ui.combo(DOES, kind)
        area.pack_start(ui.setting_row("When pressed", does), False, False, 0)
        value_box = Gtk.Box(spacing=6)
        area.pack_start(value_box, False, False, 0)
        warn = ui.label("", "note", wrap=True)

        def say(t):
            warn.set_text(t)
            warn.set_visible(bool(t))
        keys_btn = Gtk.Button(label=self._accel_label(sc["accel"]) or "Click, then press the keys")
        area.pack_start(ui.setting_row("Keys", keys_btn, "Use Ctrl, Alt, Super or Shift plus a key."), False, False, 0)
        area.pack_start(warn, False, False, 0)
        holder = {"accel": sc["accel"], "widget": None}
        apps = sorted((a for a in Gio.AppInfo.get_all() if a.should_show()), key=lambda a: a.get_display_name().lower())

        def show_value(k):
            for ch in value_box.get_children():
                value_box.remove(ch)
            if k == "app":
                w = ui.combo([(a.get_id() or "", a.get_display_name()) for a in apps if a.get_id()],
                             val + ".desktop" if val and not val.endswith(".desktop") else val)
            else:
                hint = {"open": "https://… or a folder like ~/Downloads", "type": "the text to type",
                        "keys": "e.g. ctrl+c   or   super+e", "command": "e.g. tech-station --page drives"}[k]
                w = Gtk.Entry(text=val if k == kind else "", placeholder_text=hint)
                w.set_width_chars(36)
            holder["widget"] = w
            value_box.pack_start(ui.label("What"), False, False, 0)
            value_box.pack_start(w, True, True, 0)
            value_box.show_all()
            needs_xdo = k in ("type", "keys") and not su.have("xdotool")
            say("Typing and key presses need xdotool: sudo apt install xdotool" if needs_xdo else "")
        does.connect("changed", lambda w: show_value(w.get_active_id()))
        show_value(kind)

        def grab(*_):
            accel = self._capture_combo()
            if accel is None:
                return
            holder["accel"] = accel
            keys_btn.set_label(self._accel_label(accel) or "Click, then press the keys")
            clash = keymap.conflict(accel, sc["id"]) if accel else None
            say(f"Heads up: {clash} already uses this. Pick another combo, or it may not work."
                          if clash else "")
        keys_btn.connect("clicked", grab)
        d.show_all()
        say(warn.get_text())
        while True:
            if d.run() != Gtk.ResponseType.OK:
                break
            k = does.get_active_id()
            w = holder["widget"]
            v = (w.get_active_id() if isinstance(w, Gtk.ComboBoxText) else w.get_text()).strip() if w else ""
            if not v:
                say("Fill in what the shortcut should do.")
                continue
            if not holder["accel"]:
                say("Press 'Click, then press the keys' and press your combo.")
                continue
            if k == "open":
                v = os.path.expanduser(v)
            sc.update(name=name.get_text().strip() or dict(DOES)[k], command=keymap.build_command(k, v),
                      accel=holder["accel"])
            ok, msg = keymap.save_shortcut(sc)
            self.status(msg)
            break
        d.destroy()
        self._fill_shortcuts()

    def _capture_combo(self):
        """A little window that waits for a key combo. Returns an accelerator, '' to clear, None if cancelled."""
        d = Gtk.Dialog(title="Press the keys", transient_for=self.app.win, modal=True)
        d.get_content_area().set_border_width(20)
        d.get_content_area().pack_start(ui.label("Press the key combo now.\nEsc cancels, Backspace clears it.",
                                                 x=0.5), False, False, 0)
        res = {"v": None}
        mods = Gtk.accelerator_get_default_mod_mask()

        def key(_w, ev):
            from gi.repository import Gdk
            kv = Gdk.keyval_to_lower(ev.keyval)
            if Gdk.keyval_name(kv) and any(Gdk.keyval_name(kv).startswith(p) for p in
                                           ("Shift", "Control", "Alt", "Super", "Meta", "ISO_Level", "Hyper")):
                return True  # wait for the real key
            state = ev.state & mods
            if kv == Gdk.KEY_Escape and not state:
                d.response(Gtk.ResponseType.CANCEL)
            elif kv == Gdk.KEY_BackSpace and not state:
                res["v"] = ""
                d.response(Gtk.ResponseType.OK)
            else:
                res["v"] = Gtk.accelerator_name(kv, state)
                d.response(Gtk.ResponseType.OK)
            return True
        d.connect("key-press-event", key)
        d.show_all()
        d.run()
        d.destroy()
        return res["v"]

    # ================================================================== change what keys do
    def _remap_card(self):
        c, b = ui.card("Change what a key does", "Turn a key into another key, or switch it off (say, the Windows "
                                                 "key while gaming). Saved in the system's key list, so it works "
                                                 "everywhere: desktop, games, even the login screen. Only for the "
                                                 "keyboard you pick.")
        self.remap_kb = ui.combo([], None, lambda v: self._fill_remaps())
        b.pack_start(ui.setting_row("Keyboard", self.remap_kb), False, False, 0)
        self.remap_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        b.pack_start(self.remap_box, False, False, 0)
        add = Gtk.Box(spacing=8)
        self.from_btn = Gtk.Button(label="Press the key to change…")
        self.from_btn.connect("clicked", lambda *_: self._pick_from())
        self.picked = None  # (scancode, label)
        self.to_key = ui.combo([(k, f"{lbl}") for k, lbl, _c in keymap.KEYS], "reserved")
        add.pack_start(self.from_btn, False, False, 0)
        add.pack_start(ui.label("becomes"), False, False, 0)
        add.pack_start(self.to_key, False, False, 0)
        add.pack_start(ui.button("Add", self._add_remap), False, False, 0)
        b.pack_start(add, False, False, 0)
        self.remap_save = ui.button("Save changes (asks for your password)", self._save_remaps, "go")
        b.pack_start(ui.hbox(self.remap_save, ui.button("Undo unsaved", self._undo_pending)), False, False, 0)
        return c

    def _kb(self):
        kid = self.remap_kb.get_active_id()
        return next((k for k in self.kbs if k["id"] == kid), None)

    def _current(self, kid):
        """Saved + unsaved changes for one keyboard."""
        if kid in self.pending:
            return dict(self.pending[kid])
        return dict(keymap.remaps().get(kid, {}))

    def _fill_remaps(self):
        for ch in self.remap_box.get_children():
            self.remap_box.remove(ch)
        kb = self._kb()
        if not kb:
            return
        cur = self._current(kb["id"])
        for sc, key in sorted(cur.items()):
            row = ui.hbox(ui.label(f"{keymap.remap_label(kb, sc)}  →  {keymap.label(key)}"), expand_first=True)
            row.pack_start(ui.button("Remove", lambda s=sc: self._drop_remap(s)), False, False, 0)
            self.remap_box.pack_start(row, False, False, 0)
        if not cur:
            self.remap_box.pack_start(ui.label("Every key does what it says on it.", "dim"), False, False, 0)
        unsaved = kb["id"] in self.pending
        self.remap_save.set_sensitive(unsaved)
        if unsaved:
            self.remap_box.pack_start(ui.label("Not saved yet.", "note"), False, False, 0)
        self.remap_box.show_all()

    def _pick_from(self):
        kb = self._kb()
        if not kb:
            return
        d = Gtk.Dialog(title="Press the key", transient_for=self.app.win, modal=True)
        d.add_buttons("Cancel", Gtk.ResponseType.CANCEL)
        box = d.get_content_area()
        box.set_border_width(20)
        box.pack_start(ui.label(f"Press the key you want to change on:\n{kb['name']}", x=0.5), False, False, 0)
        exact = ui.button("This key isn't working here: read it straight from the keyboard", lambda: d.response(1),
                          tip="Asks for your password, then waits 10 seconds for one key press")
        box.pack_start(exact, False, False, 0)
        got = {}

        def key(_w, ev):
            got["code"] = ev.hardware_keycode - 8  # X adds 8 to the kernel's key code
            d.response(Gtk.ResponseType.OK)
            return True
        d.connect("key-press-event", key)
        d.show_all()
        r = d.run()
        d.destroy()
        if r == Gtk.ResponseType.OK:
            sc = keymap.scancode_for(kb, got["code"])
            if sc:
                name = keymap.BY_CODE.get(got["code"])
                self._set_picked(sc, keymap.label(name) if name else f"key {sc}")
                return
            self.status("Couldn't tell that key's code from here; reading it from the keyboard instead.")
        if r in (1, Gtk.ResponseType.OK):
            self._scan_exact(kb)

    def _scan_exact(self, kb):
        if not kb.get("event"):
            return self.status("Can't read this keyboard directly.")
        self.status("Type your password, then press the key within 10 seconds…")

        def done(res):
            ok, msg = res if isinstance(res, tuple) else (False, str(res))
            parts = dict(p.split("=", 1) for p in msg.split() if "=" in p) if ok else {}
            if not parts.get("SCAN"):
                return self.status(msg if not ok else "No key press seen. Try again.")
            code = int(parts.get("KEY", "0"))
            name = keymap.BY_CODE.get(code)
            self._set_picked(parts["SCAN"], keymap.label(name) if name else f"key {parts['SCAN']}")
        su.background(lambda: su.helper("key-scan", kb["event"], "10"), done)

    def _set_picked(self, sc, lbl):
        self.picked = (sc, lbl)
        self.from_btn.set_label(lbl)

    def _add_remap(self):
        kb = self._kb()
        if not kb or not self.picked:
            return self.status("Press 'Press the key to change…' first.")
        cur = self._current(kb["id"])
        cur[self.picked[0]] = self.to_key.get_active_id()
        self.pending[kb["id"]] = cur
        self.picked = None
        self.from_btn.set_label("Press the key to change…")
        self._fill_remaps()

    def _drop_remap(self, sc):
        kb = self._kb()
        cur = self._current(kb["id"])
        cur.pop(sc, None)
        self.pending[kb["id"]] = cur
        self._fill_remaps()

    def _undo_pending(self):
        kb = self._kb()
        if kb:
            self.pending.pop(kb["id"], None)
            self._fill_remaps()

    def _save_remaps(self):
        kb = self._kb()
        if not kb or kb["id"] not in self.pending:
            return
        cur = self.pending[kb["id"]]
        args = ["key-remap", "set", kb["id"]] + [f"{sc}={key}" for sc, key in sorted(cur.items())] if cur \
            else ["key-remap", "clear", kb["id"]]

        def done(res):
            ok, msg = res if isinstance(res, tuple) else (False, str(res))
            if ok:
                self.pending.pop(kb["id"], None)
            self.status(msg)
            self._fill_remaps()
        su.background(lambda: su.helper(*args), done)

    # ================================================================== quick fixes
    def _fixes_card(self):
        c, b = ui.card("Quick fixes", "For every keyboard, no password needed.")
        opts = keymap.xkb_options()
        caps = next((o for o, _l in keymap.CAPS_CHOICES if o and o in opts), "")
        b.pack_start(ui.setting_row("Caps Lock key works as", ui.combo(
            keymap.CAPS_CHOICES, caps, lambda v: self.status(keymap.set_xkb_option(v, bool(v), "caps")[1]))),
            False, False, 0)
        for opt, title, hint in keymap.EXTRA:
            b.pack_start(ui.setting_row(title, ui.switch(opt in opts, lambda v, o=opt: self.status(
                keymap.set_xkb_option(o, v)[1])), hint), False, False, 0)
        return c

    # ================================================================== typing
    def _typing_card(self):
        c, b = ui.card("Typing")
        s = su.gsettings("org.cinnamon.desktop.peripherals.keyboard") or \
            su.gsettings("org.gnome.desktop.peripherals.keyboard")
        if s:
            b.pack_start(ui.setting_row("Hold a key to repeat it", ui.switch(
                s.get_boolean("repeat"), lambda v: s.set_boolean("repeat", v))), False, False, 0)
            b.pack_start(ui.setting_row("Wait before repeating (ms)", ui.slider(
                s.get_uint("delay"), 150, 1000, 10, lambda v: s.set_uint("delay", int(v)), on_release=True),
                "Shorter feels snappier; longer stops accidental repeats."), False, False, 0)
            b.pack_start(ui.setting_row("Repeat speed (ms between)", ui.slider(
                s.get_uint("repeat-interval"), 10, 100, 1, lambda v: s.set_uint("repeat-interval", int(v)),
                on_release=True), "Lower is faster."), False, False, 0)
        test = Gtk.Entry(placeholder_text="Try it here")
        b.pack_start(ui.setting_row("Test", test), False, False, 0)
        return c
