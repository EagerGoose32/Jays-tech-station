"""python3 -m unittest discover tests   (Wi-Fi Hub and Phone Keys: their settings survive a file that can't be read. No radios or phones)"""
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
RECEIVER = os.path.join(ROOT, "addons", "phone-keys", "receiver")
sys.path.insert(0, os.path.join(ROOT, "addons", "wifi-hub"))
sys.path.append(RECEIVER)
import hubcore as hub  # noqa: E402
import phonekeys as pk  # noqa: E402


class Settings(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = t.name
        self.path = os.path.join(t.name, "config.json")

    def patch(self, obj, **new):
        for name, v in new.items():
            p = mock.patch.object(obj, name, v)
            p.start()
            self.addCleanup(p.stop)

    def write(self, text):
        with open(self.path, "w") as f:
            f.write(text if isinstance(text, str) else json.dumps(text))

    def saved(self):
        with open(self.path) as f:
            return json.load(f)

    def kept(self):
        found = []
        for n in os.listdir(self.dir):
            if ".damaged-" in n:
                with open(os.path.join(self.dir, n)) as f:
                    found.append(f.read())
        return found

    @contextlib.contextmanager
    def unreadable(self):
        """Something in the way that can't be read, also not by root."""
        os.rename(self.path, self.path + ".away")
        os.mkdir(self.path)
        try:
            yield
            self.assertTrue(os.path.isdir(self.path), "it was written over")
        finally:
            os.rmdir(self.path)
            os.rename(self.path + ".away", self.path)


class WifiHub(Settings):
    def setUp(self):
        super().setUp()
        self.told = []
        self.patch(hub, CONFIG_DIR=Path(self.dir), CONFIG_PATH=Path(self.path), log=lambda m: None,
                   notify=lambda *a: self.told.append(a))
        if hasattr(hub, "_last"):
            self.patch(hub, _last={}, _told=-1e9)

    def test_a_failed_read_wipes_nothing(self):
        mine = {**hub.DEFAULTS, "preferred": "onboard", "bt_off": {"A": 1}}
        self.write(mine)
        self.assertEqual(hub.load_config()["preferred"], "onboard")
        real, fails = Path.read_text, [OSError(5, "Input/output error")]
        with mock.patch.object(Path, "read_text", lambda p, *a, **k: (_ for _ in ()).throw(fails.pop()) if fails else real(p, *a, **k)):
            hub.update_config(bt_mode="usb")
        self.assertEqual(self.saved(), mine)
        fails.append(OSError(5, "Input/output error"))
        with mock.patch.object(Path, "read_text", lambda p, *a, **k: (_ for _ in ()).throw(fails.pop()) if fails else real(p, *a, **k)):
            hub.bt_note_off("B", True)
        self.assertEqual(self.saved(), mine)
        for t in threading.enumerate():
            if t is not threading.current_thread() and not t.daemon:
                t.join(5)
        self.assertEqual(len(self.told), 1)  # the watcher tries every few seconds, so it's not said each time

    def test_it_goes_on_with_what_it_knew(self):
        self.write({"preferred": "onboard"})
        hub.load_config()
        with self.unreadable():
            self.assertEqual(hub.load_config()["preferred"], "onboard")
        hub.update_config(bt_mode="usb")
        self.assertEqual((self.saved()["preferred"], self.saved()["bt_mode"]), ("onboard", "usb"))

    def test_a_damaged_file_is_kept(self):
        for bad in ('{"preferred": "onb', "", "[1]"):
            self.write(bad)
            hub.update_config(bt_mode="usb")
            self.assertEqual(self.saved()["bt_mode"], "usb")
            self.assertIn(bad, self.kept())

    def test_a_swap_leaves_your_other_changes(self):
        self.write({"preferred": "onboard"})

        def slow(iface, *a):
            hub.update_config(auto_return=False)  # you, meanwhile
            return "connected"
        states = {"usb0": {"state": "connected", "connection": "x"}, "in0": {"state": "unmanaged", "connection": None}}
        self.patch(hub, STATE_DIR=Path(self.dir), detect=lambda cfg=None: {"usb": "usb0", "onboard": "in0"}, device_states=lambda: states,
                   listen_only=lambda i: False, hosting_hotspot=lambda i: False, active_conn_uuid=lambda i: "u", wait_state=slow,
                   wifi_connections=lambda: [{"uuid": "u"}], conn_ifname=lambda u: "", run=lambda cmd, timeout=0: (slow(None) and 0, "", ""))
        ok, msg = hub.swap_to("usb")
        self.assertTrue(ok, msg)
        self.assertEqual((self.saved()["preferred"], self.saved()["last_conn"], self.saved()["auto_return"]), ("usb", "u", False))


class PhoneKeys(Settings):
    MINE = {"pin": "123456", "wifi": "off", "bt": False}

    def setUp(self):
        super().setUp()
        self.patch(pk, CONF_DIR=self.dir, CONF_PATH=self.path)
        self.err = io.StringIO()
        r = contextlib.redirect_stderr(self.err)
        r.__enter__()
        self.addCleanup(r.__exit__, None, None, None)

    def test_first_time(self):
        pin = pk.load_config()["pin"]
        self.assertEqual(self.saved()["pin"], pin)
        self.assertEqual(os.stat(self.path).st_mode & 0o777, 0o600)

    def test_a_failed_read_keeps_your_pin(self):
        self.write(self.MINE)
        for change in (pk.load_config, lambda: pk.set_and_save("usb", False)):
            with mock.patch("builtins.open", side_effect=[OSError(5, "Input/output error"), *[mock.DEFAULT] * 3]) as o, \
                    self.assertRaises(pk.ConfigError):
                change()
            self.assertEqual(o.call_count, 1)
            self.assertEqual(self.saved(), self.MINE)

    def test_a_damaged_file_is_kept(self):
        for bad in ('{"pin": "12', "", "[1]"):
            self.write(bad)
            pin = pk.load_config()["pin"]
            self.assertEqual(self.saved()["pin"], pin)
            self.assertIn(bad, self.kept())
            self.assertIn(pin, self.err.getvalue())  # you need to type it in again

    def receiver(self, known, steps):
        """Runs the receiver's loop, with something happening before each look at the settings."""
        cfg = {**pk.DEFAULTS, **self.MINE} if known else {**pk.DEFAULTS, "pin": "000000"}
        rx = pk.Receiver(cfg, None, known)
        seen, steps = [], iter(steps)

        def wait(_secs):
            seen.append(rx.cfg["pin"])
            step = next(steps, rx.stopping.set)
            step()
        rx.stopping.wait = wait
        with mock.patch.multiple(rx, start_bt=lambda: None, adb_loop=lambda: None, sync_tcp=lambda: None, write_status=lambda: None):
            rx.run()
        return rx, seen

    def test_the_receiver_finds_your_pin_later(self):
        self.write(self.MINE)
        away = self.unreadable()
        away.__enter__()
        rx, seen = self.receiver(False, [lambda: None, lambda: away.__exit__(None, None, None)])
        self.assertEqual(seen, ["000000", "000000", "123456"])
        self.assertFalse(rx.cfg["bt"])
        self.assertEqual(self.saved(), self.MINE)

    def test_the_receiver_repairs_a_damaged_file(self):
        self.write(self.MINE)
        _rx, seen = self.receiver(True, [lambda: self.write('{"pin"')])
        self.assertEqual(seen, ["123456", "123456"])
        self.assertEqual({k: self.saved()[k] for k in self.MINE}, self.MINE)
        self.assertEqual(self.kept(), ['{"pin"'])

    def test_the_command_says_so(self):
        folder = os.path.join(self.dir, ".config", "phone-keys")
        os.makedirs(os.path.join(folder, "config.json"))
        for cmd in ("new-pin", "status"):
            r = subprocess.run([sys.executable, os.path.join(RECEIVER, "phonekeys.py"), cmd], capture_output=True, text=True,
                               env={**os.environ, "HOME": self.dir})
            self.assertEqual(r.returncode, 1)
            self.assertIn("left as they are", r.stderr)
            self.assertNotIn("Traceback", r.stderr)
            self.assertNotIn("PIN:", r.stdout)


if __name__ == "__main__":
    unittest.main()
