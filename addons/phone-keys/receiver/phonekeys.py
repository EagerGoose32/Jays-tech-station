#!/usr/bin/env python3
"""
Phone Keys - receiver for your Linux PC

Takes keyboard, touchpad and media-key input from the Phone Keys
Android app and turns it into real input via /dev/uinput.

Transports (all need the same PIN):
  * Bluetooth RFCOMM  - on by default, never touches any IP network
  * USB (adb reverse) - on by default, listens on 127.0.0.1 only
  * Wi-Fi             - "hotspot" mode by default: listens ONLY on the
                        private hotspot your PC hosts (10.42.x.x), never on
                        the network you're on (public Wi-Fi etc). "lan" mode is opt-in.

Usage:
  phonekeys run            start the receiver (autostart does this)
  phonekeys status         PIN, modes, what it's listening on
  phonekeys pin            show the PIN
  phonekeys new-pin        make a new PIN (phones must re-enter it)
  phonekeys wifi off|hotspot|lan
  phonekeys bt on|off
  phonekeys usb on|off
  phonekeys restart | stop
"""

import argparse
import ipaddress
import json
import logging
import os
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time

VERSION = "1.0.1"
APP = "phone-keys"
HOME = os.path.expanduser("~")
CONF_DIR = os.path.join(HOME, ".config", APP)
CONF_PATH = os.path.join(CONF_DIR, "config.json")
STATE_DIR = os.path.join(HOME, ".cache", APP)
STATUS_PATH = os.path.join(STATE_DIR, "status.json")
PID_PATH = os.path.join(STATE_DIR, "receiver.pid")
LOG_PATH = os.path.join(STATE_DIR, "receiver.log")

PORT = 47010
BT_CHANNEL = 22
BT_UUID = "8f3c2a6e-4b1d-4e8a-9c2f-6d0b5a7e1c44"

DEFAULTS = {
    "pin": None,
    "port": PORT,
    "bt": True,
    "bt_channel": BT_CHANNEL,
    "usb": True,
    "wifi": "hotspot",                 # off | hotspot | lan
    "hotspot_nets": ["10.42.0.0/16"],  # NetworkManager "shared" hotspot range
    "notify": True,
}

MAX_LINE = 65536
MAX_TEXT = 4096
FAILS_PER_PEER = 5
PEER_LOCK_SECS = 300
GLOBAL_FAILS = 20
GLOBAL_WINDOW = 600
GLOBAL_LOCK_SECS = 600

log = logging.getLogger(APP)


# --------------------------------------------------------------------------
# config
# --------------------------------------------------------------------------

class ConfigError(Exception):
    """The settings can't be read or saved right now. The file is left as it was."""


def load_config(known=None):
    """The settings, with a new PIN if there is none yet. A damaged file is kept next to the new one, which starts with what's
    in known. A ConfigError if the file is there but can't be read: a new PIN then would lock your phones out."""
    cfg = dict(DEFAULTS)
    try:
        with open(CONF_PATH) as f:
            got = json.load(f)
        if not isinstance(got, dict):
            raise ValueError("not a list of settings")
        cfg.update(got)
    except FileNotFoundError:
        pass
    except OSError as e:
        raise ConfigError(f"Can't read your Phone Keys settings right now ({e.strerror or e}). They're left as they are.") from e
    except ValueError:
        try:
            kept = keep_damaged()
        except OSError as e:
            raise ConfigError(f"Your Phone Keys settings are damaged, and a copy can't be kept ({e.strerror or e}).") from e
        cfg.update(known or {"pin": new_pin_value()})
        save_config(cfg)
        said = "" if known else f" Phone Keys started over with a new PIN: {cfg['pin']}"
        print(f"The settings file was damaged. It's kept as {kept}.{said}", file=sys.stderr)
        log.info("settings file damaged, kept as %s", kept)  # the line above says it already
    if not cfg.get("pin") or not str(cfg["pin"]).isdigit():
        cfg["pin"] = new_pin_value()
        save_config(cfg)
    return cfg


def keep_damaged():
    changed = time.strftime("%Y-%m-%d-%H%M%S", time.localtime(os.stat(CONF_PATH).st_mtime))
    n = 1
    while True:
        kept = f"{CONF_PATH}.damaged-{changed}" + (f"-{n}" if n > 1 else "")
        try:
            os.link(CONF_PATH, kept)
            return kept
        except FileExistsError:
            if os.path.samefile(CONF_PATH, kept):  # kept already, but the save after it didn't work
                return kept
            n += 1


def save_config(cfg):
    try:
        os.makedirs(CONF_DIR, exist_ok=True)
        tmp = CONF_PATH + ".tmp"
        with open(tmp, "w") as f:
            json.dump(cfg, f, indent=2)
        os.chmod(tmp, 0o600)
        os.replace(tmp, CONF_PATH)
    except OSError as e:
        raise ConfigError(f"Can't save your Phone Keys settings ({e.strerror or e}). They're left as they were.") from e


def new_pin_value():
    return "".join(secrets.choice("0123456789") for _ in range(6))


# --------------------------------------------------------------------------
# input injection (uinput)
# --------------------------------------------------------------------------

# US layout: char -> (key name without KEY_, needs shift)
CHAR_MAP = {" ": ("SPACE", 0), "\n": ("ENTER", 0), "\t": ("TAB", 0),
            "-": ("MINUS", 0), "_": ("MINUS", 1), "=": ("EQUAL", 0), "+": ("EQUAL", 1),
            "[": ("LEFTBRACE", 0), "{": ("LEFTBRACE", 1), "]": ("RIGHTBRACE", 0), "}": ("RIGHTBRACE", 1),
            "\\": ("BACKSLASH", 0), "|": ("BACKSLASH", 1), ";": ("SEMICOLON", 0), ":": ("SEMICOLON", 1),
            "'": ("APOSTROPHE", 0), '"': ("APOSTROPHE", 1), "`": ("GRAVE", 0), "~": ("GRAVE", 1),
            ",": ("COMMA", 0), "<": ("COMMA", 1), ".": ("DOT", 0), ">": ("DOT", 1),
            "/": ("SLASH", 0), "?": ("SLASH", 1),
            "!": ("1", 1), "@": ("2", 1), "#": ("3", 1), "$": ("4", 1), "%": ("5", 1),
            "^": ("6", 1), "&": ("7", 1), "*": ("8", 1), "(": ("9", 1), ")": ("0", 1)}
for _c in "abcdefghijklmnopqrstuvwxyz":
    CHAR_MAP[_c] = (_c.upper(), 0)
    CHAR_MAP[_c.upper()] = (_c.upper(), 1)
for _d in "0123456789":
    CHAR_MAP[_d] = (_d, 0)

MODS = {"CTRL": "LEFTCTRL", "ALT": "LEFTALT", "SHIFT": "LEFTSHIFT", "SUPER": "LEFTMETA",
        "ALTGR": "RIGHTALT"}

NAMED_KEYS = ["ESC", "TAB", "ENTER", "BACKSPACE", "DELETE", "INSERT", "SPACE",
              "UP", "DOWN", "LEFT", "RIGHT", "HOME", "END", "PAGEUP", "PAGEDOWN",
              "SYSRQ", "PAUSE", "CAPSLOCK", "MENU", "COMPOSE"] + [f"F{i}" for i in range(1, 13)]

MEDIA_KEYS = ["PLAYPAUSE", "NEXTSONG", "PREVIOUSSONG", "STOPCD", "VOLUMEUP", "VOLUMEDOWN", "MUTE"]

MOUSE_BUTTONS = {"left": "BTN_LEFT", "right": "BTN_RIGHT", "middle": "BTN_MIDDLE"}

REL_WHEEL_HI_RES = 0x0b
REL_HWHEEL_HI_RES = 0x0c


class Injector:
    """Owns the two virtual devices. All calls are serialized by a lock."""

    def __init__(self):
        from evdev import UInput, ecodes as e  # python3-evdev
        self.e = e
        self.lock = threading.Lock()
        keys = set()
        for name, _ in CHAR_MAP.values():
            keys.add(getattr(e, "KEY_" + name))
        for name in NAMED_KEYS + MEDIA_KEYS + list(MODS.values()):
            keys.add(getattr(e, "KEY_" + name))
        self.kbd = UInput({e.EV_KEY: sorted(keys)}, name="Phone Keys keyboard")
        self.mouse = UInput({
            e.EV_KEY: [e.BTN_LEFT, e.BTN_RIGHT, e.BTN_MIDDLE],
            e.EV_REL: [e.REL_X, e.REL_Y, e.REL_WHEEL, e.REL_HWHEEL,
                       REL_WHEEL_HI_RES, REL_HWHEEL_HI_RES],
        }, name="Phone Keys touchpad")
        self.wheel_acc = 0
        self.hwheel_acc = 0
        self.xdotool = shutil.which("xdotool")

    def close(self):
        for d in (self.kbd, self.mouse):
            try:
                d.close()
            except Exception:
                pass

    # -- keyboard ---------------------------------------------------------
    def _code(self, name):
        return getattr(self.e, "KEY_" + name)

    def _tap(self, codes_down, code):
        k, e = self.kbd, self.e
        for c in codes_down:
            k.write(e.EV_KEY, c, 1)
        k.write(e.EV_KEY, code, 1)
        k.syn()
        k.write(e.EV_KEY, code, 0)
        for c in reversed(codes_down):
            k.write(e.EV_KEY, c, 0)
        k.syn()

    def key(self, name, mods=()):
        mod_codes = []
        for m in mods:
            m = str(m).upper()
            if m in MODS:
                mod_codes.append(self._code(MODS[m]))
        name = str(name)
        if len(name) == 1 and name in CHAR_MAP:
            kname, shift = CHAR_MAP[name]
            if shift and self._code("LEFTSHIFT") not in mod_codes:
                mod_codes.append(self._code("LEFTSHIFT"))
        else:
            kname = name.upper()
            if kname not in NAMED_KEYS and kname not in MEDIA_KEYS:
                raise ValueError("key not allowed: " + name)
        with self.lock:
            self._tap(mod_codes, self._code(kname))

    def text(self, s):
        s = s[:MAX_TEXT]
        with self.lock:
            buf = ""
            for ch in s:
                if ch == "\r":
                    continue
                if ch in CHAR_MAP:
                    if buf:
                        self._unicode(buf)
                        buf = ""
                    kname, shift = CHAR_MAP[ch]
                    self._tap([self._code("LEFTSHIFT")] if shift else [], self._code(kname))
                    if len(s) > 1:
                        time.sleep(0.002)  # long pastes: don't outrun the desktop
                else:
                    buf += ch
            if buf:
                self._unicode(buf)

    def _unicode(self, s):
        """Non-ASCII (emoji, accents). xdotool on X11, else GTK's Ctrl+Shift+U."""
        if self.xdotool and os.environ.get("DISPLAY"):
            try:
                subprocess.run([self.xdotool, "type", "--clearmodifiers", "--delay", "8", "--", s],
                               timeout=10, check=False)
                return
            except Exception as ex:
                log.warning("xdotool failed: %s", ex)
        ctrl, shift = self._code("LEFTCTRL"), self._code("LEFTSHIFT")
        for ch in s:
            self._tap([ctrl, shift], self._code("U"))
            for hexd in format(ord(ch), "x"):
                self._tap([], self._code(hexd.upper()))
            self._tap([], self._code("SPACE"))

    def media(self, name):
        name = str(name).upper()
        if name not in MEDIA_KEYS:
            raise ValueError("media key not allowed: " + name)
        with self.lock:
            self._tap([], self._code(name))

    # -- mouse ------------------------------------------------------------
    def move(self, dx, dy):
        dx, dy = int(max(-2000, min(2000, dx))), int(max(-2000, min(2000, dy)))
        if not dx and not dy:
            return
        m, e = self.mouse, self.e
        with self.lock:
            if dx:
                m.write(e.EV_REL, e.REL_X, dx)
            if dy:
                m.write(e.EV_REL, e.REL_Y, dy)
            m.syn()

    def scroll(self, v=0, h=0):
        """v/h are hi-res units: 120 = one wheel notch. +v = up, +h = right."""
        v, h = int(max(-2400, min(2400, v))), int(max(-2400, min(2400, h)))
        m, e = self.mouse, self.e
        with self.lock:
            if v:
                m.write(e.EV_REL, REL_WHEEL_HI_RES, v)
                self.wheel_acc += v
                notches = int(self.wheel_acc / 120)
                if notches:
                    m.write(e.EV_REL, e.REL_WHEEL, notches)
                    self.wheel_acc -= notches * 120
            if h:
                m.write(e.EV_REL, REL_HWHEEL_HI_RES, h)
                self.hwheel_acc += h
                notches = int(self.hwheel_acc / 120)
                if notches:
                    m.write(e.EV_REL, e.REL_HWHEEL, notches)
                    self.hwheel_acc -= notches * 120
            m.syn()

    def button(self, b, action="click"):
        code = getattr(self.e, MOUSE_BUTTONS[b])
        m, e = self.mouse, self.e
        with self.lock:
            if action in ("click", "down"):
                m.write(e.EV_KEY, code, 1)
                m.syn()
            if action in ("click", "up"):
                m.write(e.EV_KEY, code, 0)
                m.syn()


# --------------------------------------------------------------------------
# auth / lockout
# --------------------------------------------------------------------------

class Guard:
    def __init__(self):
        self.lock = threading.Lock()
        self.peer_fails = {}     # peer -> (count, first_ts)
        self.peer_locked = {}    # peer -> until
        self.global_fails = []   # timestamps
        self.global_until = 0

    def blocked(self, peer):
        now = time.time()
        with self.lock:
            if now < self.global_until:
                return True
            return now < self.peer_locked.get(peer, 0)

    def fail(self, peer):
        now = time.time()
        with self.lock:
            n, _ = self.peer_fails.get(peer, (0, now))
            n += 1
            self.peer_fails[peer] = (n, now)
            if n >= FAILS_PER_PEER:
                self.peer_locked[peer] = now + PEER_LOCK_SECS
                self.peer_fails.pop(peer, None)
                log.warning("locked out %s for %ss after %s wrong PINs", peer, PEER_LOCK_SECS, n)
            self.global_fails = [t for t in self.global_fails if now - t < GLOBAL_WINDOW] + [now]
            if len(self.global_fails) >= GLOBAL_FAILS:
                self.global_until = now + GLOBAL_LOCK_SECS
                self.global_fails = []
                log.warning("too many wrong PINs overall, refusing everyone for %ss", GLOBAL_LOCK_SECS)

    def ok(self, peer):
        with self.lock:
            self.peer_fails.pop(peer, None)


# --------------------------------------------------------------------------
# connection handling (shared by every transport)
# --------------------------------------------------------------------------

class Receiver:
    def __init__(self, cfg, injector, known=True):
        self.cfg = cfg
        self.known = known       # False: the settings couldn't be read yet
        self.inj = injector
        self.guard = Guard()
        self.clients = {}
        self.clients_lock = threading.Lock()
        self.stopping = threading.Event()
        self.tcp = {}            # addr -> listening socket
        self.bt_state = "off"
        self.usb_devices = set()
        self.last_seen = {}      # peer -> time it last disconnected (quiet reconnects)

    # -- protocol ---------------------------------------------------------
    def handle(self, conn, peer, transport):
        conn_id = f"{transport}:{peer.removeprefix('bt:')}"
        if self.guard.blocked(peer):
            try:
                conn.sendall(b'{"t":"err","msg":"locked out, try later"}\n')
            except Exception:
                pass
            conn.close()
            return
        try:
            conn.settimeout(10)
            reader = LineReader(conn)
            hello = json.loads(reader.readline() or "{}")
            if hello.get("t") != "hello" or not secrets.compare_digest(
                    str(hello.get("pin", "")).encode(), str(self.cfg["pin"]).encode()):
                self.guard.fail(peer)
                conn.sendall(b'{"t":"err","msg":"wrong PIN"}\n')
                log.info("rejected %s (bad PIN)", conn_id)
                conn.close()
                return
            self.guard.ok(peer)
            name = str(hello.get("name", "phone"))[:40]
            conn.sendall((json.dumps({"t": "ok", "host": socket.gethostname(), "v": VERSION}) + "\n").encode())
            conn.settimeout(30)  # app pings every 5s
            with self.clients_lock:
                self.clients[conn_id] = name
            log.info("connected: %s (%s)", name, conn_id)
            # a quick reconnect (app switch, Bluetooth hiccup) shouldn't ping the desktop again
            if time.time() - self.last_seen.get(peer, 0) > 120:
                self.notify(f"{name} connected over {transport}")
            self.write_status()
            while not self.stopping.is_set():
                line = reader.readline()
                if line is None:
                    break
                if not line.strip():
                    continue
                try:
                    msg = json.loads(line)
                    self.dispatch(msg, conn)
                except Exception as ex:
                    log.debug("bad message from %s: %s", conn_id, ex)
        except (OSError, ValueError) as ex:
            log.info("connection %s ended: %s", conn_id, ex)
        finally:
            with self.clients_lock:
                was = self.clients.pop(conn_id, None)
            try:
                conn.close()
            except Exception:
                pass
            if was:
                self.last_seen[peer] = time.time()
                log.info("disconnected: %s", conn_id)
                self.write_status()

    def dispatch(self, m, conn):
        t = m.get("t")
        if t == "move":
            self.inj.move(m.get("x", 0), m.get("y", 0))
        elif t == "text":
            self.inj.text(str(m.get("s", "")))
        elif t == "key":
            self.inj.key(m.get("k", ""), m.get("mods") or [])
        elif t == "scroll":
            self.inj.scroll(m.get("v", 0), m.get("h", 0))
        elif t == "btn":
            if m.get("b") in MOUSE_BUTTONS and m.get("a", "click") in ("click", "down", "up"):
                self.inj.button(m["b"], m.get("a", "click"))
        elif t == "media":
            self.inj.media(m.get("k", ""))
        elif t == "ping":
            conn.sendall(b'{"t":"pong"}\n')

    def notify(self, text):
        if self.cfg.get("notify") and shutil.which("notify-send"):
            try:
                subprocess.Popen(["notify-send", "-a", "Phone Keys", "-i", "input-keyboard",
                                  "Phone Keys", text],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except Exception:
                pass

    # -- TCP (USB + private Wi-Fi) ---------------------------------------
    def wanted_tcp_addrs(self):
        addrs = set()
        if self.cfg.get("usb"):
            addrs.add("127.0.0.1")
        mode = self.cfg.get("wifi", "hotspot")
        if mode in ("hotspot", "lan"):
            nets = [ipaddress.ip_network(n, strict=False) for n in self.cfg.get("hotspot_nets", [])]
            for ifname, ip in local_ipv4s():
                a = ipaddress.ip_address(ip)
                if a.is_loopback:
                    continue
                if mode == "lan" or any(a in n for n in nets):
                    addrs.add(ip)
        return addrs

    def sync_tcp(self):
        want = self.wanted_tcp_addrs()
        for addr in list(self.tcp):
            if addr not in want:
                s = self.tcp.pop(addr)
                try:
                    s.close()
                except Exception:
                    pass
                log.info("stopped listening on %s", addr)
        for addr in want - set(self.tcp):
            try:
                s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                s.bind((addr, int(self.cfg["port"])))
                s.listen(4)
                self.tcp[addr] = s
                threading.Thread(target=self.accept_loop, args=(s, addr), daemon=True).start()
                log.info("listening on %s:%s", addr, self.cfg["port"])
            except OSError as ex:
                log.warning("can't listen on %s: %s", addr, ex)

    def accept_loop(self, s, addr):
        transport = "usb" if addr == "127.0.0.1" else "wifi"
        while not self.stopping.is_set():
            try:
                conn, (pip, _pport) = s.accept()
            except OSError:
                return
            conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            peer = "usb" if transport == "usb" else pip
            threading.Thread(target=self.handle, args=(conn, peer, transport), daemon=True).start()

    # -- adb reverse (USB) -------------------------------------------------
    def adb_loop(self):
        adb = shutil.which("adb")
        if not adb:
            log.info("adb not installed: USB mode needs it (sudo apt install adb)")
            return
        port = int(self.cfg["port"])
        last_check = 0
        while not self.stopping.wait(3):
            if not self.cfg.get("usb"):
                continue
            try:
                out = subprocess.run([adb, "devices"], capture_output=True, text=True, timeout=5).stdout
            except Exception:
                continue
            serials = {ln.split()[0] for ln in out.splitlines()[1:]
                       if ln.strip().endswith("\tdevice")}
            recheck = time.time() - last_check > 15
            for s in serials:
                if s in self.usb_devices and not recheck:
                    continue
                try:
                    lst = subprocess.run([adb, "-s", s, "reverse", "--list"], capture_output=True,
                                         text=True, timeout=5).stdout
                    if f"tcp:{port}" not in lst:
                        subprocess.run([adb, "-s", s, "reverse", f"tcp:{port}", f"tcp:{port}"],
                                       capture_output=True, timeout=5)
                        log.info("adb reverse set up for %s", s)
                    self.usb_devices.add(s)
                except Exception as ex:
                    log.debug("adb reverse failed for %s: %s", s, ex)
            if recheck:
                last_check = time.time()
            self.usb_devices &= serials

    # -- Bluetooth ---------------------------------------------------------
    def start_bt(self):
        if not self.cfg.get("bt"):
            self.bt_state = "off"
            return
        try:
            self._start_bt_dbus()
            return
        except Exception as ex:
            log.warning("BlueZ profile registration failed (%s), trying plain RFCOMM", ex)
        try:
            self._start_bt_raw()
        except Exception as ex:
            self.bt_state = f"unavailable ({ex})"
            log.warning("Bluetooth unavailable: %s", ex)

    def _start_bt_dbus(self):
        """Registers a proper SDP record through BlueZ so the phone can find us by UUID."""
        import dbus
        import dbus.service
        import dbus.mainloop.glib
        from gi.repository import GLib

        dbus.mainloop.glib.DBusGMainLoop(set_as_default=True)
        bus = dbus.SystemBus()
        rx = self
        path = "/io/github/eagergoose32/phonekeys/profile"

        class Profile(dbus.service.Object):
            @dbus.service.method("org.bluez.Profile1", in_signature="", out_signature="")
            def Release(self):
                pass

            @dbus.service.method("org.bluez.Profile1", in_signature="oha{sv}", out_signature="")
            def NewConnection(self, device, fd, props):
                fd = fd.take()
                try:
                    sock = socket.socket(fileno=fd)
                except OSError:
                    sock = socket.socket(socket.AF_BLUETOOTH, socket.SOCK_STREAM,
                                         socket.BTPROTO_RFCOMM, fileno=fd)
                mac = str(device).rsplit("/", 1)[-1].replace("dev_", "").replace("_", ":")
                threading.Thread(target=rx.handle, args=(sock, "bt:" + mac, "bluetooth"),
                                 daemon=True).start()

            @dbus.service.method("org.bluez.Profile1", in_signature="o", out_signature="")
            def RequestDisconnection(self, device):
                pass

            @dbus.service.method("org.bluez.Profile1", in_signature="", out_signature="")
            def Cancel(self):
                pass

        Profile(bus, path)
        opts = {
            "Name": "Phone Keys",
            "Role": "server",
            "Channel": dbus.UInt16(int(self.cfg["bt_channel"])),
            "RequireAuthentication": dbus.Boolean(True),   # phone must be paired
            "RequireAuthorization": dbus.Boolean(False),
            "AutoConnect": dbus.Boolean(False),
        }

        def register():
            mgr = dbus.Interface(bus.get_object("org.bluez", "/org/bluez"),
                                 "org.bluez.ProfileManager1")
            try:
                mgr.RegisterProfile(path, BT_UUID, opts)
            except dbus.exceptions.DBusException as ex:
                if "AlreadyExists" not in str(ex):
                    raise  # already registered on this bluetoothd = fine
            self.bt_state = f"on (channel {self.cfg['bt_channel']}, all adapters)"
            log.info("Bluetooth profile registered on channel %s", self.cfg["bt_channel"])
            self.write_status()

        register()

        # bluetoothd restarts (or a USB adapter getting replugged and taking bluetoothd down
        # with it) drop our profile: register again when org.bluez comes back.
        def owner_changed(new_owner):
            if new_owner:
                try:
                    register()
                except Exception as ex:
                    log.warning("re-register failed: %s", ex)
            else:
                self.bt_state = "waiting for bluetoothd"
                self.write_status()

        bus.watch_name_owner("org.bluez", owner_changed)
        loop = GLib.MainLoop()
        threading.Thread(target=loop.run, daemon=True).start()

    def _start_bt_raw(self):
        s = socket.socket(socket.AF_BLUETOOTH, socket.SOCK_STREAM, socket.BTPROTO_RFCOMM)
        s.bind((socket.BDADDR_ANY, int(self.cfg["bt_channel"])))
        s.listen(2)
        self.bt_state = f"on (plain RFCOMM channel {self.cfg['bt_channel']}, no SDP)"

        def loop():
            while not self.stopping.is_set():
                try:
                    conn, addr = s.accept()
                except OSError:
                    return
                threading.Thread(target=self.handle, args=(conn, "bt:" + str(addr[0]), "bluetooth"),
                                 daemon=True).start()
        threading.Thread(target=loop, daemon=True).start()

    # -- status / main loop ------------------------------------------------
    def write_status(self):
        with self.clients_lock:
            clients = dict(self.clients)
        st = {"version": VERSION, "pid": os.getpid(), "time": int(time.time()),
              "listening_tcp": sorted(self.tcp), "port": self.cfg["port"],
              "bluetooth": self.bt_state, "wifi_mode": self.cfg.get("wifi"),
              "usb": bool(self.cfg.get("usb")), "usb_phones": sorted(self.usb_devices),
              "clients": clients}
        try:
            os.makedirs(STATE_DIR, exist_ok=True)
            tmp = STATUS_PATH + ".tmp"
            with open(tmp, "w") as f:
                json.dump(st, f, indent=2)
            os.replace(tmp, STATUS_PATH)
        except Exception:
            pass

    def run(self):
        self.start_bt()
        threading.Thread(target=self.adb_loop, daemon=True).start()
        mtime, stale = config_mtime(), not self.known
        while not self.stopping.is_set():
            m = config_mtime()
            if m != mtime or stale:
                old_bt = self.cfg.get("bt")
                try:
                    self.cfg.update(load_config(self.cfg if self.known else None))
                    stale, self.known = False, True
                    log.info("config reloaded")
                except ConfigError as e:  # go on with what we have, and look again in a moment
                    if not stale:
                        log.warning("%s", e)
                    stale = True
                mtime = m
                if self.cfg.get("bt") != old_bt:
                    log.info("Bluetooth setting changed: restart the receiver to apply")
            self.sync_tcp()
            self.write_status()
            self.stopping.wait(3)
        for s in self.tcp.values():
            try:
                s.close()
            except Exception:
                pass


class LineReader:
    def __init__(self, conn):
        self.conn = conn
        self.buf = b""

    def readline(self):
        while b"\n" not in self.buf:
            chunk = self.conn.recv(4096)
            if not chunk:
                return None
            self.buf += chunk
            if len(self.buf) > MAX_LINE:
                raise ValueError("line too long")
        line, self.buf = self.buf.split(b"\n", 1)
        return line.decode("utf-8", "replace")


def local_ipv4s():
    try:
        out = subprocess.run(["ip", "-j", "-4", "addr", "show"], capture_output=True,
                             text=True, timeout=5).stdout
        res = []
        for iface in json.loads(out or "[]"):
            for a in iface.get("addr_info", []):
                if a.get("family") == "inet":
                    res.append((iface.get("ifname"), a.get("local")))
        return res
    except Exception:
        return []


def config_mtime():
    try:
        return os.stat(CONF_PATH).st_mtime
    except OSError:
        return None


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def running_pid():
    try:
        pid = int(open(PID_PATH).read().strip())
        os.kill(pid, 0)
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            if b"phonekeys" not in f.read():
                return None
        return pid
    except Exception:
        return None


def cmd_run(_args):
    os.makedirs(STATE_DIR, exist_ok=True)
    other = running_pid()
    if other and other != os.getpid():
        print(f"already running (pid {other})")
        return 0
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
        handlers=[logging.FileHandler(LOG_PATH, mode="w"), logging.StreamHandler(sys.stderr)])
    with open(PID_PATH, "w") as f:
        f.write(str(os.getpid()))
    try:
        cfg, known = load_config(), True
    except ConfigError as e:  # nobody gets in with this PIN. The receiver keeps trying to read the real one
        log.warning("%s", e)
        cfg, known = {**DEFAULTS, "pin": new_pin_value()}, False
    try:
        inj = Injector()
    except ImportError:
        log.error("python3-evdev missing: run install.sh again")
        return 1
    except Exception as ex:
        log.error("can't open /dev/uinput (%s). Log out and back in after install, "
                  "or run install.sh again.", ex)
        return 1
    rx = Receiver(cfg, inj, known)

    def stop(*_):
        rx.stopping.set()
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    log.info("Phone Keys receiver %s started (wifi=%s, bt=%s, usb=%s)",
             VERSION, cfg["wifi"], cfg["bt"], cfg["usb"])
    try:
        rx.run()
    finally:
        inj.close()
        try:
            os.remove(PID_PATH)
        except OSError:
            pass
    return 0


def cmd_status(_args):
    cfg = load_config()
    pid = running_pid()
    print(f"Phone Keys {VERSION}")
    print(f"  receiver : {'running (pid %s)' % pid if pid else 'NOT running  ->  phonekeys restart'}")
    print(f"  PIN      : {cfg['pin']}")
    print(f"  Bluetooth: {'on' if cfg['bt'] else 'off'}   USB: {'on' if cfg['usb'] else 'off'}   "
          f"Wi-Fi: {cfg['wifi']}")
    if pid:
        try:
            st = json.load(open(STATUS_PATH))
            print(f"  BT state : {st.get('bluetooth')}")
            tcp = st.get("listening_tcp") or []
            port = st.get("port")
            print(f"  TCP      : {', '.join(f'{a}:{port}' for a in tcp) or 'nothing'}")
            if cfg["wifi"] == "hotspot" and not any(not a.startswith("127.") for a in tcp):
                print("             (no private hotspot up, start one in Tech Station (Wi-Fi > Hotspot) or with phonekeys-hotspot)")
            if cfg["wifi"] == "lan":
                print("  WARNING  : Wi-Fi 'lan' mode listens on EVERY network, public Wi-Fi included")
            if st.get("usb_phones"):
                print(f"  USB      : adb reverse active for {', '.join(st['usb_phones'])}")
            cl = st.get("clients") or {}
            print(f"  connected: {', '.join(f'{n} ({c})' for c, n in cl.items()) or 'nobody'}")
        except Exception:
            pass
    return 0


def set_and_save(key, value):
    cfg = load_config()
    cfg[key] = value
    save_config(cfg)


def cmd_restart(_args):
    cmd_stop(None, quiet=True)
    exe = os.path.realpath(sys.argv[0])
    subprocess.Popen([sys.executable, exe, "run"], stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, start_new_session=True)
    time.sleep(1.5)
    return cmd_status(None)


def cmd_stop(_args, quiet=False):
    pid = running_pid()
    if pid:
        os.kill(pid, signal.SIGTERM)
        for _ in range(30):
            if not running_pid():
                break
            time.sleep(0.1)
        if not quiet:
            print("stopped")
    elif not quiet:
        print("not running")
    return 0


def main():
    p = argparse.ArgumentParser(prog="phonekeys", description="Phone Keys receiver")
    sub = p.add_subparsers(dest="cmd")
    sub.add_parser("run")
    sub.add_parser("status")
    sub.add_parser("pin")
    sub.add_parser("new-pin")
    sub.add_parser("restart")
    sub.add_parser("stop")
    w = sub.add_parser("wifi")
    w.add_argument("mode", choices=["off", "hotspot", "lan"])
    b = sub.add_parser("bt")
    b.add_argument("state", choices=["on", "off"])
    u = sub.add_parser("usb")
    u.add_argument("state", choices=["on", "off"])
    a = p.parse_args()

    if a.cmd == "run":
        return cmd_run(a)
    if a.cmd == "pin":
        print(load_config()["pin"])
        return 0
    if a.cmd == "new-pin":
        pin = new_pin_value()
        set_and_save("pin", pin)
        print(f"new PIN: {pin}  (re-enter it in the app)")
        return 0
    if a.cmd == "wifi":
        set_and_save("wifi", a.mode)
        if a.mode == "lan":
            print("Heads up: 'lan' listens on every network you're on, public Wi-Fi included.\n"
                  "The PIN + lockout still protect it, but 'hotspot' is the safer choice.")
        print(f"Wi-Fi mode: {a.mode} (applies within a few seconds)")
        return 0
    if a.cmd == "bt":
        set_and_save("bt", a.state == "on")
        return cmd_restart(a)
    if a.cmd == "usb":
        set_and_save("usb", a.state == "on")
        print(f"USB: {a.state}")
        return 0
    if a.cmd == "restart":
        return cmd_restart(a)
    if a.cmd == "stop":
        return cmd_stop(a)
    return cmd_status(a)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ConfigError as e:
        sys.exit(str(e))
