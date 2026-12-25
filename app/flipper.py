"""Asking a Flipper Zero how it's doing, over its own USB command line. It only ever asks: three questions that read, none that change
anything. The commands and answers are the ones in Flipper's firmware (cli_main_commands.c, storage_cli.c). No windows in here."""
import errno
import fcntl
import os
import re
import select
import termios
import time
import tty

import bench
import shelf
import sysutil as su

PROMPT = ">: "
ASK = ("info device", "info power", "storage info /ext")
GET = "https://flipperzero.one/update"          # the official qFlipper, and only that one: other shops carry copies
DOCS = "https://docs.flipper.net/zero"
WAIT = 4                                        # seconds for one answer
MAX = 200_000                                   # characters, before we stop listening


class Trouble(Exception):
    """why: 'access' (Linux won't let us), 'busy' (another program has it) or 'quiet' (no sensible answer)."""

    def __init__(self, why):
        super().__init__(why)
        self.why = why


def find():
    """The USB port of a Flipper that's plugged in ("" if it's in but has no port, like in update mode), or None."""
    d = next((d for d in bench.plugged() if "flipper" in d["maker"].lower()), None)
    return None if d is None else bench.port(d)


def app():
    """qFlipper, if it's in your menu."""
    return next((a for a in shelf.apps() if "flipper" in a.get_id().lower()), None)


def app_open():
    """Is qFlipper running? Then the Flipper is its, and we don't get in between."""
    for p in su.listdir("/proc"):
        if p.isdigit() and "qflipper" in su.read(f"/proc/{p}/comm").lower():
            return True
    return False


# ------------------------------------------------------------------ talking
def _listen(fd, secs):
    """Everything up to the next prompt."""
    got, end = "", time.monotonic() + secs
    while time.monotonic() < end and len(got) < MAX:
        if select.select([fd], [], [], max(0, min(0.2, end - time.monotonic())))[0]:
            try:
                data = os.read(fd, 4096)
            except BlockingIOError:
                continue
            except OSError:  # unplugged
                raise Trouble("quiet") from None
            if not data:
                raise Trouble("quiet")
            got += data.decode("utf-8", "replace")
        elif plain(got).endswith(PROMPT):
            return plain(got)
    if plain(got).endswith(PROMPT):
        return plain(got)
    raise Trouble("quiet")


def plain(text):
    return re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", text).replace("\r", "")


def ask(port, questions=ASK):
    """{question: its answer}. Not on the GTK thread."""
    try:
        fd = os.open(port, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
    except OSError as e:
        raise Trouble({errno.EACCES: "access", errno.EPERM: "access", errno.EBUSY: "busy"}.get(e.errno, "quiet")) from None
    try:
        try:
            fcntl.ioctl(fd, termios.TIOCEXCL)  # nobody else in between while we talk
            tty.setraw(fd)
        except (OSError, termios.error):
            raise Trouble("quiet") from None
        try:
            _listen(fd, 1.5)  # it says hello by itself
        except Trouble:
            os.write(fd, b"\r")
            _listen(fd, WAIT)
        out = {}
        for q in questions:
            os.write(fd, q.encode() + b"\r")
            text = _listen(fd, WAIT)
            out[q] = text.split("\n", 1)[-1].rsplit("\n", 1)[0]  # without our own words, and without the prompt
        return out
    except OSError:
        raise Trouble("quiet") from None
    finally:
        try:
            fcntl.ioctl(fd, termios.TIOCNXCL)
        except OSError:
            pass
        os.close(fd)


def read(answers):
    """What we show: {name, battery, charging, firmware, sd: (total, free) in bytes, or None without a card}."""
    v = {}
    for q in ASK[:2]:
        v.update(re.findall(r"^([\w.]+)\s*:\s(.*?)\s*$", answers.get(q, ""), re.M))
    disk = answers.get(ASK[2], "")
    size = [re.search(rf"(\d+)KiB {w}", disk) for w in ("total", "free")]
    level = v.get("charge.level", "")
    out = {"name": v.get("hardware.name", ""), "battery": int(level) if level.isdigit() else None,
           "charging": v.get("charge.state") == "charging", "firmware": v.get("firmware.version", ""),
           "sd": tuple(int(m[1]) * 1024 for m in size) if all(size) else None}
    if not out["firmware"] and out["battery"] is None:
        raise Trouble("quiet")
    return out


def look(port):
    if su.FAKE:
        import json
        return json.loads(su.read("/fake/flipper") or "{}") or None
    return read(ask(port))
