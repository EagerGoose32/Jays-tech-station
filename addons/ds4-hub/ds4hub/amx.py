"""Closing AntiMicroX and bringing it back. The hub does its job while the pad is connected."""
import json, os, shutil, signal, subprocess, threading, time
import hubcore as core

APP = "io.github.antimicrox.antimicrox"          # its Flatpak name
NAME = "antimicrox"
# How to start it again, remembered from when we closed it. Lives in a folder Linux wipes
# when you log out, so an old note can't make it pop up next week.
NOTE = os.path.join(core.RUNTIME, "ds4hub-antimicrox.json")
LOCK = threading.Lock()                          # one open/close at a time


def pids():
    """Every running AntiMicroX that's yours. /proc has one folder per running program."""
    out = []
    for p in os.listdir("/proc"):
        if not p.isdigit():
            continue
        try:
            with open(f"/proc/{p}/comm") as f:
                if f.read().strip() != NAME:
                    continue
            with open(f"/proc/{p}/status") as f:
                info = dict(x.split(":", 1) for x in f if ":" in x)
            if int(info["Uid"].split()[0]) == os.getuid() and info["State"].split()[0] != "Z":
                out.append(int(p))
        except (OSError, ValueError, KeyError, IndexError):
            pass                                 # it closed while we were looking
    return out


def how_started(pid):
    """The command that opens it again the way you had it (same profile and options)."""
    def read(name):
        try:
            with open(f"/proc/{pid}/{name}", "rb") as f:
                return f.read().decode(errors="replace")
        except OSError:
            return ""
    args = [x for x in read("cmdline").split("\0") if x][1:]
    try:
        exe = os.readlink(f"/proc/{pid}/exe")
    except OSError:
        exe = ""
    return command("flatpak" in read("cgroup") or exe.startswith("/app/"), args)


def command(flatpak=None, args=()):
    args = list(args)
    if not {"--tray", "--hidden"} & set(args):
        args.append("--tray")                    # come back quietly, no window in your face
    if flatpak is None:
        flatpak = not shutil.which(NAME)
    return (["flatpak", "run", APP] if flatpak else [shutil.which(NAME) or NAME]) + args


def forget():
    try:
        os.remove(NOTE)
    except OSError:
        pass


def close():
    """Returns what happened, in words."""
    found = pids()
    if not found:
        return "AntiMicroX wasn't running"
    core.save_json(NOTE, how_started(found[0]))
    # ask nicely first, so it lets go of any key or mouse button it's holding down
    for sig, wait in ((signal.SIGTERM, 3), (signal.SIGKILL, 1)):
        for p in found:
            try:
                os.kill(p, sig)
            except OSError:
                pass
        end = time.monotonic() + wait
        while time.monotonic() < end:
            found = pids()
            if not found:
                return "Closed AntiMicroX"
            time.sleep(0.05)
    return "AntiMicroX won't close"


def start(cmd, env=None):
    try:
        p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             env=env, cwd=os.path.expanduser("~"), start_new_session=True)
    except OSError as e:
        return f"Couldn't open AntiMicroX: {e.strerror}"
    try:
        if p.wait(2):
            return f"AntiMicroX closed right away (error {p.returncode})"
    except subprocess.TimeoutExpired:
        threading.Thread(target=p.wait, daemon=True).start()   # tidy up after it whenever it ends
    return "Opened AntiMicroX"


def act(mode, env=None):
    """close / back (only if the hub is the one who closed it) / toggle"""
    with LOCK:
        running = bool(pids())
        if mode == "close" or (mode == "toggle" and running):
            return close()
        try:
            with open(NOTE, encoding="utf-8") as f:
                cmd = json.load(f)
        except (OSError, ValueError):
            cmd = None
        forget()
        if running:
            return "AntiMicroX is already open"
        if mode == "back" and not cmd:
            return None                          # we didn't close it, so it's not ours to open
        return start(cmd or command(), env)
