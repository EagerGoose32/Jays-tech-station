"""Restart into…: Windows (or Windows Safe Mode, or the BIOS) for ONE start only.
The start after that is Linux again, and Tech Station takes Windows back out of Safe Mode
automatically the next time Linux starts."""
import json

from gi.repository import Gtk

import sysutil as su
import ui

MARK = "/etc/jays-tech-station/windows-safeboot.json"

CHOICES = [
    ("normal", "🪟", "Windows", "Normal Windows, just this once. Handy for games that only run on Windows.", "go"),
    ("safe", "🛡", "Windows Safe Mode (no networking)",
     "Bare-minimum Windows with no network at all: nothing can phone home or download anything. Good for "
     "cleaning malware or undoing a bad driver.", None),
    ("safe-net", "🌐", "Windows Safe Mode with networking",
     "Bare-minimum Windows, but with internet, for downloading a fix or a driver.", None),
    ("safe-cmd", "⌨", "Windows Safe Mode with Command Prompt",
     "No desktop, just a command prompt, and no networking. For the stuff Explorer can't do.", None),
    ("firmware", "⚙", "BIOS / UEFI setup",
     "Straight into the firmware setup screen (boot order, virtualization, fan settings…) without mashing F2 / F10 / Del.", None),
]


def efi_state():
    """(windows entry number, boot-next number) from efibootmgr (no password needed)."""
    rc, out, _ = su.run(["efibootmgr"], timeout=5)
    win, nxt = None, None
    for line in out.splitlines():
        if line.startswith("BootNext:"):
            nxt = line.split(":", 1)[1].strip()
        elif "windows boot manager" in line.lower() and line.startswith("Boot"):
            win = line[4:8]
    return win, nxt, rc == 0


def pending_safe():
    try:
        with open(MARK) as f:
            return json.load(f).get("mode")
    except (OSError, ValueError):
        return None


def restart_into(parent, mode, say):
    """Shared by the page and the tray. Returns nothing; reports through say()."""
    name = next(c[2] for c in CHOICES if c[0] == mode)
    d = ui.question(parent, f"Restart into {name}?")
    extra = ""
    if mode.startswith("safe"):
        extra = ("\n\nTo leave Safe Mode, just restart: you'll come back to Linux, and Tech Station switches Windows "
                 "back to normal on its own.")
    app = getattr(parent, "app", None)
    busy = app.doing() if app else []
    if busy:
        stick = any("stick" in then for _what, then in busy)  # (quitting doesn't stop those, restarting does)
        extra += "\n\n⚠ Still running: " + ", ".join(what for what, _then in busy) + ". Restarting now cuts that off" + (
            " and leaves the stick half-written." if stick else ".")
    d.format_secondary_text("Only for the next start; the one after that is Linux again. Save your work first." + extra)
    d.add_button("Cancel", Gtk.ResponseType.CANCEL)
    if mode != "firmware":  # that one can't be saved for later
        d.add_button("Set it, restart later", 1)
    ui.cls(d.add_button("Restart now", Gtk.ResponseType.OK), "go")
    r = d.run()
    d.destroy()
    if r not in (1, Gtk.ResponseType.OK):
        return
    now = r == Gtk.ResponseType.OK
    if mode == "firmware":
        rc, out, err = su.run(["systemctl", "reboot", "--firmware-setup"], timeout=10)
        if rc != 0:
            say("Couldn't restart into the BIOS: " + (err or out).strip()[:150])
        return
    ok, msg = su.helper("boot-windows", mode)
    say(msg)
    if ok and now:
        su.run(["systemctl", "reboot"], timeout=10)


class BootPage(ui.Page):
    id = "boot"
    title = "Restart into…"
    icon = "system-reboot"
    poll_ms = 5000

    def __init__(self, app):
        super().__init__(app)
        self.header("Restart into…", "Start Windows, Windows Safe Mode or the BIOS just once. The start after that "
                                     "is Linux again, nothing to undo.")
        self.state = ui.label("", "note", wrap=True)
        self.body.pack_start(self.state, False, False, 0)
        self.buttons = {}
        for mode, emoji, name, desc, style in CHOICES:
            box, b = ui.card()
            row = Gtk.Box(spacing=14)
            em = ui.label(emoji, "big")
            row.pack_start(em, False, False, 0)
            row.pack_start(ui.vbox(ui.label(name, "h"), ui.label(desc, "dim", "small", wrap=True), gap=2), True, True, 0)
            btn = ui.button("Restart into this", lambda m=mode: restart_into(self.app.win, m, self._said),
                            *( [style] if style else []))
            btn.set_valign(Gtk.Align.CENTER)
            row.pack_end(btn, False, False, 0)
            self.buttons[mode] = btn
            b.pack_start(row, False, False, 0)
            self.body.pack_start(box, False, False, 0)
        row = Gtk.Box(spacing=8)
        self.cancel = ui.button("Cancel the one-time start", self.cancel_next)
        row.pack_start(self.cancel, False, False, 0)
        self.unsafe = ui.button("Take Windows out of Safe Mode now", self.clear_safe,
                                tip="Normally automatic. Use this if you started Windows from the boot menu and "
                                    "it was stuck in Safe Mode.")
        row.pack_start(self.unsafe, False, False, 0)
        self.body.pack_start(row, False, False, 0)
        self.body.pack_start(ui.label(
            "How it works: the firmware's one-time 'BootNext' setting picks Windows for a single start. Safe Mode is "
            "the same switch Windows' own 'bcdedit /set safeboot' flips; Tech Station backs the setting file up first, "
            "checks the change, and flips it back the next time Linux starts. If Windows uses BitLocker, the Safe "
            "Mode options refuse (changing them from outside can ask for the recovery key). If your PC ever ignores "
            "the one-time start and boots Linux anyway, pick Windows from the boot menu instead.",
            "dim", "small", wrap=True), False, False, 0)

    def _said(self, msg):
        self.status(msg)
        self.refresh()

    def refresh(self):
        win, nxt, ok = efi_state()
        safe = pending_safe()
        if not ok:
            self.state.set_text("Couldn't read the firmware boot entries (efibootmgr missing, or not booted in UEFI "
                                "mode).")
        elif not win:
            self.state.set_text("No Windows Boot Manager entry in the firmware, so the Windows options won't work. "
                                "BIOS setup still does.")
        else:
            parts = []
            if nxt and nxt == win:
                parts.append("Next start: Windows" + ({"minimal": " Safe Mode (no networking)",
                                                       "network": " Safe Mode with networking",
                                                       "cmd": " Safe Mode with Command Prompt"}.get(safe, "")) +
                             ", just once.")
            elif safe:
                parts.append("Windows is set to Safe Mode; Tech Station switches it back next time Linux starts.")
            else:
                parts.append("Ready. Next start: Linux, as usual.")
            self.state.set_text(" ".join(parts))
        for mode, btn in self.buttons.items():
            btn.set_sensitive(bool(win) or mode == "firmware")
        self.cancel.set_visible(bool(nxt) or bool(safe))
        self.unsafe.set_visible(bool(safe))

    def cancel_next(self):
        ok, msg = su.helper("boot-cancel")
        self._said(msg)

    def clear_safe(self):
        ok, msg = su.helper("windows-safeboot-clear")
        self._said(msg)
