"""The Bluetooth line to a pair of headphones' settings. We ask the headphones where their settings are and connect to them
ourselves (no root needed). Many have more than one way in, so if one is taken or stays silent we try the next."""
import errno
import os
import select
import socket
import threading
import time

from gi.repository import GLib

import btdev as bt
import sysutil as su
from headphones import sdp
from headphones.base import Trouble

PATIENCE = 9    # seconds to go on trying. Right after someone hangs up, headphones hide their settings for a moment
PAUSE = 1.0     # seconds between tries
_worked = {}    # the way in that worked last time: {(headphones, service): channel}. In memory only


def hang_up(fd):
    """Ends the line itself, not only our copy of it. If there's another copy somewhere, just closing ours leaves the line open,
    and the headphones tell everyone they're taken."""
    try:
        s = socket.socket(fileno=fd)
    except OSError:
        return os.close(fd)  # not a socket
    try:
        s.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass  # the other side was first
    s.close()


class Link:
    """An open line. on_data(bytes) and on_close() are called from its own thread."""

    def __init__(self, fd):
        self.fd, self.on_data, self.on_close = fd, None, None
        self._stop, self._lock, self._started = False, threading.Lock(), False
        self._r, self._w = os.pipe()
        os.set_blocking(fd, False)

    def start(self):
        self._started = True
        threading.Thread(target=self._listen, name="headphones", daemon=True).start()

    def watch(self, gone):
        """gone() is called when they hang up, also if they already did."""
        self.on_close = gone
        if self._stop:
            gone()

    def write(self, data):
        with self._lock:
            if self._stop:
                raise Trouble("The headphones disconnected.")
            try:
                while data:
                    select.select([], [self.fd], [], 2)
                    data = data[os.write(self.fd, data):]
            except OSError:
                raise Trouble("The headphones stopped answering.") from None

    def close(self):
        self.on_close = None
        if not self._started:  # nobody's listening who could tidy up
            return self._end()
        self._stop = True
        try:
            os.write(self._w, b"x")
        except OSError:
            pass  # already closed

    def _end(self):
        with self._lock:
            self._stop = True
            if self.fd is None:
                return
            hang_up(self.fd)
            os.close(self._r)
            os.close(self._w)
            self.fd, self._w = None, -1  # (their numbers can belong to something else now)

    def _listen(self):
        try:
            while not self._stop:
                ready, _, _ = select.select([self.fd, self._r], [], [])
                if self._r in ready:
                    break
                data = os.read(self.fd, 4096)
                if not data:
                    break
                if self.on_data:
                    self.on_data(data)
        except OSError:
            pass  # they were switched off or went out of range
        self._end()
        if self.on_close:
            self.on_close()


class Line:
    """Finds the way in to one service and has a first talk there. open() runs in the background."""

    def __init__(self, uuid):
        self.uuid, self.closed = uuid, False

    def close(self):
        """You left: stop trying. (The Link has a close() of its own.)"""
        self.closed = True

    def open(self, path, talk):
        """talk(link) has the first talk and returns what you want back from here. If it raises Trouble, that wasn't the right
        way in, and it's tried with the next one."""
        if su.FAKE:
            raise Trouble("There are no real headphones in a test run.")
        if not hasattr(socket, "AF_BLUETOOTH"):
            raise Trouble("Python on this PC can't use Bluetooth by itself, so Tech Station can't reach their settings.")
        address, key = path.rsplit("/dev_", 1)[1].replace("_", ":"), (path, self.uuid)
        try:
            here = bt.call(bt.adapter_of(path), "org.freedesktop.DBus.Properties", "Get",
                           GLib.Variant("(ss)", (bt.ADAPTER, "Address")), 5).unpack()[0]
        except GLib.Error as e:
            raise Trouble(bt.explain(e)) from None
        until = time.monotonic() + PATIENCE
        while True:
            wrong, talked = Trouble(HIDDEN), False
            try:
                ways = sdp.channels(address, self.uuid, here)
            except OSError as e:
                ways, wrong = [], Trouble(why(e))
            for channel in sorted(ways, key=lambda c: c != _worked.get(key)):
                if self.closed:
                    break
                try:
                    link = Link(dial(address, channel, here))
                except OSError as e:
                    print("headphones, channel", channel, e)
                    wrong = wrong if talked else Trouble(why(e))
                    continue
                try:
                    out = talk(link)
                except Trouble as e:
                    link.close()
                    print("headphones, channel", channel, e)
                    wrong, talked = e, True
                    continue
                except Exception:
                    link.close()
                    raise
                _worked[key] = channel
                return out
            if self.closed:
                raise Trouble("Closed again before it opened.")
            if time.monotonic() + PAUSE > until:
                raise wrong
            time.sleep(PAUSE)


def dial(address, channel, here, timeout=6):
    """Connects over the radio with address `here`: with two Bluetooth adapters, the headphones are only on one of them."""
    with socket.socket(socket.AF_BLUETOOTH, socket.SOCK_STREAM, socket.BTPROTO_RFCOMM) as s:
        s.settimeout(timeout)
        s.bind((here, 0))
        s.connect((address, channel))
        return s.detach()


HIDDEN = ("The headphones are connected, but say their settings are taken. If their app is open on a phone, tablet or another PC, "
          "close it there and try again. If not, switch the headphones off and on: that usually frees them.")
TAKEN = ("The headphones won't let Tech Station into their settings. If their app is open on a phone, tablet or another PC, close it "
         "there and try again. If not, switch the headphones off and on.")
QUIET = "The headphones are connected, but don't answer. Try again, and if that doesn't help, switch them off and on."


def why(e):
    if isinstance(e, TimeoutError) or e.errno in (errno.ETIMEDOUT, errno.EHOSTDOWN, errno.EHOSTUNREACH):
        return QUIET
    if e.errno in (errno.ECONNREFUSED, errno.EBUSY, errno.EACCES, errno.ECONNRESET):
        return TAKEN
    return f"Couldn't reach their settings: {e.strerror or e}"
