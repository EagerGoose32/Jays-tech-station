"""Privacy: what may go online, what did, and what this PC remembers about where you've been."""
import os
import shutil
import time

from gi.repository import Gtk

import mapview
import places
import privacy as pv
import sysutil as su
import ui
import wardrive as wd
import weather

WITH_SWITCH = [s for s, v in pv.SERVICES.items() if v[3]]
TWINS = {"place": ("wardrive", "online"), "planes": ("scanlab", "sw_planes"), "updates": ("settings", "sw_upd")}


def ago(t):
    d = time.time() - t
    return ("just now" if d < 60 else f"{int(d // 60)} min ago" if d < 3600 else f"{int(d // 3600)} h ago" if d < 86400
            else time.strftime("%b %-d", time.localtime(t)))


class PrivacyPage(ui.Page):
    id = "privacy"
    title = "Privacy"
    icon = "security-high"
    poll_ms = 3000

    def __init__(self, app):
        super().__init__(app)
        self._setting, self._drawn = False, None
        self.header("Privacy", "What Tech Station may send, what it has sent, and what it remembers about where you've been. "
                               "There's no account, no tracking and no statistics.")
        box, b = ui.card()
        self.big, self.sub = ui.label("", "big"), ui.label("", "dim", wrap=True)
        b.pack_start(self.big, False, False, 0)
        b.pack_start(self.sub, False, False, 0)
        self.mode = ui.combo(pv.MODES, pv.mode(), self._mode)
        b.pack_start(ui.setting_row("Tech Station may go online", self.mode,
                                    "\"Never\" shuts everything below. \"Only while my VPN is on\" checks before every request."),
                     False, False, 0)
        self.body.pack_start(box, False, False, 0)

        box, b = ui.card("What can go online", "Whoever answers also sees your internet address, like any website does. A VPN "
                                               "hides that.")
        self.sw = {}
        for s in WITH_SWITCH:
            name, who, what, _k, _d = pv.SERVICES[s]
            self.sw[s] = ui.switch(pv.switched_on(s), lambda on, s=s: self._switch(s, on))
            b.pack_start(ui.setting_row(name, self.sw[s], f"Asks {who}. They get: {what[:1].lower()}{what[1:]}"), False, False, 0)
        b.pack_start(ui.label("Only when you use them", "b"), False, False, 0)
        for s, (name, who, what, key, _d) in pv.SERVICES.items():
            if not key:
                b.pack_start(ui.label(f"{name}: {who}. {what}", "dim", "small", wrap=True), False, False, 0)
        self.body.pack_start(box, False, False, 0)

        box, b = ui.card("Places this PC knows", "Mark your spot once and it's recognised by the Wi-Fi around it, without asking "
                                                 "anyone. Kept in one file only you can read, with router addresses scrambled.")
        self.places = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        b.pack_start(self.places, False, False, 0)
        b.pack_start(ui.hbox(ui.button("Forget where I've been", self._wipe, "danger",
                                       tip="Places, saved spot, weather town, remembered lookups, headphone locations and map pictures")),
                     False, False, 0)
        self.body.pack_start(box, False, False, 0)

        box, b = ui.card("What went out", "Since you opened Tech Station. This list is never saved.")
        self.log = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        b.pack_start(self.log, False, False, 0)
        self.body.pack_start(box, False, False, 0)
        self.body.pack_start(ui.label(
            "This covers everything Tech Station asks for itself. It isn't a firewall: links open in your browser, updates and "
            "add-on installs download in a terminal, programs you launch from here make their own connections, and Linux still "
            "checks for a login page when you join a network.", "dim", "small", wrap=True), False, False, 0)

    def _mode(self, v):
        if not self._setting:
            su.conf_set("net_mode", v)
            self.refresh()

    def _switch(self, s, on):
        if self._setting:
            return
        page, attr = TWINS.get(s, ("", ""))
        twin = next((getattr(p, attr, None) for p in self.app.pages if getattr(p, "id", "") == page), None)
        if twin is not None:
            twin.set_active(on)  # that page has the same switch, and does whatever comes with it
        su.conf_set(pv.SERVICES[s][3], on)
        self.refresh()

    def refresh(self):
        self._setting = True
        self.mode.set_active_id(pv.mode())
        for s, w in self.sw.items():
            w.set_active(pv.switched_on(s))
        self._setting = False
        m, on = pv.mode(), [pv.SERVICES[s][0].lower() for s in WITH_SWITCH if pv.switched_on(s)]
        if m == "off":
            big, sub = "Nothing goes out", "Everything still works that doesn't need the internet, including knowing where you are."
        elif m == "vpn" and not pv.vpn_on():
            big, sub = "Waiting for your VPN", "Your VPN is off (or leaking), so nothing goes out until it's back."
        else:
            big = "Through your VPN only" if m == "vpn" else "Only what you switched on"
            sub = f"Allowed by itself: {', '.join(on)}." if on else "Nothing goes out by itself."
        self.big.set_text(big)
        self.sub.set_text(sub)
        known, went = places.all_places(), [dict(e) for e in pv.LOG]
        key = ([(p["lat"], p["lon"], p["routers"], ago(p["last"])) for p in known],
               [(e["host"], e["times"], ago(e["last"])) for e in went])
        if key != self._drawn:
            self._drawn = key
            self._fill(known, went)

    def _fill(self, known, went):
        for box in (self.places, self.log):
            for c in box.get_children():
                box.remove(c)
        for i, p in enumerate(known, 1):
            text = f"Place {i} · {p['routers']} router{'' if p['routers'] == 1 else 's'} · last here {ago(p['last'])}"
            row = ui.hbox(ui.vbox(ui.label(text), ui.label(f"Learned: {p['how']}", "dim", "small"), gap=1),
                          ui.button("Show on the map", lambda p=p: self._show(p)),
                          ui.button("Forget", lambda p=p: (places.forget(p["lat"], p["lon"]), self.refresh())), expand_first=True)
            self.places.pack_start(row, False, False, 0)
        if not known:
            self.places.pack_start(ui.label("None yet. Use \"Set my spot\" in Scan Lab.", "dim"), False, False, 0)
        for e in sorted(went, key=lambda e: -e["last"]):
            times = f" · {e['times']} times" if e["times"] > 1 else ""
            self.log.pack_start(ui.label(f"{pv.SERVICES[e['service']][0]} → {e['host']}{times} · {ago(e['last'])}", "small"),
                                False, False, 0)
        if not went:
            self.log.pack_start(ui.label("Nothing at all.", "ok"), False, False, 0)
        self.places.show_all()
        self.log.show_all()

    def _show(self, p):
        page = next((q for q in self.app.pages if getattr(q, "id", "") == "wardrive"), None)
        if page:
            self.app.open_page("wardrive")
            page.show_spot(p["lat"], p["lon"], 150, "A place this PC knows.")

    def _wipe(self):
        if not ui.confirm(self.app.win, "Forget where you've been?",
                          "Deletes the places this PC knows, your saved spot, your weather town, remembered location lookups, where your headphones "
                          "were last seen, and saved map pictures. Your wardriving runs stay: delete those on the Wardriving page. "
                          "This can't be undone.", ok="Forget it all", danger=True):
            return
        self.status(forget_everything())
        lab = next((q for q in self.app.pages if getattr(q, "id", "") == "scanlab"), None)
        if lab is not None:
            lab.place = None
        self.refresh()


def forget_everything():
    places.forget()
    su.conf_set("wd_home", None)
    weather.forget()
    su.conf_set("headphones_seen", {})
    if os.path.exists(wd.DB_PATH):
        db = wd.connect()
        try:
            db.execute("DELETE FROM geocache")
            db.commit()
        finally:
            db.close()
    shutil.rmtree(mapview.CACHE, ignore_errors=True)
    return "Forgotten. This PC no longer knows where you've been."
