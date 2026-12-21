"""UtechSmart Venus panel for the Mouse page: buttons (blueprint), DPI, lighting, polling."""
import os

from gi.repository import Gdk, Gtk

import sysutil as su
import ui
from mice.venus import protocol as venus
from mice.venus.blueprint import LedPreview, MouseView

SWATCHES = [("Red", "#E5484D"), ("Blood red", "#B0000F"), ("Orange", "#FF6A00"),
            ("Amber", "#FFC400"), ("Green", "#21E05A"), ("Cyan", "#00E1FF"), ("Blue", "#1F5BFF"),
            ("Purple", "#8B2CFF"), ("Pink", "#FF2E9A"), ("White", "#FFFFFF")]


class Panel:
    """Everything for one Venus. The Mouse page puts self.body on screen and calls refresh()."""

    def __init__(self, page, node=None):
        self.page = page
        self.app = page.app
        self.body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        self.node = None
        self.data = None          # what's on the mouse (last read)
        self.buttons = list(venus.FACTORY)
        self.stages, self.colors, self.current = [800, 1600, 3200, 6400, 16400], [], 0
        self.led = {"r": 229, "g": 72, "b": 77, "mode": 1, "brightness": 5, "speed": 1}
        self.dirty = {"buttons": set(), "dpi": False, "led": False}
        self.profile = 0
        self.busy = False
        self.capturing = False
        self._loading = False

        self.body.pack_start(ui.label("Settings are saved on the mouse itself, so they work in Windows and "
                                      "Linux alike.", "dim", wrap=True), False, False, 0)

        self.state = ui.label("", "note", wrap=True)
        self.body.pack_start(self.state, False, False, 0)

        # --- profile + apply bar
        bar = Gtk.Box(spacing=8)
        bar.pack_start(ui.label("Editing profile"), False, False, 0)
        self.prof = ui.combo([(i, f"Profile {i + 1}") for i in range(5)], 0, self.pick_profile)
        bar.pack_start(self.prof, False, False, 0)
        self.active_lbl = ui.label("", "dim", "small")
        bar.pack_start(self.active_lbl, False, False, 6)
        self.apply_btn = ui.button("Apply to mouse", self.apply, "go")
        self.revert_btn = ui.button("Undo changes", self.read_mouse)
        bar.pack_end(self.apply_btn, False, False, 0)
        bar.pack_end(self.revert_btn, False, False, 0)
        self.spinner = Gtk.Spinner()
        bar.pack_end(self.spinner, False, False, 0)
        self.body.pack_start(bar, False, False, 0)

        # --- tabs: Buttons · DPI · Lighting · Polling
        self.tabs = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, transition_duration=90)
        self.tabs.set_vhomogeneous(False)
        sw = Gtk.StackSwitcher(stack=self.tabs)
        sw.set_halign(Gtk.Align.START)
        self.body.pack_start(sw, False, False, 0)
        self.body.pack_start(self.tabs, False, False, 0)

        # Buttons
        c, b = ui.card(None, "Click any button on the drawing to change what it does. "
                             "An amber dot means it's changed but not applied yet.")
        self.view = MouseView(self.pick)
        self.view.set_size_request(900, 420)
        b.pack_start(self.view, False, False, 0)
        b.pack_start(self._editor(), False, False, 4)
        b.pack_start(ui.label("Tip: put side buttons on F13–F24. No keyboard has those keys, so nothing "
                              "clashes, and you can bind them to anything in your desktop's keyboard shortcuts.",
                              "dim", "small", wrap=True), False, False, 0)
        fac = ui.button("Factory button layout", self.factory_buttons,
                        tip="Numpad keys on the side, DPI and fire buttons back to normal")
        b.pack_start(ui.hbox(fac), False, False, 0)
        self.tabs.add_titled(c, "buttons", "Buttons")

        # DPI
        c, b = ui.card(None, "Steps the DPI buttons cycle through (200 to 16,400, in 200s). "
                             "The dot marks the one it starts on.")
        self.dpi_box = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=5,
                                   column_spacing=8, row_spacing=8, homogeneous=True)
        b.pack_start(self.dpi_box, False, False, 0)
        row = Gtk.Box(spacing=8)
        row.pack_start(ui.button("+ Step", self.add_stage), False, False, 0)
        row.pack_start(ui.button("− Step", self.del_stage), False, False, 0)
        b.pack_start(row, False, False, 0)
        b.pack_start(ui.label("Each step also stores a color for the DPI indicator. Those are kept exactly "
                              "as they are; their palette isn't decoded yet.", "dim", "small", wrap=True),
                     False, False, 0)
        self.tabs.add_titled(c, "dpi", "DPI")

        # Lighting
        c, b = ui.card(None, "Pick a color and effect, then press Apply to mouse. The preview shows "
                             "roughly how it'll look; the mouse only changes when you apply, since every "
                             "save is a flash write.")
        split = Gtk.Box(spacing=22)
        self.preview = LedPreview()
        split.pack_start(self.preview, False, False, 0)
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.mode = ui.combo([(m, n) for m, n in venus.LED_MODES], 1, lambda v: self._led("mode", int(v)))
        right.pack_start(ui.setting_row("Effect", self.mode,
                                        "Color cycle goes through every color by itself, so the color "
                                        "you pick only matters for Steady and Breathing."),
                         False, False, 0)
        right.pack_start(ui.label("Color", "b"), False, False, 0)
        sw_box = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=10,
                             column_spacing=6, row_spacing=6, homogeneous=True)
        for name, hexc in SWATCHES:
            sw_box.add(self._swatch(name, hexc))
        right.pack_start(sw_box, False, False, 0)
        self.color = Gtk.ColorButton()
        self.color.set_use_alpha(False)
        self.color.set_title("Mouse color")
        self.color.connect("color-set", self._color_set)
        self.hex = Gtk.Entry(width_chars=9, max_length=7, placeholder_text="#E5484D")
        self.hex.connect("activate", self._hex_set)
        right.pack_start(ui.setting_row("Any color", ui.hbox(self.color, self.hex),
                                        "Color wheel, or type a hex code and press Enter."), False, False, 0)
        self.bright = ui.slider(5, 0, 255, 1, lambda v: self._led("brightness", int(v)))
        right.pack_start(ui.setting_row("Brightness", self.bright,
                                        "Raw value the mouse stores; the factory setting is 5."), False, False, 0)
        self.speed = ui.slider(1, 0, 255, 1, lambda v: self._led("speed", int(v)))
        right.pack_start(ui.setting_row("Effect speed", self.speed,
                                        "For Color cycle and Breathing. Raw value; factory is 1."), False, False, 0)
        right.pack_start(ui.label("Each of the 5 profiles has its own lighting, so you can tell them apart by "
                                  "color. Switch profiles at the top of the page.", "dim", "small", wrap=True),
                         False, False, 0)
        split.pack_start(right, True, True, 0)
        b.pack_start(split, False, False, 0)
        self.tabs.add_titled(c, "lighting", "Lighting")

        # Polling
        c, b = ui.card(None)
        self.poll = ui.combo([(hz, f"{hz} Hz") for hz in (125, 250, 500, 1000)],
                             su.conf_get("venus_polling", 1000), self.set_polling)
        b.pack_start(ui.setting_row("Reports per second", self.poll,
                                    "Changes right away, no Apply needed. 1000 Hz is smoothest; "
                                    "the mouse doesn't report its current rate back."), False, False, 0)
        self.tabs.add_titled(c, "polling", "Polling")
        self.tabs.show_all()

        self._sync_led_widgets()
        self._fill_dpi()
        self.body.connect("map", lambda *_: self._show_subs())
        self._load_editor()

    def status(self, text):
        self.page.status(text)

    # ------------------------------------------------------------ editor
    def _editor(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        ui.cls(box, "card")
        self.ed_title = ui.label("", "b")
        box.pack_start(self.ed_title, False, False, 0)
        row = Gtk.Box(spacing=10)
        self.action = ui.combo([(a, a) for a in venus.ACTIONS], None, self._action_changed)
        row.pack_start(self.action, False, False, 0)

        # keyboard
        self.key_box = Gtk.Box(spacing=6)
        self.key = ui.combo([(k, n) for k, n in sorted(venus.KEYS.items(), key=lambda kv: kv[0])],
                            None, lambda _v: self._edit())
        self.press = Gtk.ToggleButton(label="Press a key…")
        self.press.connect("toggled", self._capture_toggled)
        self.mod_checks = {}
        self.key_box.pack_start(self.key, False, False, 0)
        self.key_box.pack_start(self.press, False, False, 0)
        for bit, name in venus.MODS:
            cb = Gtk.CheckButton(label=name)
            cb.connect("toggled", lambda *_: self._edit())
            self.mod_checks[bit] = cb
            self.key_box.pack_start(cb, False, False, 0)
        row.pack_start(self.key_box, False, False, 0)

        # media
        self.media = ui.combo([(u, n) for u, n in venus.MEDIA], 0xCD, lambda _v: self._edit())
        self.media_box = ui.hbox(self.media, ui.label("experimental", "warnc", "small"))
        row.pack_start(self.media_box, False, False, 0)

        # fire
        self.fire = ui.spin(3, 2, 10, 1, lambda _v: self._edit())
        self.fire_box = ui.hbox(ui.label("Clicks per press"), self.fire)
        row.pack_start(self.fire_box, False, False, 0)
        box.pack_start(row, False, False, 0)
        self.ed_hint = ui.label("", "dim", "small", wrap=True)
        box.pack_start(self.ed_hint, False, False, 0)
        return box

    def pick(self, slot):
        self.view.selected = slot
        self._load_editor()

    def _load_editor(self):
        slot = self.view.selected
        self._loading = True
        name = venus.SLOTS[slot][1]
        act, text = venus.describe(self.buttons[slot])
        self.ed_title.set_text(f"{name}: {text}")
        self.action.set_active_id(act if act in venus.ACTIONS else "Disabled")
        t, a, b, c = self.buttons[slot]
        if t in (0x90, 0x8F):
            self.key.set_active_id(str(b))
            for bit, cb in self.mod_checks.items():
                cb.set_active(t == 0x8F and bool(a & bit))
        if t == 0x8E:
            self.media.set_active_id(str(b | (c << 8)))
        if t == 0x92:
            self.fire.set_value(max(2, a))
        self._loading = False
        self._show_subs()

    def _show_subs(self):
        act = self.action.get_active_id()
        self.key_box.set_visible(act == "Keyboard key")
        self.media_box.set_visible(act == "Media key")
        self.fire_box.set_visible(act == "Fire (rapid click)")
        hints = {
            "Media key": "Uses an encoding found in UtechSmart's own Windows app that no Linux tool has "
                         "tried yet. If the button does nothing after Apply, switch it to a keyboard key.",
            "Fire (rapid click)": "One press sends several left clicks.",
            "Disabled": "The button does nothing.",
            "Profile switch": "Cycles the mouse's 5 hardware profiles.",
        }
        self.ed_hint.set_text(hints.get(act, ""))

    def _action_changed(self, _v):
        if not self._loading:
            self._show_subs()
            self._edit()

    def _edit(self):
        if self._loading:
            return
        slot = self.view.selected
        act = self.action.get_active_id()
        if not act:
            return
        mods = sum(bit for bit, cb in self.mod_checks.items() if cb.get_active())
        key = int(self.key.get_active_id() or 0x68)
        if act == "Keyboard key" and not self.key.get_active_id():
            self._loading = True
            self.key.set_active_id(str(0x68))
            self._loading = False
        entry = venus.encode(act, key=key, mods=mods, media=int(self.media.get_active_id() or 0xCD),
                             repeat=self.fire.get_value())
        if entry != self.buttons[slot]:
            self.buttons[slot] = entry
            self.dirty["buttons"].add(slot)
        self.ed_title.set_text(f"{venus.SLOTS[slot][1]}: {venus.describe(entry)[1]}")
        self._changed()

    def _capture_toggled(self, btn):
        win = self.app.win
        if btn.get_active():
            btn.set_label("Press it now… (Esc cancels)")
            self._cap = win.connect("key-press-event", self._on_capture)
        else:
            btn.set_label("Press a key…")
            if getattr(self, "_cap", None):
                win.disconnect(self._cap)
                self._cap = None

    def _on_capture(self, _w, ev):
        name = (Gdk.keyval_name(Gdk.keyval_to_lower(ev.keyval)) or "").lower()
        if name in ("control_l", "control_r", "shift_l", "shift_r", "alt_l", "alt_r",
                    "super_l", "super_r", "meta_l", "meta_r", "iso_level3_shift"):
            return True  # wait for the real key; tick modifiers with the boxes
        if name == "escape" and not ev.state & Gdk.ModifierType.SHIFT_MASK:
            self.press.set_active(False)
            return True
        hid = venus.GDK_TO_HID.get(name)
        if hid is None:
            self.status(f"The mouse can't send '{name}'. Pick it from the list instead.")
        else:
            self._loading = True
            self.key.set_active_id(str(hid))
            st = ev.state
            for bit, mask in ((0x01, Gdk.ModifierType.CONTROL_MASK), (0x02, Gdk.ModifierType.SHIFT_MASK),
                              (0x04, Gdk.ModifierType.MOD1_MASK), (0x08, Gdk.ModifierType.SUPER_MASK)):
                self.mod_checks[bit].set_active(bool(st & mask))
            self._loading = False
            self._edit()
        self.press.set_active(False)
        return True

    def factory_buttons(self):
        for i, e in enumerate(venus.FACTORY):
            if tuple(e) != tuple(self.buttons[i]):
                self.buttons[i] = tuple(e)
                self.dirty["buttons"].add(i)
        self._load_editor()
        self._changed()

    # ------------------------------------------------------------ DPI
    def _fill_dpi(self):
        for ch in self.dpi_box.get_children():
            self.dpi_box.remove(ch)
        group = None
        for i, dpi in enumerate(self.stages):
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            ui.cls(box, "card")
            rb = Gtk.RadioButton.new_with_label_from_widget(group, f"Step {i + 1}")
            group = group or rb
            rb.set_active(i == self.current)
            rb.connect("toggled", lambda w, i=i: w.get_active() and self._set_current(i))
            sp = ui.spin(dpi, 200, venus.DPI_MAX, 200, lambda v, i=i: self._set_stage(i, v))
            box.pack_start(rb, False, False, 0)
            box.pack_start(sp, False, False, 0)
            self.dpi_box.add(box)
        self.dpi_box.show_all()

    def _set_stage(self, i, v):
        v = int(round(v / 200) * 200)
        if self.stages[i] != v:
            self.stages[i] = v
            self.dirty["dpi"] = True
            self._changed()

    def _set_current(self, i):
        if self.current != i:
            self.current = i
            self.dirty["dpi"] = True
            self._changed()

    def add_stage(self):
        if len(self.stages) < 10:
            self.stages.append(min(venus.DPI_MAX, (self.stages[-1] if self.stages else 800) + 800))
            self.dirty["dpi"] = True
            self._fill_dpi()
            self._changed()

    def del_stage(self):
        if len(self.stages) > 1:
            self.stages.pop()
            self.current = min(self.current, len(self.stages) - 1)
            self.dirty["dpi"] = True
            self._fill_dpi()
            self._changed()

    # ------------------------------------------------------------ lighting
    def _swatch(self, name, hexc):
        b = Gtk.Button()
        b.set_tooltip_text(name)
        b.set_size_request(34, 30)
        prov = Gtk.CssProvider()
        prov.load_from_data(f"button {{ background: {hexc}; border: 2px solid #35313a; border-radius: 8px; "
                            f"min-width: 26px; min-height: 22px; padding: 0; }} "
                            f"button:hover {{ border-color: #ffffff; }}".encode())
        b.get_style_context().add_provider(prov, Gtk.STYLE_PROVIDER_PRIORITY_USER)
        b.connect("clicked", lambda *_: self._set_rgb(int(hexc[1:3], 16), int(hexc[3:5], 16), int(hexc[5:7], 16)))
        return b

    def _set_rgb(self, r, g, b):
        if (self.led["r"], self.led["g"], self.led["b"]) != (r, g, b):
            self.led.update(r=r, g=g, b=b)
            self.dirty["led"] = True
            if self.led["mode"] == 0:          # picking a color while Off: turn it on
                self.led["mode"] = 1
        self._sync_led_widgets()
        self._changed()

    def _hex_set(self, e):
        t = e.get_text().strip().lstrip("#")
        if len(t) == 6 and all(ch in "0123456789abcdefABCDEF" for ch in t):
            self._set_rgb(int(t[0:2], 16), int(t[2:4], 16), int(t[4:6], 16))
        else:
            self.status("Type a color like #E5484D")

    def _update_preview(self):
        rgb = (self.led["r"] / 255, self.led["g"] / 255, self.led["b"] / 255)
        self.preview.set(rgb, self.led["mode"])
        self.view.glow_rgb = rgb if self.led["mode"] in (venus.MODE_STEADY, venus.MODE_PULSE) else None
        self.view.queue_draw()
        self.hex.set_text("#%02X%02X%02X" % (self.led["r"], self.led["g"], self.led["b"]))

    def _sync_led_widgets(self):
        self._loading = True
        self.mode.set_active_id(str(self.led["mode"]))
        rgba = Gdk.RGBA()
        rgba.red, rgba.green, rgba.blue, rgba.alpha = (self.led["r"] / 255, self.led["g"] / 255,
                                                       self.led["b"] / 255, 1)
        self.color.set_rgba(rgba)
        self.bright.set_value(self.led["brightness"])
        self.speed.set_value(self.led["speed"])
        self._loading = False
        self._update_preview()

    def _color_set(self, w):
        c = w.get_rgba()
        self._set_rgb(round(c.red * 255), round(c.green * 255), round(c.blue * 255))

    def _led(self, k, v):
        if self._loading:
            return
        if self.led.get(k) != v:
            self.led[k] = v
            self.dirty["led"] = True
            self._update_preview()
            self._changed()

    # ------------------------------------------------------------ device
    def _pending(self):
        return len(self.dirty["buttons"]) + int(self.dirty["dpi"]) + int(self.dirty["led"])

    def _changed(self):
        n = self._pending()
        self.view.update(self.buttons, self.dirty["buttons"])
        self.apply_btn.set_label(f"Apply to mouse ({n})" if n else "Apply to mouse")
        self.apply_btn.set_sensitive(bool(n) and bool(self.node) and not self.busy)
        self.revert_btn.set_sensitive(bool(n) and not self.busy)

    def _set_busy(self, on, text=None):
        self.busy = on
        self.spinner.start() if on else self.spinner.stop()
        if text:
            self.state.set_text(text)
        self._changed()

    def refresh(self):
        if self.busy or self.data is not None and self.node:
            return
        self.read_mouse()

    def _find(self):
        if su.FAKE:
            return "/dev/hidraw-fake"
        return venus.find_node()

    def read_mouse(self):
        node = self._find()
        if not node:
            self.node = None
            self.state.set_text("The Venus isn't answering. Is it plugged in?" if not venus.plugged_in() and not su.FAKE
                                else "Found the mouse, but couldn't find its settings channel.")
            self._changed()
            return
        if not su.FAKE and not os.access(node, os.R_OK | os.W_OK):
            self.node = None
            self.state.set_text("The mouse is here, but Linux won't let Tech Station talk to it yet. "
                                "Press \"Allow access\" above (or run install.sh again), then unplug and replug it.")
            self._changed()
            return
        self.node = node
        self._set_busy(True, "Reading the mouse…")
        prof = self.profile

        def work():
            if su.FAKE:
                return {"active": 0, "profile": prof, "stages": [800, 1600, 3200, 6400, 16400],
                        "colors": [0, 1, 2, 3, 4], "current": 1,
                        "led": {"r": 229, "g": 72, "b": 77, "mode": 1, "brightness": 5, "speed": 1},
                        "buttons": list(venus.FACTORY)}
            with venus.Venus(node) as v:
                return v.read_profile(prof)

        def done(res):
            self._set_busy(False)
            if isinstance(res, Exception):
                self.state.set_text(f"Couldn't read the mouse: {res}")
                return
            self.data = res
            self.buttons = list(res["buttons"])
            self.stages, self.colors, self.current = list(res["stages"]) or [1600], list(res["colors"]), res["current"]
            self.led = dict(res["led"])
            self.dirty = {"buttons": set(), "dpi": False, "led": False}
            self.active_lbl.set_text(f"(the mouse is using profile {res['active'] + 1})")
            self.state.set_text("Connected. Changes stay on this screen until you press Apply.")
            self._sync_led_widgets()
            self._fill_dpi()
            self._load_editor()
            self._changed()
        su.background(work, done)

    def pick_profile(self, pid):
        if self._pending() and not ui.confirm(self.app.win, "Throw away unapplied changes?",
                                              "You have changes for this profile that aren't on the mouse yet.",
                                              "Switch profile", danger=True):
            self.prof.set_active_id(str(self.profile))
            return
        self.profile = int(pid)
        self.data = None
        self.read_mouse()

    def apply(self):
        if not self.node or self.busy:
            return
        if not any(e[0] == 0x81 for e in self.buttons):
            if not ui.confirm(self.app.win, "No button will left-click",
                              "After this, no button on the mouse does a left click. You'd need the "
                              "touchpad or another mouse to undo it.", "Apply anyway", danger=True):
                return
        kw = {"profile": self.profile}
        if self.dirty["buttons"]:
            kw["buttons"] = list(self.buttons)
        if self.dirty["dpi"]:
            kw.update(stages=list(self.stages), current=self.current, colors=list(self.colors))
        if self.dirty["led"]:
            kw["led"] = dict(self.led)
        node = self.node
        self._set_busy(True, "Writing to the mouse. It restarts for a couple of seconds, so don't unplug it…")

        def work():
            if su.FAKE:
                return node
            with venus.Venus(node) as v:
                v.apply(**kw)
            return venus.wait_back()

        def done(res):
            self._set_busy(False)
            if isinstance(res, Exception):
                self.state.set_text(f"Writing failed: {res}. Nothing was committed if this happened "
                                    "before the restart; press Undo changes to re-read the mouse.")
                return
            if not res:
                self.state.set_text("Saved, but the mouse hasn't come back yet. Unplug it and plug it back in.")
                self.node = None
                return
            self.data = None
            self.node = res
            self.status("Mouse updated.")
            self.read_mouse()
        su.background(work, done)

    def set_polling(self, hz):
        hz = int(hz)
        su.conf_set("venus_polling", hz)
        if not self.node or self.busy:
            return
        node = self.node

        def work():
            if not su.FAKE:
                with venus.Venus(node) as v:
                    v.set_polling(hz)
        su.background(work, lambda r: self.status(f"Polling rate: {hz} Hz" if not isinstance(r, Exception)
                                                  else f"Couldn't set polling: {r}"))
