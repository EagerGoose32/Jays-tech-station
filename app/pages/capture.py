"""Capture card: play the Xbox (or anything HDMI) on the laptop through the capture card,
record it with the graphics card's encoder, keep an instant-replay buffer, grab screenshots."""
import os
import subprocess
import time

from gi.repository import GLib, Gtk

import capture as cap
import sysutil as su
import ui

LOG = os.path.join(su.HOME, ".cache", "jays-tech-station", "capture.log")


class CapturePage(ui.Page):
    id = "capture"
    title = "Capture card"
    icon = "camera-video"
    poll_ms = 3000

    def __init__(self, app):
        super().__init__(app)
        self.ff = self.mpv = None
        self.mode = None           # None | watch | record | replay
        self.rec_path = None
        self.saving = 0            # replays being put together from the buffer right now
        self.started = 0
        self.tick_src = None
        self.devs = []
        cap.loopback_off()          # leftover from a crash
        cap.clear_replay()          # that too
        self.header("Capture card", "Play the Xbox (or anything with HDMI) on this screen through the capture card, "
                               "record it, or save the last minute after something good happens.")
        self.note = ui.label("", "note", wrap=True)
        self.body.pack_start(self.note, False, False, 0)

        box, b = ui.card("Source")
        self.dev_combo = Gtk.ComboBoxText()
        ui.no_wheel(self.dev_combo)
        self.dev_combo.connect("changed", lambda *_: self._dev_changed())
        b.pack_start(ui.setting_row("Device", self.dev_combo), False, False, 0)
        self.fmt_combo = Gtk.ComboBoxText()
        ui.no_wheel(self.fmt_combo)
        self.fmt_combo.connect("changed", lambda w: w.get_active_id() and su.conf_set("cap_fmt", w.get_active_id()))
        b.pack_start(ui.setting_row("Picture", self.fmt_combo, "1080p at 60 fps is the sweet spot for games. "
                                    "MJPEG modes are the ones that reach 60 fps."), False, False, 0)
        self.snd_combo = Gtk.ComboBoxText()
        ui.no_wheel(self.snd_combo)
        b.pack_start(ui.setting_row("Sound from", self.snd_combo, "The card's own audio input; picked "
                                    "automatically when it can tell which one that is."), False, False, 0)
        self.hear = ui.switch(su.conf_get("cap_hear", True), lambda v: su.conf_set("cap_hear", v))
        b.pack_start(ui.setting_row("Hear it on this PC", self.hear,
                                    "Plays the game sound through your current output. Bluetooth headphones add "
                                    "about a fifth of a second of lag; wired is instant."), False, False, 0)
        self.body.pack_start(box, False, False, 0)

        box, b = ui.card("Watch")
        row = Gtk.Box(spacing=8)
        self.watch_btn = ui.button("Watch", self.watch, "go")
        self.watch_btn.set_size_request(120, -1)
        row.pack_start(self.watch_btn, False, False, 0)
        self.fs = Gtk.CheckButton(label="Full screen", active=su.conf_get("cap_fs", True))
        self.fs.connect("toggled", lambda w: su.conf_set("cap_fs", w.get_active()))
        row.pack_start(self.fs, False, False, 0)
        row.pack_start(ui.button("Screenshot", self.screenshot), False, False, 0)
        row.pack_start(ui.button("Stop", self.stop_all), False, False, 0)
        b.pack_start(row, False, False, 0)
        b.pack_start(ui.label("In the picture window: F toggles full screen, S takes a screenshot, Q closes it. "
                              "Lowest-lag mode: nothing is recorded.", "dim", "small", wrap=True), False, False, 0)
        self.body.pack_start(box, False, False, 0)

        box, b = ui.card("Record")
        row = Gtk.Box(spacing=8)
        self.rec_btn = ui.button("● Record", self.record, "go")
        self.rec_btn.set_size_request(120, -1)
        row.pack_start(self.rec_btn, False, False, 0)
        self.rec_l = ui.label("", "b")
        row.pack_start(self.rec_l, False, False, 0)
        b.pack_start(row, False, False, 0)
        self.quality = ui.combo([(k, v[0]) for k, v in cap.QUALITY.items()], su.conf_get("cap_q", "high"),
                                lambda v: su.conf_set("cap_q", v))
        b.pack_start(ui.setting_row("Quality", self.quality), False, False, 0)
        self.enc_l = ui.label("Checking encoders…", "dim")
        b.pack_start(ui.setting_row("Encoder", self.enc_l, "An NVIDIA card encodes on its own chip, so recording costs the "
                                    "CPU almost nothing. Needs the NVIDIA driver loaded (GPU mode NVIDIA or "
                                    "on-demand)."), False, False, 0)
        self.show_pic = Gtk.CheckButton(label="Show the picture while recording (closing that window stops it)",
                                        active=True)
        b.pack_start(self.show_pic, False, False, 0)
        b.pack_start(Gtk.Separator(), False, False, 4)
        row = Gtk.Box(spacing=8)
        self.replay_sw = ui.switch(False, self.replay_toggle)
        row.pack_start(ui.label("Instant replay", "b"), False, False, 0)
        row.pack_start(self.replay_sw, False, False, 0)
        self.replay_len = ui.combo([("30", "last 30 s"), ("60", "last minute"), ("120", "last 2 min"),
                                    ("300", "last 5 min")], su.conf_get("cap_replay", "60"),
                                   lambda v: su.conf_set("cap_replay", v))
        row.pack_start(self.replay_len, False, False, 0)
        self.save_btn = ui.button("Save replay", self.save_replay, "go")
        self.save_btn.set_sensitive(False)
        row.pack_start(self.save_btn, False, False, 0)
        b.pack_start(row, False, False, 0)
        b.pack_start(ui.label("Keeps recording into a rolling buffer that throws old footage away. Hit Save replay "
                              "after a great moment and it keeps the last stretch as a video.", "dim", "small",
                              wrap=True), False, False, 0)
        row = Gtk.Box(spacing=8)
        row.pack_start(ui.button("Open videos", lambda: self._open(cap.VIDEOS)), False, False, 0)
        row.pack_start(ui.button("Open screenshots", lambda: self._open(cap.SHOTS)), False, False, 0)
        b.pack_start(row, False, False, 0)
        self.body.pack_start(box, False, False, 0)

        box, self.recent_box = ui.card("Latest captures")
        self.body.pack_start(box, False, False, 0)

        box, b = ui.card("Xbox tips")
        for t in ("Black picture or 'no signal' on the Xbox? Turn off HDCP: Settings → General → TV & display "
                  "options → Video modes → untick Allow HDCP. Games are fine without it; only streaming apps "
                  "(Netflix etc.) need it.",
                  "Wire it Xbox → card IN, card OUT → TV, so the TV still gets a lag-free picture.",
                  "Plug the card into a blue USB 3 port (or the USB 3 hub). On USB 2 it drops to low resolutions.",
                  "Set the Xbox to 1080p 60 Hz (Settings → TV & display options). The card passes 4K to the TV "
                  "but only captures up to 4K30 / 1080p60."):
            b.pack_start(ui.label("•  " + t, "small", wrap=True), False, False, 0)
        self.body.pack_start(box, False, False, 0)

        su.background(cap.encoder, lambda r: self.enc_l.set_text(r[1] if isinstance(r, tuple) else "CPU (x264)"))
        self._load_devices()

    # ------------------------------------------------------------ devices
    def refresh(self):
        if not self.mode:
            nodes = [d["node"] for d in cap.devices()]
            if nodes != [d["node"] for d in self.devs]:
                self._load_devices()
        self._fill_recent()

    def _load_devices(self):
        self.devs = cap.devices()
        self.dev_combo.remove_all()
        for d in self.devs:
            self.dev_combo.append(d["node"], f"{cap.nice_name(d)} · {d['node']}")
        cards = [d for d in self.devs if not d["webcam"]]
        if cards:
            spd = cards[0].get("speed", "")
            usb2 = spd.isdigit() and int(spd) < 5000
            self.note.set_text(f"{cap.nice_name(cards[0])} found" + (
                " — but it's on a USB 2 port, so it can only do low resolutions. Move it to a USB 3 port."
                if usb2 else ". Hit Watch to see it."))
            self.dev_combo.set_active_id(su.conf_get("cap_dev") if su.conf_get("cap_dev") in
                                         [d["node"] for d in cards] else cards[0]["node"])
        elif self.devs:
            self.note.set_text("No capture card plugged in (only the webcam). Plug the card into a USB 3 port.")
            self.dev_combo.set_active(0)
        else:
            self.note.set_text("No capture card plugged in. Plug it into a USB 3 port and it shows up here.")
        self._buttons()

    def _dev(self):
        nid = self.dev_combo.get_active_id()
        return next((d for d in self.devs if d["node"] == nid), None)

    def _dev_changed(self):
        d = self._dev()
        self.fmt_combo.remove_all()
        self.snd_combo.remove_all()
        if not d:
            return
        su.conf_set("cap_dev", d["node"])
        fmts = cap.formats(d["node"])
        for f in fmts:
            self.fmt_combo.append("{}:{}x{}@{}".format(*f), f"{f[1]}×{f[2]} · {f[3]} fps · {f[0]}")
        want = su.conf_get("cap_fmt")
        best = cap.best_format(fmts)
        if not (want and self.fmt_combo.set_active_id(want)) and best:
            self.fmt_combo.set_active_id("{}:{}x{}@{}".format(*best))
        srcs = cap.sound_sources()
        for name, desc, _bus in srcs:
            self.snd_combo.append(name, desc)
        self.snd_combo.append("", "No sound")
        guess = cap.guess_sound(d, srcs) if not d["webcam"] else None
        self.snd_combo.set_active_id(guess or "")

    def _fmt(self):
        fid = self.fmt_combo.get_active_id()
        if not fid:
            return None
        fourcc, rest = fid.split(":")
        size, fps = rest.split("@")
        w, h = size.split("x")
        return fourcc, int(w), int(h), int(fps)

    # ------------------------------------------------------------ actions
    def _ready(self):
        d, f = self._dev(), self._fmt()
        if not d or not f:
            self.status("Plug in the capture card first.")
            return None
        for prog in ("mpv", "ffmpeg"):
            if not su.have(prog):
                self.status(f"{prog} isn't installed. Get it in Settings → Tools.")
                return None
        return d, f

    def _title(self):
        return "Capture — Tech Station"

    def watch(self):
        if self.mode == "watch":
            return self.stop_all()
        r = self._ready()
        if not r:
            return
        self.stop_all()
        d, f = r
        os.makedirs(cap.SHOTS, exist_ok=True)
        self.mpv = cap.popen(cap.mpv_cmd(self._title(), self.fs.get_active(), node=d["node"], fmt=f),
                             stdout=subprocess.DEVNULL, stderr=self._log())
        self._begin("watch")

    def record(self):
        if self.mode == "record":
            return self.stop_all()
        r = self._ready()
        if not r:
            return
        self.stop_all()
        d, f = r
        os.makedirs(cap.VIDEOS, exist_ok=True)
        self.rec_path = os.path.join(cap.VIDEOS, time.strftime("Capture_%Y-%m-%d_%H-%M-%S.mkv"))
        q = cap.QUALITY[self.quality.get_active_id() or "high"][1]
        outs = [cap.record_output(self.rec_path, self._sound(), q)]
        self._run_ff(d, f, outs, "record")

    def replay_toggle(self, on):
        if not on:
            if self.mode == "replay":
                self.stop_all()
            return
        r = self._ready()
        if not r:
            self.replay_sw.set_active(False)
            return
        self.stop_all()
        d, f = r
        q = cap.QUALITY[self.quality.get_active_id() or "high"][1]
        outs = [cap.replay_output(self._sound(), q, int(self.replay_len.get_active_id() or 60))]
        self._run_ff(d, f, outs, "replay")

    def _run_ff(self, d, f, outs, mode):
        preview = self.show_pic.get_active()
        if preview:
            outs = outs + [cap.preview_output()]
        cmd = cap.ffmpeg_cmd(d["node"], f, self._sound(), outs)
        self.ff = cap.popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE if preview else subprocess.DEVNULL,
                            stderr=self._log())
        if preview:
            self.mpv = cap.popen(cap.mpv_cmd(self._title(), self.fs.get_active()), stdin=self.ff.stdout,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.ff.stdout.close()
        self._begin(mode)

    def _sound(self):
        return self.snd_combo.get_active_id() or None

    def _log(self):
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        return open(LOG, "w")

    def _begin(self, mode):
        self.mode = mode
        self.started = time.time()
        if self.hear.get_active() and self._sound():
            cap.loopback_on(self._sound())
        if not self.tick_src:
            self.tick_src = GLib.timeout_add(1000, self._tick)
        self._buttons()
        self.status({"watch": "Watching. Close the picture window or press Stop to end.",
                     "record": f"Recording to {self.rec_path}",
                     "replay": "Instant replay is on: press Save replay after something good."}[mode])

    def stop_all(self):
        was = self.mode
        if self.ff and self.ff.poll() is None:
            try:
                self.ff.stdin.write(b"q")
                self.ff.stdin.flush()
                self.ff.wait(timeout=8)
            except (OSError, subprocess.TimeoutExpired, ValueError):
                self.ff.terminate()
                try:
                    self.ff.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    self.ff.kill()
        if self.mpv and self.mpv.poll() is None:
            self.mpv.terminate()
            try:
                self.mpv.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.mpv.kill()
        self.ff = self.mpv = None
        self.mode = None
        if was == "replay" and not self.saving:
            cap.clear_replay()
        cap.loopback_off()
        if self.replay_sw.get_active():
            self.replay_sw.set_active(False)  # its handler sees mode=None and does nothing
        self._buttons()
        if was == "record" and self.rec_path and os.path.exists(self.rec_path):
            self.status(f"Saved {os.path.basename(self.rec_path)} ({su.human(os.path.getsize(self.rec_path))}).")
        self._fill_recent()

    def doing(self):
        return {"record": ("Recording", "The recording ends here. It's saved."),
                "replay": ("Instant replay", "The last moments are thrown away, unless you pressed Save replay.")}.get(self.mode)

    def shutdown(self):
        if self.mode:
            self.stop_all()

    def _tick(self):
        if not self.mode:
            self.tick_src = None
            return False
        ff_dead = self.ff is not None and self.ff.poll() is not None
        mpv_dead = self.mpv is not None and self.mpv.poll() is not None
        if (self.mode == "watch" and mpv_dead) or ff_dead or (mpv_dead and self.mode in ("record", "replay")):
            quick = time.time() - self.started < 4
            mode = self.mode
            self.stop_all()
            if quick:
                tail = ""
                try:
                    with open(LOG) as f:
                        lines = [ln.strip() for ln in f if ln.strip() and not ln.startswith(("frame=", "size="))]
                    tail = lines[-1] if lines else ""
                except OSError:
                    pass
                busy = "busy" in tail.lower()
                self.status("Couldn't open the card: another app (OBS? a browser tab?) is using it." if busy else
                            "It stopped right away: " + (tail[:160] or "no picture from the card (HDMI plugged in?)"))
            elif mode == "watch":
                self.status("Picture window closed.")
            self.tick_src = None
            return False
        secs = int(time.time() - self.started)
        clock = f"{secs // 3600}:{secs // 60 % 60:02d}:{secs % 60:02d}"
        if self.mode == "record" and self.rec_path:
            size = os.path.getsize(self.rec_path) if os.path.exists(self.rec_path) else 0
            self.rec_l.set_markup(f"<span foreground='#ff7b7f'>●</span> {clock} · {su.human(size)}")
        elif self.mode == "replay":
            self.rec_l.set_text(f"Replay buffer running · {clock}")
        else:
            self.rec_l.set_text("")
        return True

    def _buttons(self):
        have = bool(self._dev() and self._fmt())
        self.watch_btn.set_label("Stop watching" if self.mode == "watch" else "Watch")
        self.rec_btn.set_label("■ Stop recording" if self.mode == "record" else "● Record")
        for b, active in ((self.watch_btn, self.mode == "watch"), (self.rec_btn, self.mode == "record")):
            ctx = b.get_style_context()
            ctx.remove_class("go" if active else "danger")
            ctx.add_class("danger" if active else "go")
            b.set_sensitive(have)
        self.save_btn.set_sensitive(self.mode == "replay")
        if self.mode != "record":
            self.rec_l.set_text("")

    def screenshot(self):
        if self.mpv and self.mpv.poll() is None and cap.mpv_command("screenshot", "video"):
            self.status(f"Screenshot saved in {cap.SHOTS}")
            GLib.timeout_add(800, lambda: (self._fill_recent(), False)[1])
        else:
            self.status("Open the picture first (Watch, or record with the picture showing).")

    def save_replay(self):
        secs = int(self.replay_len.get_active_id() or 60)
        self.status("Saving the replay…")
        self.saving += 1

        def done(r):
            self.saving -= 1
            if self.mode != "replay" and not self.saving:  # switched off meanwhile
                cap.clear_replay()
            ok, msg = r if isinstance(r, tuple) else (False, str(r))
            self.status(f"Replay saved: {os.path.basename(msg)}" if ok else f"Couldn't save the replay: {msg}")
            self._fill_recent()
        su.background(lambda: cap.save_replay(secs), done)

    def _open(self, path):
        os.makedirs(path, exist_ok=True)
        su.run(["xdg-open", path], timeout=3)

    def _fill_recent(self):
        kids = self.recent_box.get_children()
        for c in kids[1:]:
            self.recent_box.remove(c)
        files = cap.recent()
        if not files:
            self.recent_box.pack_start(ui.label("Nothing yet.", "dim"), False, False, 0)
        for p in files:
            r = Gtk.Box(spacing=8)
            icon = "🖼" if p.endswith(".png") else ("⏪" if os.path.basename(p).startswith("Replay") else "🎬")
            r.pack_start(ui.label(f"{icon}  {os.path.basename(p)}"), True, True, 0)
            r.pack_start(ui.label(su.human(os.path.getsize(p)), "dim"), False, False, 0)
            r.pack_end(ui.button("Open", lambda p=p: su.run(["xdg-open", p], timeout=3)), False, False, 0)
            self.recent_box.pack_start(r, False, False, 0)
        self.recent_box.show_all()
