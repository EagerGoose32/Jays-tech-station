"""Audio page: outputs/inputs, per-app volume and routing, JamesDSP presets.
Works through pactl, which PipeWire answers on modern Linux."""
import glob
import json
import re
import shutil

from gi.repository import Gtk

import audiocodec as ac
import sysutil as su
import ui

JDSP_SINK = "jamesdsp_sink"
FLATPAK_ID = "me.timschneeberger.jdsp4linux"


def pj(kind):
    rc, out, _ = su.run(["pactl", "-f", "json", "list", kind], timeout=5)
    try:
        return json.loads(out) if rc == 0 else []
    except ValueError:
        return []


def default(kind):
    rc, out, _ = su.run(["pactl", f"get-default-{kind}"], timeout=4)
    return out.strip()


def vol_pct(obj):
    v = obj.get("volume") or {}
    vals = []
    for ch in v.values():
        try:
            vals.append(int(str(ch.get("value_percent", "0")).rstrip("%")))
        except ValueError:
            pass
    return max(vals) if vals else 0


def nice(o):
    d = o.get("description") or o.get("name", "")
    n = o.get("name", "")
    if n.startswith("bluez_"):
        return d, "🎧"
    if "hdmi" in n and "pci-0000_01_00" in n:
        return "TV / monitor (HDMI)", "📺"
    if re.search(r"HDMI / DisplayPort \d", d):
        return d.replace("Comet Lake PCH cAVS ", "Intel "), "🖥"
    if n == JDSP_SINK:
        return "JamesDSP effects", "✨"
    if n.endswith("sofhdadsp__sink") or "Speaker" in d:
        return "Laptop speakers / headphone jack", "🔊"
    if "source" in n and "sofhdadsp" in n:
        return ("Laptop microphone" if "_6__" in n else "Headset mic (jack)"), "🎙"
    return d.replace("Comet Lake PCH cAVS ", ""), "🔈"


def jdsp_cmd():
    if shutil.which("jamesdsp"):
        return ["jamesdsp"]
    if shutil.which("flatpak"):
        rc, out, _ = su.run(["flatpak", "info", FLATPAK_ID], timeout=5)
        if rc == 0:
            return ["flatpak", "run", FLATPAK_ID]
    return None


class AudioPage(ui.Page):
    id = "audio"
    title = "Audio"
    icon = "audio-speakers"
    poll_ms = 3000

    def __init__(self, app):
        super().__init__(app)
        self.header("Audio", "Where sound goes, how loud each app is, and your JamesDSP effects.")
        self.show_all_ports = False
        self._sig = None
        self._csig = None
        self._dragging = False

        c, self.out_box = ui.card("Output")
        self.body.pack_start(c, False, False, 0)
        c, self.codec_box = ui.card("Codecs", "The codec each output is using (Bluetooth: SBC / AAC / aptX / LDAC…) "
                                    "and the format it's actually running at.")
        self.body.pack_start(c, False, False, 0)
        c, self.app_box = ui.card("Apps playing")
        self.body.pack_start(c, False, False, 0)
        c, self.in_box = ui.card("Microphone")
        self.body.pack_start(c, False, False, 0)
        c, self.fx = ui.card("JamesDSP effects")
        self.body.pack_start(c, False, False, 0)
        self.jdsp = jdsp_cmd()
        self._build_fx()

    # ------------------------------------------------------------ live
    def refresh(self):
        if self._dragging:
            return
        sinks, sources, inputs = pj("sinks"), pj("sources"), pj("sink-inputs")
        dsink, dsrc = default("sink"), default("source")
        cards = pj("cards")
        csig = json.dumps([(s.get("name"), s.get("sample_specification")) for s in sinks]
                          + [(c.get("name"), c.get("active_profile")) for c in cards])
        if csig != self._csig:
            self._csig = csig
            self._fill_codecs(sinks, cards)
        sig = json.dumps([[(s["name"], vol_pct(s), s.get("mute")) for s in sinks],
                          [(i["index"], vol_pct(i), i.get("mute"), i.get("sink")) for i in inputs],
                          [(s["name"], vol_pct(s), s.get("mute")) for s in sources], dsink, dsrc, self.show_all_ports])
        if sig == self._sig:
            return
        self._sig = sig
        self._fill_outputs(sinks, dsink)
        self._fill_apps(inputs, sinks)
        self._fill_inputs(sources, dsrc)

    def _clear(self, box, keep=1):
        for ch in box.get_children()[keep:]:
            box.remove(ch)

    def _vol(self, cmd, target, pct):
        su.run(["pactl", cmd, str(target), f"{int(pct)}%"])

    def _slider(self, val, on_set):
        s = ui.slider(val, 0, 150, 1, None, width=240)
        s.add_mark(100, Gtk.PositionType.BOTTOM, None)
        s.connect("button-press-event", lambda *_: (setattr(self, "_dragging", True), False)[1])

        def release(*_):
            self._dragging = False
            on_set(s.get_value())
            return False
        s.connect("button-release-event", release)
        s.connect("value-changed", lambda w: self._dragging and on_set(w.get_value()))
        return s

    def _fill_outputs(self, sinks, dsink):
        b = self.out_box
        self._clear(b)
        real = [s for s in sinks if s["name"] != JDSP_SINK]
        hidden = [s for s in real if re.search(r"HDMI / DisplayPort \d", s.get("description", ""))
                  and s.get("state") == "SUSPENDED" and s["name"] != dsink]
        group = None
        for s in real:
            if s in hidden and not self.show_all_ports:
                continue
            name, icon = nice(s)
            rb = Gtk.RadioButton.new_from_widget(group)
            group = group or rb
            rb.set_active(s["name"] == dsink)
            rb.connect("toggled", lambda w, n=s["name"]: w.get_active() and self.set_default_sink(n))
            row = Gtk.Box(spacing=10)
            row.pack_start(rb, False, False, 0)
            row.pack_start(ui.label(icon, "h"), False, False, 0)
            row.pack_start(ui.vbox(ui.label(name, "b"), ui.label(s.get("state", "").lower(), "dim", "small"), gap=0),
                           True, True, 0)
            mute = Gtk.ToggleButton(label="🔇" if s.get("mute") else "🔈")
            mute.set_active(bool(s.get("mute")))
            mute.connect("toggled", lambda w, n=s["name"]: su.run(["pactl", "set-sink-mute", n, "toggle"]))
            row.pack_end(mute, False, False, 0)
            row.pack_end(self._slider(vol_pct(s), lambda v, n=s["name"]: self._vol("set-sink-volume", n, v)),
                         False, False, 0)
            b.pack_start(row, False, False, 0)
        if hidden:
            t = Gtk.CheckButton(label=f"Show {len(hidden)} unused HDMI/DisplayPort outputs")
            t.set_active(self.show_all_ports)
            t.connect("toggled", lambda w: (setattr(self, "show_all_ports", w.get_active()),
                                           setattr(self, "_sig", None), self.refresh()))
            b.pack_start(t, False, False, 0)
        if any(s["name"] == JDSP_SINK for s in sinks):
            b.pack_start(ui.label("JamesDSP is on: apps play through it, and it sends the result to the output "
                                  "picked above.", "dim", "small", wrap=True), False, False, 0)
        b.show_all()

    def set_default_sink(self, name):
        su.run(["pactl", "set-default-sink", name])
        # move apps that were on a real device; leave ones going through JamesDSP alone
        for i in pj("sink-inputs"):
            sinks = {s["index"]: s["name"] for s in pj("sinks")}
            if sinks.get(i.get("sink")) != JDSP_SINK:
                su.run(["pactl", "move-sink-input", str(i["index"]), name])
        self.status(f"Sound now goes to {nice({'name': name, 'description': name})[0]}.")
        self._sig = None
        self.refresh()

    def _fill_apps(self, inputs, sinks):
        b = self.app_box
        self._clear(b)
        if not inputs:
            b.pack_start(ui.label("Nothing is playing right now.", "dim"), False, False, 0)
        opts = [(str(s["index"]), nice(s)[0]) for s in sinks
                if not (re.search(r"HDMI / DisplayPort \d", s.get("description", "")) and s.get("state") == "SUSPENDED")]
        for i in inputs:
            p = i.get("properties") or {}
            name = p.get("application.name") or p.get("media.name") or "App"
            media = p.get("media.name", "")
            row = Gtk.Box(spacing=10)
            icon = p.get("application.icon_name")
            row.pack_start(Gtk.Image.new_from_icon_name(icon or "audio-x-generic", Gtk.IconSize.LARGE_TOOLBAR),
                           False, False, 0)
            row.pack_start(ui.vbox(ui.label(name, "b"), ui.label(media[:60], "dim", "small"), gap=0), True, True, 0)
            where = ui.combo(opts, str(i.get("sink")),
                             lambda v, idx=i["index"]: su.run(["pactl", "move-sink-input", str(idx), v]))
            row.pack_end(where, False, False, 0)
            mute = Gtk.ToggleButton(label="🔇" if i.get("mute") else "🔈")
            mute.set_active(bool(i.get("mute")))
            mute.connect("toggled", lambda w, idx=i["index"]: su.run(["pactl", "set-sink-input-mute", str(idx), "toggle"]))
            row.pack_end(mute, False, False, 0)
            row.pack_end(self._slider(vol_pct(i), lambda v, idx=i["index"]: self._vol("set-sink-input-volume", idx, v)),
                         False, False, 0)
            b.pack_start(row, False, False, 0)
        b.show_all()

    def _fill_inputs(self, sources, dsrc):
        b = self.in_box
        self._clear(b)
        group = None
        for s in sources:
            if s["name"].endswith(".monitor") or s.get("monitor_source"):
                continue
            name, icon = nice(s)
            rb = Gtk.RadioButton.new_from_widget(group)
            group = group or rb
            rb.set_active(s["name"] == dsrc)
            rb.connect("toggled", lambda w, n=s["name"]: w.get_active() and su.run(["pactl", "set-default-source", n]))
            row = Gtk.Box(spacing=10)
            row.pack_start(rb, False, False, 0)
            row.pack_start(ui.label(icon, "h"), False, False, 0)
            row.pack_start(ui.label(name, "b"), True, True, 0)
            mute = Gtk.ToggleButton(label="🚫" if s.get("mute") else "🎙")
            mute.set_active(bool(s.get("mute")))
            mute.connect("toggled", lambda w, n=s["name"]: su.run(["pactl", "set-source-mute", n, "toggle"]))
            row.pack_end(mute, False, False, 0)
            row.pack_end(self._slider(vol_pct(s), lambda v, n=s["name"]: self._vol("set-source-volume", n, v)),
                         False, False, 0)
            b.pack_start(row, False, False, 0)
        b.show_all()

    # ------------------------------------------------------------ codecs
    def _read_hda(self):
        if su.FAKE:
            return su.read("/proc/asound/hda-codecs", "")
        out = []
        for path in glob.glob("/proc/asound/card*/codec#*"):
            try:
                with open(path) as f:
                    out.append(f.read())
            except OSError:
                pass
        return "\n".join(out)

    def _fill_codecs(self, sinks, cards):
        b = self.codec_box
        self._clear(b, 2)  # keep the title and the line under it
        chips = ac.parse_hda(self._read_hda())
        if chips:
            b.pack_start(ui.label("Sound chip: " + ", ".join(chips), "dim", "small"), False, False, 0)
        bt = {(c.get("properties") or {}).get("api.bluez5.address"): c
              for c in cards if str(c.get("name", "")).startswith("bluez_card.")}
        real = [s for s in sinks if s.get("name") != JDSP_SINK]
        if not real:
            b.pack_start(ui.label("No outputs detected.", "dim"), False, False, 0)
            return b.show_all()
        for s in real:
            name, icon = nice(s)
            fmt = ac.pretty_format(s.get("sample_specification", ""))
            props = s.get("properties") or {}
            card = bt.get(props.get("api.bluez5.address"))
            if card is None and str(s.get("name", "")).startswith("bluez_") and len(bt) == 1:
                card = next(iter(bt.values()))
            if card is not None:
                codec = ac.codec_name(card.get("active_profile")) or "—"
                note = ac.quality_note(codec)
                others = [c for c in ac.available_codecs(card.get("profiles")) if c != codec]
                detail = f"<b>codec: {codec}</b>" + (f" — {note}" if note else "")
                detail += f"  ·  {fmt}" if fmt else ""
                if others:
                    detail += "  ·  also supports: " + ", ".join(others)
            else:
                detail = fmt or "format unknown"
            row = ui.vbox(ui.label(f"{icon} {name}", "b"), ui.label(detail, "dim", "small", wrap=True, markup=True), gap=0)
            b.pack_start(row, False, False, 0)
        b.pack_start(ui.label("Bluetooth codec is set by the headphones and the connection. To force one, change the "
                              "device's profile in your Bluetooth/PipeWire settings.", "dim", "small", wrap=True),
                     False, False, 0)
        b.show_all()

    # ------------------------------------------------------------ JamesDSP
    def _build_fx(self):
        b = self.fx
        if not self.jdsp:
            b.pack_start(ui.label("JamesDSP isn't installed.", "dim"), False, False, 0)
            return
        self.fx_state = ui.label("Checking…", "b")
        b.pack_start(self.fx_state, False, False, 0)
        row = Gtk.Box(spacing=8)
        self.presets = ui.combo([], None)
        row.pack_start(ui.label("Preset"), False, False, 0)
        row.pack_start(self.presets, False, False, 0)
        row.pack_start(ui.button("Load", self.load_preset, "go"), False, False, 0)
        row.pack_start(ui.button("Save current as…", self.save_preset), False, False, 0)
        row.pack_end(ui.button("Open JamesDSP", lambda: su.run(["sh", "-c", " ".join(self.jdsp) + " &"], timeout=2)),
                     False, False, 0)
        b.pack_start(row, False, False, 0)
        self.bypass = None
        b.pack_start(ui.label("Make presets in JamesDSP (or save the current sound here), then switch between "
                              "them in one click, e.g. one for your headphones, one for movies on the TV.",
                              "dim", "small", wrap=True), False, False, 0)
        self._fx_refresh()

    def _jd(self, *args):
        return su.run([*self.jdsp, "--silent", *args], timeout=15)

    def _fx_refresh(self):
        def work():
            on = self._jd("--is-connected")[0] == 0
            rc, out, _ = self._jd("--list-presets")
            names = [x.strip() for x in out.splitlines() if x.strip() and not x.startswith(("[", "Usage"))]
            rc2, keys, _ = self._jd("--get", "master_enable")
            return on, names, keys.strip()

        def done(res):
            if isinstance(res, Exception):
                self.fx_state.set_text(f"Couldn't reach JamesDSP: {res}")
                return
            on, names, master = res
            self.fx_state.set_text("● Running" if on else "○ Not running: open JamesDSP first")
            self.presets.remove_all()
            for n in names:
                self.presets.append(n, n)
            if names:
                self.presets.set_active(0)
            else:
                self.presets.append("", "No presets saved yet")
                self.presets.set_active(0)
            if on and master in ("true", "false") and not self.bypass:
                self.bypass = ui.switch(master == "true", lambda v: self._jd("--set", f"master_enable={'true' if v else 'false'}"))
                self.fx.pack_start(ui.setting_row("Effects on", self.bypass, "Off = hear the raw sound for comparison."),
                                   False, False, 0)
                self.fx.show_all()
        su.background(work, done)

    def load_preset(self):
        n = self.presets.get_active_id()
        if n:
            su.background(lambda: self._jd("--load-preset", n),
                          lambda r: self.status(f"JamesDSP preset '{n}' loaded."))

    def save_preset(self):
        d = Gtk.Dialog(title="Save JamesDSP preset", transient_for=self.app.win, modal=True)
        d.add_button("Cancel", Gtk.ResponseType.CANCEL)
        ui.cls(d.add_button("Save", Gtk.ResponseType.OK), "go")
        e = Gtk.Entry(placeholder_text="e.g. Headphone bass, Movie night")
        e.set_activates_default(True)
        d.set_default_response(Gtk.ResponseType.OK)
        d.get_content_area().set_border_width(12)
        d.get_content_area().add(e)
        d.show_all()
        r, name = d.run(), e.get_text().strip()
        d.destroy()
        if r == Gtk.ResponseType.OK and name:
            su.background(lambda: self._jd("--save-preset", name), lambda _r: (self.status(f"Saved '{name}'."),
                                                                               self._fx_refresh()))
