"""The Bluetooth line to a pair of headphones' settings. BlueZ opens it for us (no root, no guessing channel numbers):
we say which service we want, it finds the channel and hands us a file descriptor."""
import os
import select
import threading
import time

from gi.repository import Gio, GLib

import btdev as bt
import sysutil as su
from headphones.base import Trouble

PATH = "/io/github/eagergoose32/jaystechstation/headphones"
XML = """<node><interface name='org.bluez.Profile1'>
<method name='Release'/>
<method name='NewConnection'><arg type='o' direction='in'/><arg type='h' direction='in'/><arg type='a{sv}' direction='in'/></method>
<method name='RequestDisconnection'><arg type='o' direction='in'/></method>
</interface></node>"""


_order = threading.Lock()  # one of us at a time talks to BlueZ about the service
_leaving = 0               # lines still letting go of it
_count = threading.Lock()


class Link:
    """An open line. on_data(bytes) and on_close() are called from its own thread."""

    def __init__(self, fd):
        self.fd, self.on_data, self.on_close = fd, None, None
        self._stop, self._lock = False, threading.Lock()
        self._r, self._w = os.pipe()
        os.set_blocking(fd, False)

    def start(self):
        threading.Thread(target=self._listen, name="headphones", daemon=True).start()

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
        self._stop = True
        try:
            os.write(self._w, b"x")
        except OSError:
            pass  # already closed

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
        with self._lock:
            self._stop = True
            for fd in (self.fd, self._r, self._w):
                os.close(fd)
        if self.on_close:
            self.on_close()


class Line:
    """Asks BlueZ for the line to one service. register() on the GTK thread, open() in the background."""

    def __init__(self, uuid):
        self.uuid, self.reg, self._fd, self._got = uuid, None, None, threading.Event()

    def register(self):
        if self.reg or su.FAKE:
            return
        self.reg = bt.bus().register_object(PATH, Gio.DBusNodeInfo.new_for_xml(XML).interfaces[0], self._called, None, None)

    def _called(self, _conn, _sender, _path, _iface, method, args, reply):
        if method == "NewConnection":
            fds = reply.get_message().get_unix_fd_list()
            self._drop()
            self._fd = fds.get(args.unpack()[1])  # our own copy
            self._got.set()
        reply.return_value(None)

    def _drop(self):
        if self._fd is not None:
            os.close(self._fd)
            self._fd = None

    def open(self, path, timeout=12):
        if su.FAKE:
            raise Trouble("There are no real headphones in a test run.")
        self._got.clear()
        opts = {"Name": GLib.Variant("s", "Tech Station headphones"), "Role": GLib.Variant("s", "client"),
                "AutoConnect": GLib.Variant("b", False)}
        # Home and the Headphones page both use this. Going from one to the other, the first has to be out before the
        # second gets in, or its goodbye would throw the second one out too
        until = time.monotonic() + 8
        while _leaving and time.monotonic() < until:
            time.sleep(0.03)
        with _order:
            if not self.reg:
                raise Trouble("Closed again before it opened.")
            try:
                bt.call("/org/bluez", "org.bluez.ProfileManager1", "RegisterProfile",
                        GLib.Variant("(osa{sv})", (PATH, self.uuid, opts)), 6)
            except GLib.Error as e:
                if "AlreadyExists" not in str(e):
                    raise Trouble(why(e)) from None
        try:
            bt.call(path, bt.DEV, "ConnectProfile", GLib.Variant("(s)", (self.uuid,)), timeout)
        except GLib.Error as e:
            raise Trouble(why(e)) from None
        if not self._got.wait(4) or self._fd is None:
            raise Trouble("The headphones are connected, but didn't open their settings. Switch them off and on, then try again.")
        fd, self._fd = self._fd, None
        return Link(fd)

    def close(self):
        """Lets go of the service, so the phone app (or another program) can have it. Call it on the GTK thread."""
        global _leaving
        if not self.reg:
            return
        bt.bus().unregister_object(self.reg)
        self.reg = None
        self._drop()
        with _count:
            _leaving += 1
        su.background(self._forget)

    @staticmethod
    def _forget():
        global _leaving
        try:
            with _order:
                bt.call("/org/bluez", "org.bluez.ProfileManager1", "UnregisterProfile", GLib.Variant("(o)", (PATH,)), 5)
        except GLib.Error:
            pass  # it was never registered
        finally:
            with _count:
                _leaving -= 1


def why(e):
    t = str(e).lower()
    if any(x in t for x in ("refused", "busy", "in progress", "inprogress", "already connected", "alreadyconnected",
                            "not permitted", "notpermitted")):
        return ("Something else is using the headphones' settings. Close the headphones' app on your phone (and any other "
                "headphone program on this PC), then try again.")
    return bt.explain(e)
