"""Which equalizer / sound effects app the Audio page works with (no window code here).

JamesDSP and Easy Effects can be driven from here: presets, and effects on/off. Any other installed app can be picked too;
Tech Station then just opens it. To teach it another one, subclass EqApp and add it to KNOWN.

The choice is saved as "eq_app": "auto" (whichever is running, or else installed), "none", a KNOWN id, or "app:<desktop file>".
"""
import glob
import os
import subprocess

from gi.repository import Gio

import sysutil as su

AUTO, NONE, OTHER = "auto", "none", "app:"
FLATPAK_DIRS = ("/var/lib/flatpak/app", os.path.join(su.HOME, ".local/share/flatpak/app"))


class EqApp:
    """One effects app. Everything but the names is optional."""
    id = name = ""
    binary = flatpak = ""     # how to start it: a command, or a Flathub id
    sinks = ()                # the "outputs" it adds while it's on; apps play into these
    desktops = ()             # its .desktop files, so picking it from the full app list finds this class
    can_presets = can_save = can_switch = False

    def command(self):
        """['jamesdsp'] / ['flatpak', 'run', …] / None if it isn't installed."""
        if self.binary and su.have(self.binary):
            return [self.binary]
        if self.flatpak and any(os.path.isdir(os.path.join(d, self.flatpak)) for d in FLATPAK_DIRS):
            return ["flatpak", "run", self.flatpak]
        return None

    def run(self, *args):
        return su.run([*(self.command() or [self.binary]), *args], timeout=15)

    def running(self, sinks):
        """Is it on? sinks: the names of every output right now."""
        return any(s in self.sinks for s in sinks)

    def open(self):
        """Start it, or bring its window up. Returns "" or what went wrong."""
        return start(self.command() or [self.binary])

    # These talk to the app, so only call them while it's running (and not from the window's thread).
    def presets(self):
        return []

    def load(self, name):
        """Returns "" or what went wrong."""
        return "It can't do that from here."

    def save(self, name):
        return "It can't do that from here."

    def effects_on(self):
        """True / False, or None if it won't say."""
        return None

    def set_effects(self, on):
        pass


def start(cmd):
    if su.FAKE:
        return ""
    try:
        subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)  # it stays open when Tech Station closes
    except OSError as e:
        return str(e)
    return ""


def problem(res):
    """run()'s answer as "" or an error to show."""
    rc, out, err = res
    return "" if rc == 0 else ((err.strip() or out.strip()).splitlines() or [f"it stopped with code {rc}"])[-1]


class JamesDsp(EqApp):
    id, name = "jamesdsp", "JamesDSP"
    binary, flatpak = "jamesdsp", "me.timschneeberger.jdsp4linux"
    sinks = ("jamesdsp_sink",)
    desktops = ("jamesdsp.desktop", "me.timschneeberger.jdsp4linux.desktop", "me.timschneeberger.jdsp4linux.pulse.desktop")
    can_presets = can_save = can_switch = True

    def run(self, *args):
        return super().run("--silent", *args)

    def presets(self):
        out = self.run("--list-presets")[1]
        return [x.strip() for x in out.splitlines() if x.strip() and not x.startswith(("[", "Usage"))]

    def load(self, name):
        return problem(self.run("--load-preset", name))

    def save(self, name):
        return problem(self.run("--save-preset", name))

    def effects_on(self):
        return {"true": True, "false": False}.get(self.run("--get", "master_enable")[1].strip())

    def set_effects(self, on):
        self.run("--set", f"master_enable={'true' if on else 'false'}")


class EasyEffects(EqApp):
    id, name = "easyeffects", "Easy Effects"
    binary, flatpak = "easyeffects", "com.github.wwmm.easyeffects"
    sinks = ("easyeffects_sink",)
    desktops = ("com.github.wwmm.easyeffects.desktop",)
    can_presets = can_switch = True  # it has no command for saving one

    def presets(self):
        """Read from its folders: 'easyeffects --presets' prints them differently in every version, and translated."""
        box = os.path.join(su.HOME, ".var/app", self.flatpak)
        places = [os.path.join(su.HOME, ".local/share"), os.path.join(su.HOME, ".config"),   # version 8, then 7
                  os.path.join(box, "data"), os.path.join(box, "config")]
        cmd = self.command() or []
        places = places[2:] if cmd[:1] == ["flatpak"] else places[:2]
        names = {os.path.basename(f)[:-len(".json")]
                 for p in places for f in glob.glob(os.path.join(p, "easyeffects", "output", "*.json"))}
        return sorted(names, key=str.lower)

    def load(self, name):
        return problem(self.run("--load-preset", name))

    def effects_on(self):
        # it answers for "bypass", the opposite of on. Off is 0 in version 7 and 2 in version 8
        return {"1": False, "0": True, "2": True}.get(self.run("--bypass", "3")[1].strip())

    def set_effects(self, on):
        self.run("--bypass", "2" if on else "1")


class PulseEffects(EqApp):
    """Easy Effects' old name, still around on older systems. Opened from here, nothing more."""
    id, name = "pulseeffects", "PulseEffects"
    binary, flatpak = "pulseeffects", "com.github.wwmm.pulseeffects"
    sinks = ("pulseeffects_sink", "PulseEffects_apps")
    desktops = ("com.github.wwmm.pulseeffects.desktop",)


KNOWN = [JamesDsp(), EasyEffects(), PulseEffects()]  # in the order "Automatic" prefers them
SINKS = {s: a for a in KNOWN for s in a.sinks}


class OtherApp(EqApp):
    """Anything else from the menu."""

    def __init__(self, info):
        self.info = info
        self.id, self.name = OTHER + info.get_id(), info.get_display_name()

    def command(self):
        return [self.info.get_id()]

    def open(self):
        if su.FAKE:
            return ""
        try:
            self.info.launch([], None)
        except Exception as e:  # noqa: BLE001  (GLib.Error, or a broken .desktop file)
            return str(e)
        return ""


# ------------------------------------------------------------------ what's here, and which one is picked
def menu_apps():
    """Every app in the menu, by name."""
    return sorted((a for a in Gio.AppInfo.get_all() if a.get_id() and a.should_show()),
                  key=lambda a: a.get_display_name().lower())


def from_desktop(desktop_id):
    """The EqApp for a .desktop file, or None if it's been uninstalled."""
    for a in KNOWN:
        if desktop_id in a.desktops:
            return a
    info = next((i for i in Gio.AppInfo.get_all() if i.get_id() == desktop_id), None)
    return OtherApp(info) if info else None


def is_equalizer(info):
    """Does the app itself say it's an equalizer? ("Equalizer" is a standard menu category)"""
    get = getattr(info, "get_categories", None)
    return "Equalizer" in ((get() if get else "") or "").split(";")


def installed():
    """The effects apps on this PC: ones Tech Station knows, then others that call themselves equalizers."""
    known = [a for a in KNOWN if a.command()]
    names = {d for a in KNOWN for d in a.desktops}
    return known + [OtherApp(i) for i in menu_apps() if is_equalizer(i) and i.get_id() not in names]


def running(sinks):
    return [a for a in KNOWN if a.running(sinks)]


def choice():
    v = su.conf_get("eq_app", AUTO)
    return v if isinstance(v, str) and v else AUTO


def choose(value):
    su.conf_set("eq_app", value)


def automatic(sinks, here):
    """Whichever is on right now, or else the first one installed."""
    return next(iter(running(sinks) or here), None)


def current(sinks, here):
    """The app to use, or None (nothing found, uninstalled, or switched off). here: installed(), so a page can ask once and reuse it."""
    c = choice()
    if c == AUTO:
        return automatic(sinks, here)
    if c.startswith(OTHER):
        return next((a for a in here if a.id == c), None) or from_desktop(c[len(OTHER):])
    return next((a for a in KNOWN if a.id == c and (a.command() or a.running(sinks))), None)
