"""Tech Station: small system helpers shared by every page.

Everything that touches the machine goes through here, so a test run
(TECHSTATION_FAKE=<dir>) can feed canned output instead of real hardware.
"""
import getpass
import copy
import json
import os
import shutil
import subprocess
import threading

from gi.repository import GLib

HOME = os.path.expanduser("~")
CONF_DIR = os.path.join(HOME, ".config", "jays-tech-station")
CONF_PATH = os.path.join(CONF_DIR, "config.json")
HELPER = "/usr/local/libexec/jays-tech-station-helper"
EVERYDAY_HELPER = "/usr/local/libexec/jays-tech-station-everyday"
EVERYDAY_FOR = "/etc/jays-tech-station/everyday"  # whose everyday settings don't ask for a password (the helper writes it)
EVERYDAY = {  # the same list as root/jays-tech-station-everyday, which is the one that counts
    "prime": None, "cpu-turbo": None, "cpu-perf": None, "cpu-epp": None, "gpu-pl": None, "persist": None, "zram": None,
    "earlyoom": None, "smart": None, "drive-log": None, "wifi-scan": None, "wifi-region": None, "wifi-monitor-off": None,
    "bt-battery": None, "boot-info": None, "boot-cancel": None, "net-clear": None, "timeshift-list": None, "connectivity": None,
    "firewall": "on", "wifi-address": "on",
}
FAKE = os.environ.get("TECHSTATION_FAKE")  # test fixtures dir


# ---------------------------------------------------------------- fake mode
_fake_cmds = None


def _fixtures():
    global _fake_cmds
    if _fake_cmds is None:
        try:
            with open(os.path.join(FAKE, "commands.json")) as f:
                _fake_cmds = json.load(f)
        except Exception:
            _fake_cmds = {}
    return _fake_cmds


# ---------------------------------------------------------------- running things
def run(cmd, timeout=10, env=None, input=None, errors=None):
    """Run a command, never raise. Returns (rc, stdout, stderr). errors="replace" copes with file names that aren't proper text."""
    if FAKE:
        key = " ".join(cmd)
        for k, v in _fixtures().items():
            if key == k or (k.endswith("*") and key.startswith(k[:-1])):
                return (0, v, "") if isinstance(v, str) else tuple(v)
        return 127, "", "fake: no fixture for " + key
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                           env=env, input=input, errors=errors)
        return p.returncode, p.stdout, p.stderr
    except FileNotFoundError:
        return 127, "", f"{cmd[0]} isn't installed"
    except subprocess.TimeoutExpired:
        return 124, "", f"{cmd[0]} took too long"
    except Exception as e:  # noqa: BLE001
        return 1, "", str(e)


def repair_dir(*parts):
    """Where the Repair kit keeps reports, rescues, wipe records and diagnostics (Settings can change it)."""
    base = os.path.expanduser(conf_get("repair_docs") or os.path.join(HOME, "Documents", "Repair Kit"))
    return os.path.join(base, *parts)


def bus_of(sys_path):
    """'usb', 'pci', … for a /sys device (e.g. /sys/class/net/wlan0/device)."""
    if FAKE:
        return read(sys_path + "/bus_name")
    p = os.path.realpath(os.path.join(sys_path, "subsystem"))
    return os.path.basename(p) if os.path.exists(p) else ""


def nic_name(dev):
    """A friendly name for a Wi-Fi card: 'USB adapter' or 'Built-in'."""
    return "USB adapter" if bus_of(f"/sys/class/net/{dev}/device") == "usb" else "Built-in"


def have(prog):
    return FAKE is not None or shutil.which(prog) is not None


def read(path, default=""):
    if FAKE:
        p = os.path.join(FAKE, "fs", path.lstrip("/"))
        try:
            with open(p) as f:
                return f.read().strip()
        except OSError:
            return default
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return default


def exists(path):
    if FAKE:
        return os.path.exists(os.path.join(FAKE, "fs", path.lstrip("/")))
    return os.path.exists(path)


def listdir(path):
    base = os.path.join(FAKE, "fs", path.lstrip("/")) if FAKE else path
    try:
        return sorted(os.listdir(base))
    except OSError:
        return []


def background(work, done=None):
    """Run work() in a thread, then done(result) back on the GTK thread."""
    def go():
        try:
            res = work()
        except Exception as e:  # noqa: BLE001
            res = e
        if done:
            GLib.idle_add(lambda: (done(res), False)[1])
    threading.Thread(target=go, daemon=True).start()


class Latest:
    """For sliders: work(value) in the background, one at a time. Move it again meanwhile and only where it ended up counts."""

    def __init__(self, work, done=None):
        self.work, self.done, self.busy, self.next = work, done, False, []

    def __call__(self, value):
        self.next = [value]
        self._go()

    def _go(self):
        if self.busy or not self.next:
            return
        self.busy, value = True, self.next.pop()

        def done(r):
            self.busy = False
            if isinstance(r, Exception):
                print("slider:", r)
            if self.next:
                self._go()
            elif self.done:
                self.done(r)
        background(lambda: self.work(value), done)


def everyday_on():
    """Did you switch off password prompts for everyday settings?"""
    return read(EVERYDAY_FOR) == getpass.getuser() and os.path.exists(EVERYDAY_HELPER)


def as_root(*args):
    """The command that runs a root action: the door that doesn't ask, if you opened it and this action may use it."""
    first = EVERYDAY.get(args[0], "")
    quiet = args[0] in EVERYDAY and (first is None or list(args[1:]) == [first]) and everyday_on()
    return ["pkexec", EVERYDAY_HELPER if quiet else HELPER, *args]


def helper(*args):
    """Run a root action through the Tech Station helper (asks for your password once,
    then remembers it for a few minutes). Returns (ok, message)."""
    if FAKE:
        return True, "fake: " + " ".join(args)
    if not os.path.exists(HELPER):
        return False, ("The Tech Station helper isn't installed. In a terminal: "
                       "cd ~/Downloads/jays-tech-station && bash install.sh")
    rc, out, err = run(as_root(*args), timeout=600)
    if rc in (126, 127):  # pkexec: dialog dismissed / not authorized
        return False, "Cancelled (no password given)."
    msg = (out.strip() or err.strip()).splitlines()
    return rc == 0, (msg[-1] if msg else ("Done." if rc == 0 else f"Failed ({rc})."))


# ---------------------------------------------------------------- settings
_conf_lock = threading.RLock()
_conf_read = None, {}  # (what the file was like when we read it, what's in it)


def _conf():
    """Your settings. Only read again when the file changed: something asks for them dozens of times a second. Don't change what this
    gives you."""
    global _conf_read
    try:
        st = os.stat(CONF_PATH)
        now = CONF_PATH, st.st_ino, st.st_mtime_ns, st.st_size
        was = _conf_read
        if was[0] != now:
            with open(CONF_PATH) as f:
                was = now, json.load(f)
            _conf_read = was
        return was[1]
    except Exception:  # noqa: BLE001
        return {}


def load_conf():
    return copy.deepcopy(_conf())


def write_private(path, text):
    """Replace a file in one go, readable by you alone (it's never readable by others, not even for a moment)."""
    tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"
    if os.path.exists(tmp):
        os.remove(tmp)
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


def save_conf(cfg):
    os.makedirs(CONF_DIR, exist_ok=True)
    with _conf_lock:  # pages save from background threads too
        write_private(CONF_PATH, json.dumps(cfg, indent=2))  # it can hold your saved spot and WiGLE token


def conf_get(key, default=None):
    v = _conf().get(key, default)
    return copy.deepcopy(v) if isinstance(v, (dict, list)) else v


def conf_set(key, value):
    with _conf_lock:
        cfg = load_conf()
        cfg[key] = value
        save_conf(cfg)


# ---------------------------------------------------------------- gsettings
_settings = {}


def gsettings(schema):
    """Gio.Settings for a schema, or None if it doesn't exist here."""
    from gi.repository import Gio
    if schema in _settings:
        return _settings[schema]
    src = Gio.SettingsSchemaSource.get_default()
    s = None
    if src and src.lookup(schema, True):
        s = Gio.Settings.new(schema)
    _settings[schema] = s
    return s


def key_range(settings, key):
    """('enum', [values]) / ('range', (lo, hi)) / ('type', None) for a gsettings key."""
    try:
        r = settings.props.settings_schema.get_key(key).get_range().unpack()
        return r[0], r[1]
    except Exception:  # noqa: BLE001
        return "type", None


def stream(cmd, on_line, done=None, env=None):
    """Run cmd, hand each output line (stdout+stderr, \\r or \\n split) to on_line on the
    GTK thread, then done(returncode). Returns the Popen so callers can cancel."""
    import subprocess as sp
    if FAKE:
        GLib.idle_add(lambda: (on_line("fake: " + " ".join(cmd)), done and done(0), False)[2])
        return None
    try:
        p = sp.Popen(cmd, stdout=sp.PIPE, stderr=sp.STDOUT, env=env, bufsize=0)
    except OSError as e:
        msg = str(e)
        GLib.idle_add(lambda: (on_line(msg), done and done(127), False)[2])
        return None

    def pump():
        buf = b""
        while True:
            ch = p.stdout.read(1)
            if not ch or getattr(p, "let_go", False):
                break
            if ch in (b"\r", b"\n"):
                if buf.strip():
                    line = buf.decode("utf-8", "replace")
                    GLib.idle_add(lambda l=line: (on_line(l), False)[1])
                buf = b""
            else:
                buf += ch
        if buf.strip() and not getattr(p, "let_go", False):
            line = buf.decode("utf-8", "replace")
            GLib.idle_add(lambda l=line: (on_line(l), False)[1])
        p.stdout.close()  # a root job notices this the next time it prints, and finishes up
        rc = p.wait()
        if done:
            GLib.idle_add(lambda: (done(rc), False)[1])
    threading.Thread(target=pump, daemon=True).start()
    return p


def stop(p):
    """Stop a job started with stream() or helper_stream(). Root jobs can't be signalled by you, so those are
    told by closing the pipe they print to; ones that report every second end within a second or two."""
    if p is None:
        return
    p.let_go = True
    try:
        p.terminate()
    except PermissionError:
        pass


def helper_stream(args, on_line, done=None):
    """Like helper(), but streams progress lines (for long jobs like writing an ISO)."""
    if not os.path.exists(HELPER) and not FAKE:
        # report on the next loop turn, so the caller has finished setting up its job first
        msg = ("The Tech Station helper isn't installed. In a terminal: "
               "cd ~/Downloads/jays-tech-station && bash install.sh")
        GLib.idle_add(lambda: (on_line(msg), done and done(1), False)[2])
        return None
    return stream(as_root(*args), on_line, done)


def human(n):
    n = float(n or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1000 or unit == "TB":
            return f"{n:.0f} {unit}" if unit in ("B", "KB") else f"{n:.1f} {unit}"
        n /= 1000
