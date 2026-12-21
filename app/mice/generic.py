"""The settings page Tech Station builds by itself for a 'simple' mouse driver, from its caps."""
from gi.repository import Gdk, Gtk

import sysutil as su
import ui


class GenericPanel:
    def __init__(self, page, driver_cls, node):
        self.page, self.app = page, page.app
        self.cls, self.node = driver_cls, node
        self.caps = driver_cls.caps or {}
        self.live = set(self.caps.get("live", []))
        self.state = {}
        self.dirty = set()
        self._loading = False
        self.body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        self.msg = ui.label("", "note", wrap=True)
        self.body.pack_start(self.msg, False, False, 0)
        bar = Gtk.Box(spacing=8)
        self.apply_btn = ui.button("Apply to mouse", self.apply, "go")
        bar.pack_end(self.apply_btn, False, False, 0)
        bar.pack_end(ui.button("Re-read the mouse", self.refresh), False, False, 0)
        self.body.pack_start(bar, False, False, 0)
        if "dpi" in self.caps:
            self.body.pack_start(self._dpi_card(), False, False, 0)
        if "polling" in self.caps:
            self.body.pack_start(self._poll_card(), False, False, 0)
        if "led" in self.caps:
            self.body.pack_start(self._led_card(), False, False, 0)
        if "buttons" in self.caps:
            self.body.pack_start(self._buttons_card(), False, False, 0)
        if not self.caps:
            self.body.pack_start(ui.label("This driver doesn't list anything it can change yet.", "dim"),
                                 False, False, 0)
        self._changed()

    def status(self, t):
        self.page.status(t)

    # ------------------------------------------------------------ cards
    def _dpi_card(self):
        d = self.caps["dpi"]
        c, b = ui.card("DPI", f"Steps the DPI button cycles through ({d.get('min', 100)}–{d.get('max', 16000)}).")
        self.dpi_box = Gtk.Box(spacing=8)
        b.pack_start(self.dpi_box, False, False, 0)
        row = Gtk.Box(spacing=8)
        row.pack_start(ui.button("+ Step", lambda: self._dpi_step(+1)), False, False, 0)
        row.pack_start(ui.button("− Step", lambda: self._dpi_step(-1)), False, False, 0)
        b.pack_start(row, False, False, 0)
        return c

    def _fill_dpi(self):
        d = self.caps["dpi"]
        st = self.state.setdefault("dpi", {"stages": [800, 1600, 3200], "current": 0})
        for ch in self.dpi_box.get_children():
            self.dpi_box.remove(ch)
        first = None
        for i, v in enumerate(st["stages"]):
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            rb = Gtk.RadioButton.new_with_label_from_widget(first, "starts here")
            first = first or rb
            rb.set_active(i == st["current"])
            rb.connect("toggled", lambda w, i=i: w.get_active() and self._set("dpi", "current", i))
            sp = ui.spin(v, d.get("min", 100), d.get("max", 16000), d.get("step", 100),
                         lambda val, i=i: self._dpi_val(i, int(val)))
            col.pack_start(sp, False, False, 0)
            col.pack_start(rb, False, False, 0)
            self.dpi_box.pack_start(col, False, False, 0)
        self.dpi_box.show_all()

    def _dpi_val(self, i, v):
        if not self._loading:
            self.state["dpi"]["stages"][i] = v
            self._mark("dpi")

    def _dpi_step(self, n):
        st = self.state.setdefault("dpi", {"stages": [800], "current": 0})
        d = self.caps["dpi"]
        if n > 0 and len(st["stages"]) < d.get("max_stages", 5):
            st["stages"].append(min(d.get("max", 16000), st["stages"][-1] * 2))
        elif n < 0 and len(st["stages"]) > 1:
            st["stages"].pop()
            st["current"] = min(st["current"], len(st["stages"]) - 1)
        self._fill_dpi()
        self._mark("dpi")

    def _poll_card(self):
        c, b = ui.card("Polling rate")
        self.poll = ui.combo([(hz, f"{hz} Hz") for hz in self.caps["polling"]], None,
                             lambda v: self._set("polling", None, int(v)))
        b.pack_start(ui.setting_row("Reports per second", self.poll, "Higher is smoother; 1000 Hz is usual."),
                     False, False, 0)
        return c

    def _led_card(self):
        led = self.caps["led"]
        c, b = ui.card("Lighting")
        if led.get("modes"):
            self.mode = ui.combo(led["modes"], None, lambda v: self._set("led", "mode", int(v)))
            b.pack_start(ui.setting_row("Effect", self.mode), False, False, 0)
        if led.get("color"):
            self.color = Gtk.ColorButton()
            self.color.set_use_alpha(False)
            self.color.connect("color-set", lambda w: self._set(
                "led", "rgb", tuple(int(x * 255) for x in (w.get_rgba().red, w.get_rgba().green, w.get_rgba().blue))))
            b.pack_start(ui.setting_row("Color", self.color), False, False, 0)
        if led.get("brightness"):
            lo, hi = led["brightness"]
            self.bright = ui.slider(hi, lo, hi, 1, lambda v: self._set("led", "brightness", int(v)), on_release=True)
            b.pack_start(ui.setting_row("Brightness", self.bright), False, False, 0)
        return c

    def _buttons_card(self):
        bt = self.caps["buttons"]
        c, b = ui.card("Buttons", "What each button does.")
        self.btn_combos = {}
        for slot, name in bt["slots"].items():
            cb = ui.combo([(a, a) for a in bt["actions"]], None, lambda v, s=slot: self._set("buttons", s, v))
            self.btn_combos[slot] = cb
            b.pack_start(ui.setting_row(name, cb), False, False, 0)
        return c

    # ------------------------------------------------------------ state
    def _set(self, section, key, value):
        if self._loading:
            return
        if key is None:
            self.state[section] = value
        else:
            self.state.setdefault(section, {})[key] = value
        self._mark(section)

    def _mark(self, section):
        self.dirty.add(section)
        if section in self.live:
            self.apply(only={section})
        self._changed()

    def _changed(self):
        n = len(self.dirty - self.live)
        self.apply_btn.set_label(f"Apply to mouse ({n})" if n else "Apply to mouse")
        self.apply_btn.set_sensitive(bool(n))

    def refresh(self):
        def work():
            if su.FAKE:
                return {}
            with self.cls(self.node) as drv:
                return drv.read() or {}

        def done(res):
            if isinstance(res, Exception):
                self.msg.set_text(f"Couldn't read the mouse: {res}")
                return
            self.state = res
            self.dirty.clear()
            self._loading = True
            try:
                if "dpi" in self.caps:
                    self._fill_dpi()
                if "polling" in self.caps and res.get("polling"):
                    self.poll.set_active_id(str(res["polling"]))
                led = res.get("led", {})
                if "led" in self.caps:
                    if hasattr(self, "mode") and "mode" in led:
                        self.mode.set_active_id(str(led["mode"]))
                    if hasattr(self, "color") and "rgb" in led:
                        r, g, b = led["rgb"]
                        self.color.set_rgba(Gdk.RGBA(r / 255, g / 255, b / 255, 1))
                    if hasattr(self, "bright") and "brightness" in led:
                        self.bright.set_value(led["brightness"])
                for slot, cb in getattr(self, "btn_combos", {}).items():
                    act = res.get("buttons", {}).get(slot)
                    if act:
                        cb.set_active_id(act)
            finally:
                self._loading = False
            self.msg.set_text("Connected. Change things, then press Apply to mouse.")
            self._changed()
        su.background(work, done)

    def apply(self, only=None):
        sections = only or (self.dirty - self.live)
        changes = {k: self.state[k] for k in sections if k in self.state}
        if not changes:
            return

        def work():
            if su.FAKE:
                return True
            with self.cls(self.node) as drv:
                drv.apply(changes)
            return True

        def done(res):
            if isinstance(res, Exception):
                self.msg.set_text(f"Writing to the mouse failed: {res}")
                return
            self.dirty -= set(sections)
            self._changed()
            self.status("Mouse updated.")
        su.background(work, done)
