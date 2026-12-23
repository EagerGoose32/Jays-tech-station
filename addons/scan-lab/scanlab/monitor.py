"""Monitor mode, the app's half: starts the root engine (jays-tech-station-netmon monitor), feeds what it hears to
frames.Reader, and moves your internet to another card first if it has to (and back again afterwards)."""
import os
import re
import subprocess
import threading
import time

from gi.repository import GLib

import sysutil as su
import wardrive as wd

from . import frames

HUB = os.path.join(su.HOME, ".local", "share", "wifi-hub", "wifi-hub")
DEAF = 25  # seconds without a single frame before we say something's wrong


# ---------------------------------------------------------------- what the cards can do
_can = {}


def can_monitor(iface):
    """Does this card's driver offer monitor mode? (Asked once per card.)"""
    if iface not in _can:
        phy = su.read(f"/sys/class/net/{iface}/phy80211/name").strip()
        _rc, out, _ = su.run(["iw", "phy", phy, "info"], timeout=5) if phy else (1, "", "")
        m = re.search(r"Supported interface modes:\n((?:\s+\* .*\n)+)", out)
        _can[iface] = bool(m and re.search(r"\* monitor$", m.group(1), re.M))
    return _can[iface]


def stuck():
    """A card left in monitor mode (the PC crashed mid-scan, say), or None."""
    for iface in su.listdir("/sys/class/net"):
        if su.read(f"/sys/class/net/{iface}/type") == "803" and su.exists(f"/sys/class/net/{iface}/phy80211"):
            return iface
    return None


# ---------------------------------------------------------------- keeping you online
def routes(text=None):
    """Interfaces that carry this PC's internet."""
    rows = [l.split() for l in (su.read("/proc/net/route") if text is None else text).splitlines()[1:]]
    return {r[0] for r in rows if len(r) > 7 and r[1] == "00000000" and r[7] == "00000000" and
            su.exists(f"/sys/class/net/{r[0]}/device")}  # real hardware only: a VPN still rides on a card


class Internet:
    """Moves your connection off a card, and puts it back."""

    def __init__(self, hub):
        self.hub = hub        # Wi-Fi Hub's engine if that add-on is installed (it knows how to swap safely)
        self.undo = None      # function that moves it back
        self.undo_cmd = None  # the same as a command, for when the app is closing

    @staticmethod
    def needs(iface):
        """None (nothing to do), the card it can move to, or "" (there's nowhere else: you'd be offline)."""
        r = routes()
        if iface not in r or r - {iface}:
            return None
        return next((i for i, _n, _x in wd.wifi_radios() if i != iface), "")

    def move(self, src, dst, for_good=False):
        """(ok, message). Takes a few seconds: not on the GTK thread. for_good: Wi-Fi Hub should prefer dst from now on."""
        roles = {}
        if self.hub:
            try:
                roles = {i: role for role, i in self.hub.detect().items() if i}
            except Exception as e:  # noqa: BLE001
                print("scan-lab: wifi hub:", e)
        if src in roles and dst in roles:
            ok, msg = self.hub.swap_to(roles[dst], remember=for_good)
            if ok:
                self.undo = lambda: self.hub.swap_to(roles[src], remember=False)
                self.undo_cmd = [HUB, "--use", roles[src]]
            return ok, msg
        _rc, uuid, _ = su.run(["nmcli", "-g", "GENERAL.CON-UUID", "device", "show", src])
        uuid = uuid.strip()
        if not re.fullmatch(r"[0-9a-f-]{36}", uuid):
            return False, "couldn't tell which network you're on"
        _rc, pin, _ = su.run(["nmcli", "-g", "connection.interface-name", "connection", "show", uuid])
        if pin.strip() and pin.strip() != dst:
            return False, "that network is tied to this card in your network settings"
        up = lambda i: ["nmcli", "--wait", "45", "connection", "up", "uuid", uuid, "ifname", i]  # noqa: E731
        su.run(["nmcli", "device", "set", dst, "managed", "yes"])
        time.sleep(3)
        rc, _o, err = su.run(up(dst), timeout=60)
        if rc:
            su.run(up(src), timeout=60)  # never leave you stranded
            return False, err.strip().splitlines()[-1] if err.strip() else "the other card couldn't connect"
        self.undo, self.undo_cmd = (lambda: su.run(up(src), timeout=60)), up(src)
        return True, "moved"


# ---------------------------------------------------------------- the scanner
class MonitorScanner(wd.WifiScanner):
    """Stands in for the ordinary scanner: same start / stop, same kind of networks out, plus on_extras."""

    def __init__(self, iface, interval, bands, on_scan, on_extras, on_state, on_dead, internet=None, move_to=None,
                 offline_ok=False, after=None):
        super().__init__(iface, interval, on_scan, on_state, after=after)
        self.bands, self.on_extras, self.on_state, self.on_dead = bands, on_extras, on_state, on_dead
        self.internet, self.move_to, self.offline_ok = internet, move_to, offline_ok
        self.quitting = False   # the app is closing: whoever set this puts the internet back
        self.mode = "monitor"

    def _tell(self, fn, *a):
        GLib.idle_add(lambda: (fn(*a), False)[1])

    def _run(self):
        problem = ""
        try:
            if self.move_to and Internet.needs(self.iface) is not None:  # still true after waiting our turn?
                self._tell(self.on_state, "Moving your internet to the other card…")
                ok, msg = self.internet.move(self.iface, self.move_to)
                if not ok:
                    problem = f"Your internet couldn't move to the other card ({msg}), so nothing was changed."
                    return
            if not self.stopped:
                problem = self._listen()
        except Exception as e:  # noqa: BLE001 — whatever happens, the lines below must run
            problem = str(e)
        finally:
            if self.internet and self.internet.undo and not self.quitting:
                self._tell(self.on_state, "Moving your internet back…")
                try:
                    self.internet.undo()
                except Exception as e:  # noqa: BLE001
                    print("scan-lab: moving the internet back:", e)
            self._tell(self.on_state, "")
            if not self.stopped:
                self._tell(self.on_dead, problem or "Monitor mode stopped by itself.")

    def _command(self):
        if su.FAKE:
            return ["sh", "-c", 'while cat "$0"; do sleep 1; done', os.path.join(su.FAKE, "monitor.txt")]
        return ["pkexec", su.HELPER, "wifi-monitor", self.iface, self.bands] + (["offline-ok"] if self.offline_ok else [])

    def _listen(self):
        """Read the engine until it ends or we're told to stop. Returns what went wrong, if anything."""
        if not su.FAKE and not os.path.exists(su.HELPER):
            return "The Tech Station helper isn't installed. Run install.sh again."
        self._tell(self.on_state, "Switching the card to monitor mode…")
        self.proc = subprocess.Popen(self._command(), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                     errors="replace", bufsize=1)
        if self.stopped:  # Stop was pressed in that instant
            threading.Thread(target=wd._close, args=(self.proc.stdout,), daemon=True).start()
        reader, err, ready, sent, deaf = frames.Reader(), "", 0, time.time(), False
        try:
            for line in self.proc.stdout:
                if self.stopped:
                    break
                now, w = time.time(), line.split()
                if len(w) == 4 and w[0] == "F":
                    try:
                        reader.frame(frames.unpack(w[3]), int(w[1]), None if w[2] == "-" else int(w[2]), now)
                    except (ValueError, IndexError):  # a damaged frame: skip it
                        pass
                elif len(w) == 3 and w[0] == "S":
                    if ready and not reader.frames and now - ready > DEAF and not deaf:
                        deaf = True
                        self._tell(self.on_state, "Monitor mode is on, but the card hasn't heard anything. Some Linux "
                                                  "versions break monitor mode on this chip: turn it off to scan normally.")
                    if now - sent >= self.interval:
                        sent = now
                        self._hand_over(reader)
                elif line.startswith("@@READY"):
                    ready = now
                    self._tell(self.on_state, f"Monitor mode is on: hopping across {w[-1]} channels.")
                elif line.startswith("@@ERR"):
                    err = line[5:].strip()
                elif line.strip() and not line.startswith("@@"):
                    err = err or line.strip()[:200]
        except ValueError:  # stop() closed the pipe
            pass
        rc = self.proc.wait()
        if rc in (126, 127) and not err:
            return "No password given, so the card was left alone."
        return err

    def _hand_over(self, reader):
        aps, extras = reader.take()
        for n in aps:
            n["auth"] = wd._caps(n.pop("rsn"), n.pop("wpa"), n.pop("privacy"), n.pop("ibss"), n.pop("wps"))
            n["channel"] = wd.freq_to_channel(n["freq"])
        if aps:
            self._emit(aps)
        if extras:
            self._tell(self.on_extras, extras)
