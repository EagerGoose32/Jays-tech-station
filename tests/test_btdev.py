"""python3 -m unittest discover tests   (no Bluetooth needed: sorting devices, and explaining what went wrong)"""
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(ROOT, "app"))
import btdev as bt  # noqa: E402

import sysutil as su  # noqa: E402

A = "/org/bluez/hci0"


def dev(n, **props):
    return f"{A}/dev_{n}", {bt.DEV: {"Address": f"AA:BB:CC:00:00:0{n}", **props}}


class OnACable(unittest.TestCase):
    """What Linux says about a controller's battery: a few small files."""

    def files(self, status, cap="45", usb=()):
        base, ports = "/sys/class/power_supply/ps-controller-battery-aa:bb:cc:00:00:01", "/sys/bus/usb/devices"
        have = {base + "/status": status + "\n", base + "/capacity": cap + "\n"}
        for i, (vendor, product) in enumerate(usb):
            have.update({f"{ports}/1-{i}/idVendor": vendor + "\n", f"{ports}/1-{i}/idProduct": product + "\n"})
        dirs = {"/sys/class/power_supply": ["AC", base.rsplit("/", 1)[1]], ports: ["1-0:1.0"] + [f"1-{i}" for i in range(len(usb))]}
        for name, fake in (("read", lambda p, *_a: have.get(p, "")), ("listdir", lambda p: dirs.get(p, []))):
            p = mock.patch.object(su, name, fake)
            p.start()
            self.addCleanup(p.stop)
        return dev(1, Name="Wireless Controller", Alias="Wireless Controller", Connected=True)[1][bt.DEV]

    def line(self, *a, **kw):
        d = self.files(*a, **kw)
        return bt.power_line(d, bt.battery(d))

    def test_where_it_charges(self):
        self.assertEqual(self.line("Charging"), "Charging from a USB charger · 45%")
        self.assertEqual(self.line("Charging", usb=[("1d6b", "0002"), ("054c", "09cc")]), "Charging from this PC · 45%")
        self.assertEqual(self.line("Full", "100"), "Full, still on a USB charger")
        self.assertEqual(self.line("Discharging"), "")

    def test_bluez_knows_the_percentage_but_not_the_cable(self):
        d = self.files("Charging")
        self.assertEqual(bt.battery(d, 40), [("Battery", 40, True)])
        self.assertEqual(bt.battery({**d, "Connected": False}, 40), [("Battery", 40, False)])

    def test_other_things_just_charge(self):
        d = {**self.files("Charging", "80"), "Name": "Some keyboard"}
        self.assertEqual(bt.power_line(d, []), "Charging · 80%")


def pad(radio=0, n=1, **props):
    return f"/org/bluez/hci{radio}/dev_{n}", {bt.DEV: {"Address": f"AA:BB:CC:00:00:0{n}", "Name": "Wireless Controller",
                                                      "Trusted": True, "Bonded": False, "Connected": False, **props}}


def radio(n, on=True):
    return f"/org/bluez/hci{n}", {bt.ADAPTER: {"Address": f"00:00:00:00:00:0{n}", "Powered": on}}


class HalfPaired(unittest.TestCase):
    """What the cable leaves behind: trusted, never really paired."""

    def setUp(self):
        self.conf, self.usb = "#ClassicBondedOnly=true\n", False
        for name, fake in (("read", lambda p, *_a: self.conf if p.endswith("input.conf") else ""),):
            p = mock.patch.object(su, name, fake)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(bt, "ds4_on_usb", lambda: self.usb)
        p.start()
        self.addCleanup(p.stop)

    def half(self, *devices):
        return bt.half_paired(dict(devices))

    def test_spots_it(self):
        self.assertEqual(self.half(pad()), pad()[0])
        self.assertEqual(self.half(pad(Connected=True)), pad()[0])
        self.assertIsNone(self.half(pad(Bonded=True)))
        self.assertIsNone(self.half(pad(Trusted=False, Connected=True)))   # being paired right now
        self.assertIsNone(self.half(pad(Name="Some mouse")))
        old = pad()
        del old[1][bt.DEV]["Bonded"]                                       # an older BlueZ doesn't say
        self.assertIsNone(self.half(old))

    def test_a_leftover_on_the_other_radio(self):
        self.assertIsNone(self.half(pad(0), pad(1, Bonded=True)))
        self.assertEqual(self.half(pad(0, Connected=True), pad(1, Bonded=True)), pad(0)[0])  # but that's the one it calls
        self.assertEqual(self.half(pad(0, 1, Bonded=True), pad(0, 2)), pad(0, 2)[0])         # someone else's is fine

    def test_leftovers(self):
        def extra(*devices):
            return bt.leftovers(dict(devices))
        self.assertEqual(extra(pad(1), pad(0, Bonded=True, Connected=True)), {pad(1)[0]})
        self.assertFalse(extra(pad(1)))                                          # the only one there is: that's for "Fix it"
        self.assertFalse(extra(pad(1), pad(0, 2, Bonded=True)))                  # a different controller
        self.assertFalse(extra(pad(1, Connected=True), pad(0, Bonded=True)))     # the one it calls: "Fix it" too
        self.assertFalse(extra(pad(1, Bonded=True), pad(0, Bonded=True)))        # two good ones
        self.assertFalse(extra(pad(1, Trusted=False), pad(0, Bonded=True)))      # being paired right now
        self.assertFalse(extra(pad(1, Name="Some mouse"), pad(0, Name="Some mouse", Bonded=True)))
        self.conf = "[General]\nClassicBondedOnly=false\n"
        self.assertFalse(extra(pad(1), pad(0, Bonded=True)))

    def test_forgets_only_the_leftover(self):
        objs, gone = dict([pad(1), pad(0, Bonded=True)]), []
        for name, fake in (("objects", lambda: objs), ("forget", gone.append)):
            p = mock.patch.object(bt, name, fake)
            p.start()
            self.addCleanup(p.stop)
        bt.forget_leftover(pad(0)[0])
        self.assertFalse(gone)          # never the good one
        bt.forget_leftover(pad(1)[0])
        self.assertEqual(gone, [pad(1)[0]])
        gone.clear()
        objs.update([pad(1, Bonded=True)])  # it got paired since the page was drawn
        bt.forget_leftover(pad(1)[0])
        self.assertFalse(gone)

    def test_not_when_it_works(self):
        self.usb = True
        self.assertIsNone(self.half(pad()))
        self.usb, self.conf = False, "[General]\nClassicBondedOnly=false\n"
        self.assertIsNone(self.half(pad()))


class PairAgain(unittest.TestCase):
    """The whole repair, with a pretend BlueZ: hci0 is a USB adapter with headphones on it, hci1 the built-in one."""
    ADDRESS = "AA:BB:CC:00:00:01"

    def setUp(self):
        self.objs = dict([radio(0), radio(1), pad(0), dev(2, Name="Buds", Connected=True, UUIDs=["0000110b-0000"])])
        self.said, self.did, self.deaf, self.bonds, self.power = [], [], set(), True, (45, "Discharging")
        self.stop, self.fail = False, None

        def search(r, on, kind="auto"):
            self.did.append(("search" if on else "quiet", r[-4:]))
            if on:
                self.assertEqual(kind, "bredr")
                if r not in self.deaf:
                    self.objs.update([pad(int(r[-1]), Trusted=False)])

        def pair(path):
            self.did.append(("pair", path.split("/")[3]))
            if self.fail:
                raise self.fail
            self.objs[path][bt.DEV].update(Trusted=True, Bonded=self.bonds)
        for name, fake in (("objects", lambda: {p: {k: dict(v) for k, v in i.items()} for p, i in self.objs.items()}), ("search", search),
                           ("pair", pair), ("forget", lambda p: (self.did.append(("forget", p.split("/")[3])), self.objs.pop(p))),
                           ("pad_power", lambda _m: self.power), ("radios", lambda o: {
                               p: {"name": "USB adapter" if p.endswith("0") else "Built-in", "on": i[bt.ADAPTER]["Powered"]}
                               for p, i in o.items() if bt.ADAPTER in i})):
            p = mock.patch.object(bt, name, fake)
            p.start()
            self.addCleanup(p.stop)
        real = bt._wait
        p = mock.patch.object(bt, "_wait", lambda ok, _secs, stop: real(ok, 0.05, stop))
        p.start()
        self.addCleanup(p.stop)
        self.agent = mock.Mock(expecting=None)

    def go(self):
        return bt.pair_again(self.ADDRESS, self.said.append, lambda: self.stop, self.agent)

    def test_on_the_radio_without_the_headphones(self):
        self.assertEqual(self.go(), "works")
        self.assertEqual(self.did, [("forget", "hci0"), ("search", "hci1"), ("quiet", "hci1"), ("pair", "hci1")])
        self.assertEqual(self.agent.expecting, pad(1)[0])
        self.assertIn(dev(2)[0], self.objs)                                # the headphones are still there

    def test_the_other_radio_if_that_one_hears_nothing(self):
        self.deaf = {"/org/bluez/hci1"}
        self.assertEqual(self.go(), "works")
        self.assertEqual(self.did[-1], ("pair", "hci0"))
        self.assertIn("double-flashing", self.said[1])
        self.deaf.add("/org/bluez/hci0")
        self.assertEqual(self.go(), "unseen")

    def test_never_leaves_it_half_paired(self):
        self.bonds = False
        with self.assertRaisesRegex(RuntimeError, "halfway"):
            self.go()
        self.assertFalse([p for p, i in self.objs.items() if i.get(bt.DEV, {}).get("Trusted")])

    def test_says_what_went_wrong(self):
        self.fail = bt.GLib.Error("GDBus.Error:org.bluez.Error.AuthenticationFailed: Authentication Failed")
        with self.assertRaises(bt.GLib.Error):
            self.go()
        self.fail, self.power = None, None                                 # paired, but no buttons
        self.assertEqual(self.go(), "paired")
        self.assertIn("tap PS", self.said[-1])

    def test_stops_when_you_close_it(self):
        self.stop = True
        self.assertEqual(self.go(), "stopped")
        self.assertEqual(self.did[-1], ("quiet", "hci1"))                  # and doesn't keep searching

    def test_bluetooth_is_off(self):
        for p in ("/org/bluez/hci0", "/org/bluez/hci1"):
            self.objs[p][bt.ADAPTER]["Powered"] = False
        with self.assertRaisesRegex(RuntimeError, "off"):
            self.go()
        self.assertIn(pad(0)[0], self.objs)                                # nothing forgotten for nothing


class Devices(unittest.TestCase):
    def test_yours_and_others(self):
        objs = dict([dev(1, Name="Zed", Paired=True), dev(2, Name="Buds", Paired=True, Connected=True),
                     dev(3, Name="Far", RSSI=-90), dev(4, Name="Near", RSSI=-40), dev(5, Alias="AA-BB-CC-00-00-05", RSSI=-20),
                     dev(6, Name="Gone"), dev(7, Name="Watch", Bonded=True)])
        objs[f"{A}/dev_2"]["org.bluez.Battery1"] = {"Percentage": 63}
        mine, others = bt.devices(objs)
        self.assertEqual([d["Name"] for _p, d, _b in mine], ["Buds", "Watch", "Zed"])       # connected first
        self.assertEqual(mine[0][2], [("Battery", 63, False)])
        self.assertEqual([bt.name_of(d) for _p, d, _b in others], ["Near", "Far", "AA-BB-CC-00-00-05"])  # nameless last

    def test_battery_zero_is_a_level(self):
        self.assertEqual(bt.battery({"Connected": True}, 0), [("Battery", 0, False)])
        self.assertEqual(bt.battery({"Connected": True, "Address": "AA:BB:CC:00:00:99"}), [])

    def test_names(self):
        self.assertFalse(bt.has_name({"Name": "AA-BB-CC-00-00-01", "Address": "AA:BB:CC:00:00:01"}))
        self.assertFalse(bt.has_name({"Alias": "x"}))
        self.assertEqual(bt.name_of({"Name": "Wireless Controller"}), "DualShock 4")
        self.assertEqual(bt.name_of({"Name": "Wireless Controller", "Alias": "Red pad"}), "Red pad")

    def test_drawings_and_battery_words(self):
        self.assertEqual(bt.drawing_of({"Icon": "audio-headset"}), "headphones")
        self.assertEqual(bt.drawing_of({"Name": "Wireless Controller"}), "gamepad-2")
        self.assertEqual(bt.drawing_of({"Name": "Thing"}), "bluetooth")
        for n in [*bt.DRAWN.values(), "bluetooth"]:
            self.assertTrue(os.path.exists(os.path.join(ROOT, "app", "icons", n + ".svg")), n)
        self.assertEqual(bt.battery_text([("Battery", 80, True)]), "80% ⚡")
        self.assertEqual(bt.battery_text([("Left", 80, False), ("Right", 75, False)]), "Left 80% · Right 75%")

    def test_adapter_of(self):
        self.assertEqual(bt.adapter_of(f"{A}/dev_1"), A)


class Explain(unittest.TestCase):
    def test_plain_english(self):
        for err, word in (("GDBus.Error:org.bluez.Error.Failed: br-connection-page-timeout", "No answer"),
                          ("GDBus.Error:org.bluez.Error.Failed: br-connection-profile-unavailable", "sound system"),
                          ("GDBus.Error:org.bluez.Error.Failed: br-connection-key-missing", "Forget"),
                          ("GDBus.Error:org.bluez.Error.AuthenticationCanceled: Authentication Canceled", "cancelled"),
                          ("GDBus.Error:org.bluez.Error.AuthenticationTimeout: Authentication Timeout", "gave up"),
                          ("GDBus.Error:org.bluez.Error.AuthenticationRejected: Authentication Rejected", "turned this PC away"),
                          ("GDBus.Error:org.bluez.Error.ConnectionAttemptFailed: Page Timeout", "No answer"),
                          ("GDBus.Error:org.bluez.Error.InProgress: Operation already in progress", "already working"),
                          ("GDBus.Error:org.bluez.Error.NotReady: Resource Not Ready", "radio is off"),
                          ("GDBus.Error:org.freedesktop.DBus.Error.ServiceUnknown: The name org.bluez was not provided by any "
                           ".service files", "isn't running")):
            self.assertIn(word, bt.explain(err), err)

    def test_unknown_error_is_shown_without_the_jargon(self):
        self.assertEqual(bt.explain("GDBus.Error:org.bluez.Error.Failed: strange thing"), "Didn't work: strange thing")


if __name__ == "__main__":
    unittest.main()
