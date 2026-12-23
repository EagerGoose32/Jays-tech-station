"""Network safety: is this network (public Wi-Fi, a hotel, a dorm…) safe to be on right now?"""
from gi.repository import GLib, Gtk

import netcheck as nc
import sysutil as su
import ui

ICON = {"ok": ("✔", "ok"), "info": ("ℹ", "dim"), "warn": ("⚠", "warnc"), "bad": ("✖", "bad")}


class SafetyPage(ui.Page):
    id = "safety"
    title = "Network safety"
    icon = "security-medium"
    poll_ms = 60000

    def __init__(self, app):
        super().__init__(app)
        self.busy = False
        self.wifi = {}
        self.header("Network safety", "Is the network you're on safe right now? Checks the VPN, the network's DNS and "
                                    "router, copycat networks, and what your laptop has open to everyone else on the network.")
        box, b = ui.card()
        row = Gtk.Box(spacing=14)
        self.big = ui.label("Checking…", "big")
        self.sub = ui.label("", "dim", wrap=True)
        row.pack_start(ui.vbox(self.big, self.sub, gap=2), True, True, 0)
        self.again = ui.button("Check again", self.run, "go")
        self.again.set_valign(Gtk.Align.CENTER)
        row.pack_end(self.again, False, False, 0)
        b.pack_start(row, False, False, 0)
        self.body.pack_start(box, False, False, 0)
        self.list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.body.pack_start(self.list, False, False, 0)
        self.body.pack_start(ui.label(
            "Nothing here sends your data anywhere: it looks up one made-up name to test DNS, and asks "
            "NetworkManager whether there's a login page. It re-checks every minute while this page is open.",
            "dim", "small", wrap=True), False, False, 0)

    def refresh(self):
        self.run()

    def run(self):
        if self.busy:
            return
        self.busy = True
        self.again.set_sensitive(False)
        self.big.set_text("Checking…")
        su.background(nc.run_all, self._done)

    def _done(self, res):
        self.busy = False
        self.again.set_sensitive(True)
        if isinstance(res, Exception):
            self.big.set_text("Check failed")
            self.sub.set_text(str(res))
            return
        self.wifi, checks = res
        level, text = nc.verdict(checks)
        self.big.set_markup(f"<span foreground='{ {'ok': '#7ee0a1', 'warn': '#ffcf6e', 'bad': '#ff7b7f'}[level]}'>"
                            f"{ {'ok': '✔', 'warn': '⚠', 'bad': '✖'}[level]}</span>  {GLib.markup_escape_text(text)}")
        net = self.wifi.get("ssid") or "a wired / unknown network"
        problems = sum(1 for c in checks if c["level"] in ("warn", "bad"))
        self.sub.set_text(f"On '{net}'. {len(checks)} checks, {problems} need attention.")
        for c in self.list.get_children():
            self.list.remove(c)
        order = {"bad": 0, "warn": 1, "info": 2, "ok": 3}
        for c in sorted(checks, key=lambda c: order[c["level"]]):
            box, b = ui.card()
            row = Gtk.Box(spacing=12)
            ic, cls = ICON[c["level"]]
            i = ui.label(ic, cls)
            i.get_style_context().add_class("h")
            i.set_valign(Gtk.Align.START)
            row.pack_start(i, False, False, 0)
            row.pack_start(ui.vbox(ui.label(c["title"], "b"), ui.label(c["detail"], "dim", "small", wrap=True),
                                   gap=2), True, True, 0)
            if c.get("fix"):
                label, action = c["fix"]
                btn = ui.button(label, lambda a=action: self.fix(a), *(["go"] if c["level"] in ("bad", "warn") else []))
                btn.set_valign(Gtk.Align.CENTER)
                row.pack_end(btn, False, False, 0)
            b.pack_start(row, False, False, 0)
            self.list.pack_start(box, False, False, 0)
        self.list.show_all()
        self.status(f"Network safety: {text.lower()}.")

    # ------------------------------------------------------------ fixes
    def fix(self, action):
        if action == "vpn":
            for cmd in (["protonvpn-app"], ["proton-vpn-gtk-app"], ["mullvad-vpn"], ["nordvpn-gui"],
                        ["flatpak", "run", "com.protonvpn.www"], ["flatpak", "run", "net.mullvad.MullvadVPN"]):
                if su.have(cmd[0]) and su.run(["sh", "-c", " ".join(cmd) + " >/dev/null 2>&1 &"], timeout=3)[0] == 0:
                    return self.status("Opening your VPN app. Hit Check again once it's connected.")
            return self.status("Couldn't find a VPN app (Proton, Mullvad…); open yours from the app menu.")
        if action == "portal":
            su.run(["xdg-open", "http://neverssl.com"], timeout=3)
            return self.status("Opened a plain page so the network's login page can appear.")
        if action == "gw-accept":
            known = su.conf_get("safety_gw", {}) or {}
            known.pop(self.wifi.get("ssid") or self.wifi.get("con") or "?", None)
            su.conf_set("safety_gw", known)
            return self.run()
        if action == "mac-stable":
            con = self.wifi.get("con")
            if not con or not ui.confirm(self.app.win, "Use a made-up address on this network?",
                                         f"'{con}' will see a made-up (but consistent) address instead of your Wi-Fi "
                                         "card's real one. You'll reconnect for a few seconds, and the network may ask "
                                         "you to click through its login page again.", ok="Change it"):
                return
            rc, out, err = su.run(["nmcli", "con", "modify", con, "802-11-wireless.cloned-mac-address", "stable"])
            if rc != 0:
                return self.status("Couldn't change it: " + (err or out).strip()[:140])
            su.background(lambda: su.run(["nmcli", "con", "up", con], timeout=40), lambda _r: self.run())
            return self.status("Reconnecting with a made-up address…")
        if action in ("firewall", "firewall-off"):
            on = action == "firewall"
            if not on and not ui.confirm(self.app.win, "Turn the firewall off?", "Other devices on this network "
                                         "could then reach anything your laptop has open.", ok="Turn it off",
                                         danger=True):
                return
            self.status("Turning the firewall " + ("on…" if on else "off…"))
            su.background(lambda: su.helper("firewall", "on" if on else "off"),
                          lambda r: (self.status(r[1] if isinstance(r, tuple) else str(r)), self.run()))
