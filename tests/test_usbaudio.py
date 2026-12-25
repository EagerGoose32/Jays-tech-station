"""python3 -m unittest discover tests   (sound over a USB cable: who's there, what they can do, and the switches for it)"""
import json
import os
import sys
import tempfile
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "app"), HERE]
import bench  # noqa: E402
import sysutil as su  # noqa: E402
import usbaudio as ua  # noqa: E402
import volume  # noqa: E402
from test_home_window import CANS, SCREEN, Home, PretendLine, Settings, until  # noqa: E402
from test_rooms import Pretend  # noqa: E402

STREAM = """Sonova Consumer Hearing ACCENTUM Plus at usb-0000:00:14.0-2, full speed : USB Audio

Playback:
  Status: Stop
  Interface 1
    Altset 1
    Format: S16_LE
    Channels: 2
    Endpoint: 0x01 (1 OUT) (ADAPTIVE)
    Rates: 44100, 48000
    Bits: 16
  Interface 1
    Altset 2
    Format: S32_LE
    Channels: 2
    Rates: 48000, 96000
    Bits: 24

Capture:
  Status: Stop
  Interface 2
    Altset 1
    Format: S16_LE
    Channels: 1
    Rates: 8000 - 48000 (continuous)
    Bits: 16
"""
CARD = "alsa_card.usb-Sonova_Consumer_Hearing_ACCENTUM_Plus_000-00"
OUT, MIC = (CARD.replace("card", x) + ".analog-stereo" for x in ("output", "input"))
BOTH, ONLY = "output:analog-stereo+input:mono-fallback", "output:analog-stereo"
SAYS = {
    "pactl -f json list cards": [
        {"name": "alsa_card.pci-0000_00_1f.3", "properties": {"device.bus": "pci", "alsa.card": "0"}},
        {"name": CARD, "active_profile": BOTH,
         "properties": {"device.bus": "usb", "alsa.card": "1", "device.product.name": "ACCENTUM Plus", "device.vendor.name": "Sonova Consumer Hearing"},
         "profiles": {"off": {"description": "Off", "available": True}, BOTH: {"available": True}, ONLY: {"available": True},
                      "output:iec958-stereo": {"description": "Digital Stereo (IEC958) Output", "available": True},
                      "input:mono-fallback": {"available": False}, "pro-audio": {"available": True}}},
        {"name": "alsa_card.usb-Fancy_DAC-00", "active_profile": ONLY, "profiles": {ONLY: {}},
         "properties": {"alsa.card": "2", "device.description": "Fancy DAC"}}],
    "pactl -f json list sinks": [
        {"name": OUT, "index": 5, "description": "Sonova Consumer Hearing ACCENTUM Plus Analog Stereo", "volume": {"l": {"value_percent": "40%"}}},
        {"name": "alsa_output.usb-Fancy_DAC-00.analog-stereo", "index": 6, "description": "Fancy DAC Analog Stereo"}],
    "pactl -f json list sources": [{"name": OUT + ".monitor"}, {"name": MIC}],
}


class Cable(Pretend):
    def setUp(self):
        super().setUp()
        for k, v in SAYS.items():
            su._fake_cmds[k] = json.dumps(v)
        su._fake_cmds["pactl get-default-sink"] = OUT + "\n"

    def plug(self):
        self.put("/proc/asound/card0/id", "PCH")
        self.put("/proc/asound/card1/usbid", "3542:1000\n")
        self.put("/proc/asound/card1/stream0", STREAM)
        self.put("/proc/asound/card2/usbid", "1234:0001\n")


class WhosThere(Cable):
    def test_asks_nobody_when_nothing_is_plugged_in(self):
        self.put("/proc/asound/card0/id", "PCH")
        with mock.patch.object(su, "run", side_effect=AssertionError("asked")):
            self.assertEqual(ua.devices(), [])

    def test_headphones_first(self):
        self.plug()
        cans, dac = ua.devices()
        self.assertEqual((cans["name"], cans["maker"], cans["kind"], cans["sennheiser"], cans["here"], cans["pct"], cans["id"]),
                         ("ACCENTUM Plus", "Sennheiser", "headphones", True, True, 40, "3542:1000"))
        self.assertEqual((cans["sink"], cans["source"], cans["best"], cans["rates"]), (OUT, MIC, "up to 24-bit, 96 kHz", [44100, 48000, 96000]))
        self.assertEqual(cans["jobs"], [("off", "Off"), (BOTH, "Sound and microphone"), (ONLY, "Sound only"),
                                        ("output:iec958-stereo", "Sound only: Digital Stereo (IEC958) Output"),
                                        ("pro-audio", "Raw, for music software (Pro Audio)")])
        self.assertEqual((dac["name"], dac["kind"], dac["sennheiser"], dac["here"], dac["best"]), ("Fancy DAC", "sound", False, False, ""))

    def test_formats(self):
        self.plug()
        f = ua.formats(1)
        self.assertEqual(f["play"], [[16, [44100, 48000]], [24, [48000, 96000]]])
        self.assertEqual(f["rec"], [[16, [44100, 48000]]])  # "8000 - 48000 (continuous)"
        self.assertEqual(ua.formats("9"), {"play": [], "rec": []})

    def test_whats_playing(self):
        self.put("/proc/asound/card1/pcm0p/sub0/hw_params", "closed\n")
        self.assertEqual(ua.playing(1), "")
        self.put("/proc/asound/card1/pcm0p/sub0/hw_params", "access: MMAP_INTERLEAVED\nformat: S24_3LE\nchannels: 2\nrate: 44100 (44100/1)\n")
        self.assertEqual(ua.playing(1), "24-bit, 44.1 kHz")

    def test_names(self):
        self.assertEqual([ua.clean(n) for n in ("Sennheiser BTD 600", "Sonova Consumer Hearing GmbH MOMENTUM 4", "Sennheiser", "HD_Audio thing", "Momentum")],
                         ["BTD 600", "MOMENTUM 4", "Sennheiser", "HD Audio thing", "Momentum"])
        kinds = [ua.kind_of(*a) for a in (("BTD 600",), ("BTD-800",), ("HDB 630",), ("USB Headset",), ("Thing", "", "headset"), ("DualShock 4", "054c"),
                                          ("Profile", "", "", False), ("Scarlett Solo",))]
        self.assertEqual(kinds, ["dongle", "dongle", "headphones", "headphones", "headphones", "gamepad", "mic", "sound"])
        self.assertEqual(volume.nice({"name": OUT, "description": "Sonova Consumer Hearing ACCENTUM Plus Analog Stereo"}), ("ACCENTUM Plus", "🎧"))
        self.assertEqual(volume.nice({"name": MIC, "description": "ACCENTUM Plus Mono"}), ("ACCENTUM Plus", "🎙"))

    def test_the_same_ones_over_bluetooth(self):
        self.plug()
        cans, dac = ua.devices()
        self.assertTrue(ua.same(cans, {"Name": "ACCENTUM Plus", "Alias": "Jay's cans"}))
        self.assertTrue(ua.same(cans, {"Alias": "Sennheiser Accentum Plus Wireless"}))
        self.assertFalse(ua.same(cans, {"Name": "ACCENTUM"}))  # another model
        self.assertFalse(ua.same(dac, {"Name": "Fancy DAC"}))
        self.assertFalse(ua.same(cans, {}))

    def test_the_lab_knows_them(self):
        self.usb("1-1", "3542", "1000", "Sonova Consumer Hearing", "ACCENTUM Plus", kinds=[("01", "01"), ("01", "02")])
        self.usb("1-2", "1234", "0001", "Fancy", "DAC", kinds=[("01", "01")])
        self.usb("1-3", "046d", "0825", "Logitech", "Webcam", kinds=[("0e", "01"), ("01", "01")])
        self.assertEqual([(c["kind"], c["name"], c["do"]) for c in bench.gear()],
                         [("headphones", "ACCENTUM Plus", "page:headphones"), ("sound", "DAC", "page:audio")])


class Changing(Cable):
    def setUp(self):
        super().setUp()
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.file, self.ran, self.allowed, self.up = os.path.join(t.name, "a", "b.conf"), [], "[ 48000 ]", True

        def run(cmd, **_k):
            self.ran.append(cmd)
            if cmd[0] == "pw-metadata":
                if not self.up:
                    return 1, "", "no"
                if len(cmd) == 6:
                    self.allowed = cmd[5]
                    return 0, "", ""
                return 0, f"Found \"settings\" metadata 31\nupdate: id:0 key:'clock.allowed-rates' value:'{self.allowed}' type:''\n", ""
            return 0, "", ""
        for obj, name, new in ((ua, "DROPIN", self.file), (su, "run", run)):
            p = mock.patch.object(obj, name, new)
            p.start()
            self.addCleanup(p.stop)

    def test_rate_goes_along_and_back(self):
        self.allowed = "[ 48000, 32000 ]"  # you had something of your own
        self.assertEqual(ua.follow(True, [96000, 44100, 12345]), "")
        with open(self.file) as f:
            self.assertIn("default.clock.allowed-rates = [ 44100 48000 96000 ]", f.read())
        self.assertEqual((ua.following(), self.allowed), (True, "[ 44100 48000 96000 ]"))
        ua.follow(True, [44100])  # twice doesn't forget what you had
        self.assertEqual(ua.follow(False), "")
        self.assertEqual((ua.following(), self.allowed), (False, "[ 48000 32000 ]"))
        ua.follow(False)  # nothing to take away

    def test_no_pipewire_right_now(self):
        self.up = False
        self.assertIn("log in", ua.follow(True, [44100]))
        self.assertTrue(ua.following())
        self.up = True
        ua.follow(False)
        self.assertEqual(self.allowed, "[ 48000 ]")

    def test_only_jobs_it_has(self):
        d = {"card": CARD, "jobs": [(ONLY, "Sound only")]}
        self.assertEqual(ua.use_for(d, ONLY), "")
        self.assertEqual(self.ran, [["pactl", "set-card-profile", CARD, ONLY]])
        self.assertTrue(ua.use_for(d, "output:other"))
        self.assertEqual(len(self.ran), 1)


@unittest.skipUnless(SCREEN, "needs a screen")
class PluggingIn(Settings):
    def setUp(self):
        super().setUp()
        self.told = []
        self.a = ua.Arrivals(lambda _t, text: self.told.append(text))
        self.addCleanup(self.a.stop)

    def dev(self, here=False, **kw):
        return {"id": "3542:1000", "sink": OUT, "name": "ACCENTUM Plus", "here": here, **kw}

    def look(self):
        self.a.look()
        self.assertTrue(until(lambda: not self.a._busy))
        until(lambda: False, 0.1)

    def test_only_what_you_picked_and_only_when_its_new(self):
        self.a.settle()
        self.assertEqual(self.a._tick, 0)          # you picked nothing, so it doesn't even listen
        self.wired = [self.dev()]
        ua.set_auto("3542:1000", True)
        self.a.settle()
        self.assertTrue(until(lambda: self.a.known == {OUT}))
        self.assertEqual(self.did, [])             # it was already there
        self.wired = []
        self.look()
        self.wired = [self.dev(), self.dev(id="other", sink="dac")]
        self.look()
        self.assertEqual((self.did, self.told), ([("to", OUT)], ["Sound goes to ACCENTUM Plus now."]))
        self.look()                                # moving it away yourself is fine
        self.assertEqual(len(self.did), 1)
        ua.set_auto("3542:1000", False)
        self.a.settle()
        self.assertEqual((self.a._tick, ua.auto()), (0, []))

    def test_already_there(self):
        ua.set_auto("3542:1000", True)
        self.a.settle()
        self.assertTrue(until(lambda: self.a.known == set()))
        self.wired = [self.dev(here=True)]
        self.look()
        self.assertEqual(self.did, [])


FULL = {"id": "3542:1000", "card": CARD, "num": "1", "name": "ACCENTUM Plus", "sennheiser": True, "maker": "Sennheiser", "kind": "headphones",
        "sink": OUT, "source": MIC, "here": False, "pct": 40, "jobs": [(BOTH, "Sound and microphone"), (ONLY, "Sound only")], "job": BOTH,
        "best": "up to 24-bit, 96 kHz", "rates": [44100, 48000]}


@unittest.skipUnless(SCREEN, "needs a screen")
class OnThePages(Settings):
    def setUp(self):
        super().setUp()
        from gi.repository import Gtk
        import ui
        import pages.headphones as hpage
        ui.install_css()
        self.said, self.jobs = [], []
        for obj, name, new in ((ua, "following", lambda: False), (ua, "playing", lambda _n: "24-bit, 48 kHz"),
                               (hpage, "Line", PretendLine),
                               (ua, "use_for", lambda d, j: self.jobs.append((d["name"], j)) or "")):
            p = mock.patch.object(obj, name, new)
            p.start()
            self.addCleanup(p.stop)
        self.win = Gtk.Window()
        self.page = hpage.HeadphonesPage(types.SimpleNamespace(win=self.win, say=self.said.append, pages=[], arrivals=None))
        self.win.add(self.page.widget)
        self.win.show_all()
        self.addCleanup(self.win.destroy)
        self.addCleanup(self.page.hidden)

    def test_nothing_plugged_in(self):
        self.page.shown()
        self.assertTrue(until(lambda: self.page.d))
        self.assertFalse(self.page.cable.widget.get_visible())
        self.assertTrue(self.page.ways.get_visible())  # a Sennheiser all the same

    def test_only_on_the_cable(self):
        self.objs, self.wired = {}, [FULL, dict(FULL, card="dac", kind="sound", sennheiser=False, name="DAC")]
        self.page.shown()
        self.assertTrue(until(lambda: self.page.wired))
        self.assertEqual((list(self.page.cable.rows), self.page.name.get_text()), ([CARD], "ACCENTUM Plus"))
        self.assertIn("pair them", self.page.sub.get_text())
        self.assertFalse(self.page.both_row.get_visible())
        row = self.page.cable.rows[CARD]
        self.assertTrue(until(lambda: row.go.get_mapped() and row.slider.get_mapped() and self.page.cable.match_row.get_mapped()))
        self.assertEqual(row.now.get_text(), "Playing right now at 24-bit, 48 kHz")
        row.go.clicked()
        self.assertTrue(until(lambda: self.did == [("to", OUT)]))
        row._job(ONLY)
        self.assertTrue(until(lambda: self.jobs == [("ACCENTUM Plus", ONLY)]))
        row.auto.set_active(True)
        self.assertEqual(ua.auto(), ["3542:1000"])
        row.slider.set_value(55)
        self.assertTrue(until(lambda: ("volume", 55) in self.did))

    def test_on_both(self):
        self.wired = [dict(FULL, here=True)]
        self.page.shown()
        self.assertTrue(until(lambda: self.page.wired_with and self.page.state))
        self.assertTrue(until(lambda: self.page.both.get_mapped() and self.page.drop.get_mapped()))
        self.assertIn("On Bluetooth and the USB cable", self.page.sub.get_text())
        self.assertIn("noise", self.page.rows)  # the settings are still there
        self.page.drop.clicked()
        self.assertTrue(until(lambda: ("off", CANS) in self.did))
        self.assertEqual(self.did, [("to", OUT), ("off", CANS)])  # the sound first


class OnHome(Home):
    """Home, with something on a cable."""

    def setUp(self):
        super().setUp()
        self.wired = [FULL]
        self.home.devices.refresh()
        self.assertTrue(until(lambda: self.home.devices.wired))

    def test_a_card_for_the_cable(self):
        box = self.home.devices
        card = box.cards["usb:" + CARD]
        self.assertEqual((card.name.get_text(), card.sub.get_text()), ("ACCENTUM Plus", "USB cable · not in use"))
        card.off.activate()
        self.assertTrue(until(lambda: ("to", OUT) in self.did))
        self.wired = [dict(FULL, here=True)]
        self.sound["name"] = OUT
        self.home.sound.refresh()  # Home hears that the sound moved, and looks
        self.assertTrue(until(lambda: card.sub.get_text() == "USB cable · in use"))
        self.assertIs(box.cards["usb:" + CARD], card)
        card.more.activate()
        self.assertEqual(self.went[-1], "headphones")

    def test_without_bluetooth(self):
        self.objs = {}
        self.home.devices.refresh()
        self.assertTrue(until(lambda: list(self.home.devices.cards) == ["usb:" + CARD]))
        self.assertTrue(self.home.devices.widget.get_visible())
        self.assertFalse(self.home.devices.offers.get_visible())


for _n in [n for n in dir(Home) if n.startswith("test_")]:  # Home's own tests run where they live
    setattr(OnHome, _n, None)
del Home, Pretend, Settings


if __name__ == "__main__":
    unittest.main()
