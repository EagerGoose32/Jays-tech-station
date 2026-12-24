"""Opening your VPN app, however it was installed (a package, Flatpak…): whatever the app menu would start.
Nothing here connects or changes anything."""
import re
import shlex
import subprocess
import tempfile

from gi.repository import Gio

import sysutil as su

# in the order they're picked, if there are several. Matched against the menu entry's file name and its title
KNOWN = [re.compile(p, re.I) for p in (r"proton[ ._-]?vpn", r"mullvad", r"nordvpn", r"surfshark", r"expressvpn", r"windscribe", r"\bivpn",
                                       r"private internet access|piavpn", r"airvpn|\beddie\b", r"cyberghost", r"tunnelbear", r"openvpn")]
NETWORK_SETTINGS = (["cinnamon-settings", "network"], ["gnome-control-center", "network"], ["nm-connection-editor"])


def find():
    """The VPN app's menu entry, or None."""
    menu = [a for a in Gio.AppInfo.get_all() if a.get_id() and a.should_show()]
    for known in KNOWN:
        for a in menu:
            if known.search(a.get_id()) or known.search(a.get_display_name()):
                return a
    return None


def command(info):
    """What the menu entry runs, without the placeholders for files (%U…)."""
    try:
        words = shlex.split(info.get_commandline() or "")
    except ValueError:
        return []
    return [w for w in words if not re.fullmatch(r"%[a-zA-Z]", w)]


def start(cmd, wait=5):
    """Start it and watch the first few seconds. "" if it's fine, or else what went wrong. (Not on the GTK thread: it waits.)"""
    if su.FAKE:
        return ""
    with tempfile.TemporaryFile() as err:
        try:
            p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=err,
                                 start_new_session=True)  # it stays open when Tech Station closes
            rc = p.wait(wait)
        except subprocess.TimeoutExpired:
            return ""  # still running, as an app should
        except (OSError, IndexError) as e:
            return str(e)
        if rc == 0:  # it was open already, and that one comes to the front
            return ""
        err.seek(0)
        said = [x.strip() for x in err.read().decode("utf-8", "replace").splitlines() if x.strip()]
        return said[-1][:200] if said else f"it stopped with code {rc}"


def open_it():
    """Open the VPN app, or Linux's network settings if there's none. Returns (worked, what to say)."""
    info = find()
    if info:
        name, problem = info.get_display_name(), start(command(info))
        if problem:
            return False, f"{name} wouldn't open: {problem}. Try it from the app menu."
        return True, f"{name} is open. Connect there, then hit Check again."
    for cmd in NETWORK_SETTINGS:
        if su.have(cmd[0]) and not start(cmd, wait=2):
            return True, "There's no VPN app in your menu, so here are Linux's own network settings. VPNs set up without an app are there."
    return False, "Couldn't find a VPN app. If you have one, open it from the app menu."
