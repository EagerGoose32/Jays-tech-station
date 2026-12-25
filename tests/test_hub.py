"""python3 -m unittest discover tests   (what Home's volume, folders, drives and screen moods do, without a screen)"""
import json
import os
import sys
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
import drives  # noqa: E402
import moods  # noqa: E402
import shelf  # noqa: E402
import sysutil as su  # noqa: E402
import volume  # noqa: E402


def sink(i, name, desc, pct, state="RUNNING", mute=False):
    return {"index": i, "name": name, "description": desc, "state": state, "mute": mute, "volume": {"fl": {"value_percent": f"{pct}%"}}}


class Volume(unittest.TestCase):
    def setUp(self):
        self.ran = []
        self.says = {"pactl -f json list sinks": json.dumps([
            sink(1, "bluez_output.x", "ACCENTUM Plus", 62), sink(2, "alsa.sofhdadsp__sink", "Speaker", 45, "SUSPENDED"),
            sink(3, "hdmi3", "HDMI / DisplayPort 3 Output", 100, "SUSPENDED")]),
            "pactl get-default-sink": "bluez_output.x\n",
            "pactl -f json list sink-inputs": json.dumps([{"index": 11, "sink": 2}])}

        def run(cmd, **_k):
            self.ran.append(" ".join(cmd))
            return (0, self.says[" ".join(cmd)], "") if " ".join(cmd) in self.says else (0, "", "")
        p = mock.patch.object(su, "run", run)
        p.start()
        self.addCleanup(p.stop)

    def test_now(self):
        n = volume.now()
        self.assertEqual((n["pct"], n["mute"], n["title"], n["icon"]), (62, False, "ACCENTUM Plus", "headphones"))
        self.assertEqual([t for _n, t in n["outputs"]], ["ACCENTUM Plus", "Laptop speakers / headphone jack"])  # no empty HDMI port

    def test_no_sound_system(self):
        self.says = {}
        self.assertIsNone(volume.now())

    def test_changing_it(self):
        volume.set_to(170)
        volume.mute(True)
        volume.send_to("bluez_output.x")
        self.assertIn("pactl set-sink-volume @DEFAULT_SINK@ 150%", self.ran)
        self.assertIn("pactl set-sink-mute @DEFAULT_SINK@ 1", self.ran)
        self.assertEqual(self.ran[-1], "pactl move-sink-input 11 bluez_output.x")


class Shelf(unittest.TestCase):
    def test_folder_drawings(self):
        with mock.patch.object(shelf, "usual", list):
            for path, icon in (("/media/me/Movies", "clapperboard"), ("/x/FLAC", "music"), ("/x/Holiday photos", "image"), ("/x/stuff", "folder")):
                self.assertEqual(shelf.folder_icon(path), icon)
                self.assertTrue(os.path.exists(os.path.join(os.path.dirname(shelf.__file__), "icons", icon + ".svg")))

    def test_why_a_folder_does_not_open(self):
        self.assertEqual(shelf.there(os.path.dirname(__file__)), "")
        self.assertEqual(shelf.there("/media/me/Nope"), "Not plugged in")
        self.assertIn("isn't there", shelf.there("/home/nobody/Nope"))
        self.assertEqual(shelf.open_folder("/media/me/Nope"), "Nope: not plugged in.")

    def test_finding_apps(self):
        apps = [types.SimpleNamespace(get_display_name=lambda n=n: n) for n in ("Firefox", "Files", "LibreOffice Writer", "Profile Editor")]
        with mock.patch.object(shelf, "apps", lambda: apps):
            names = lambda q: [a.get_display_name() for a in shelf.find(q)]  # noqa: E731
            self.assertEqual(names("fi"), ["Files", "Firefox"])
            self.assertEqual(names("writer"), ["LibreOffice Writer"])
            self.assertEqual(names("f"), [])  # one letter is everything
            self.assertEqual(names("  FIRE "), ["Firefox"])

    def test_lines_under_pages(self):
        d = [{"mount": "/", "free": 41e9}, {"mount": "/boot", "free": 1e9}]
        self.assertEqual(shelf.page_line("drives", drives=d), "41.0 GB free")
        self.assertEqual(shelf.page_line("drives"), "")
        day = 86400
        self.assertEqual([shelf.page_line("backups", last_backup=100 * day - n * day, at=100 * day) for n in (0, 1, 9)],
                         ["Last one today", "Last one yesterday", "Last one 9 days ago"])
        self.assertEqual(shelf.page_line("backups"), "None yet")
        self.assertEqual(shelf.page_line("pentest"), "")
        self.assertEqual(shelf.page_line("pentest", last_scan=88 * day, at=100 * day), "Last scan 12 days ago")
        self.assertEqual(shelf.page_line("health"), "")  # hasn't looked yet, so no promises
        self.assertEqual(shelf.page_line("health", found=[{"level": "info"}]), "All good")
        self.assertEqual(shelf.page_line("health", found=[{"level": "bad"}]), "1 thing to look at")

    def mounts(self, *what):
        def one(name, path, removable, dev="/dev/sdb1", shadow=False):
            drive = None if removable is None else types.SimpleNamespace(is_removable=lambda: removable)
            return types.SimpleNamespace(get_drive=lambda: drive, get_name=lambda: name, is_shadowed=lambda: shadow,
                                         get_volume=lambda: types.SimpleNamespace(get_identifier=lambda _k: dev),
                                         get_root=lambda: types.SimpleNamespace(get_path=lambda: path))
        return types.SimpleNamespace(get_mounts=lambda: [one(*w) for w in what])

    def test_only_drives_you_can_unplug(self):
        m = self.mounts(("Movies", "/media/me/Movies", True), ("Extra", "/mnt/extra", False), ("Phone", "/run/user/1/gvfs/mtp", None))
        self.assertEqual([d["name"] for d in shelf.plugged(m)], ["Movies"])


class Eject(unittest.TestCase):
    USB = {"path": "/dev/sdb", "name": "sdb", "model": "Stick", "kind": "usb", "system": False,
           "parts": [{"path": "/dev/sdb1", "mountpoints": ["/media/me/A"]}, {"path": "/dev/sdb2", "mountpoints": [None]}]}

    def go(self, disk, dev="/dev/sdb1", fails=()):
        ran = []

        def run(cmd, **_k):
            ran.append(" ".join(cmd[1:]))
            return (1, "", "target is busy") if cmd[1] in fails else (0, "", "")
        with mock.patch.object(drives, "list_disks", lambda: [disk]), mock.patch.object(su, "run", run):
            return drives.eject_part(dev), ran

    def test_unmounts_then_cuts_the_power(self):
        (ok, said), ran = self.go(self.USB)
        self.assertTrue(ok and "safe to unplug" in said)
        self.assertEqual(ran, ["unmount -b /dev/sdb1", "power-off -b /dev/sdb"])

    def test_a_busy_drive_keeps_its_power(self):
        (ok, said), ran = self.go(self.USB, fails=("unmount",))
        self.assertFalse(ok)
        self.assertIn("close any files", said)
        self.assertEqual(ran, ["unmount -b /dev/sdb1"])

    def test_never_the_drive_linux_is_on(self):
        for change in ({"system": True}, {"kind": "nvme"}, {"kind": "internal"}):
            (ok, _said), ran = self.go({**self.USB, **change})
            self.assertEqual((ok, ran), (False, []))
        self.assertEqual(self.go(self.USB, "/dev/sdz1")[0][0], False)


class Moods(unittest.TestCase):
    def setUp(self):
        self.now = {"brightness": 70, "night_light": False, "profile": "balanced"}
        self.awake = []
        presets = {"Movie": {"brightness": 80, "awake": True}, "Night": {"brightness": 35, "night_light": True}, "Mine": {"profile": "performance"}}

        def apply(name):
            self.now.update({k: v for k, v in presets[name].items() if k != "awake"})
            return f"{name}: done"

        def back(p):
            self.now.update(p)
            return "done"
        page = types.SimpleNamespace(presets=lambda: presets, apply_preset=apply, put_back=back,
                                     snapshot=lambda of: {k: self.now[k] for k in of if k in self.now})
        self.m = moods.Moods(types.SimpleNamespace(page=lambda _p: page, win=None))
        self.m._stay_awake = self.awake.append

    def test_on_and_back_again(self):
        self.assertIn("Press it again", self.m.press("Movie"))
        self.assertEqual((self.m.on, self.now["brightness"], self.awake), ("Movie", 80, [True]))
        self.m.press("Movie")
        self.assertEqual((self.m.on, self.now, self.awake[-1]), (None, {"brightness": 70, "night_light": False, "profile": "balanced"}, False))

    def test_from_one_to_the_next_still_goes_back_to_the_start(self):
        self.m.press("Movie")
        self.m.press("Night")
        self.assertEqual((self.m.on, self.now["night_light"]), ("Night", True))
        self.m.press("Night")
        self.assertEqual(self.now, {"brightness": 70, "night_light": False, "profile": "balanced"})

    def test_names(self):
        self.assertEqual(self.m.names(), (["Movie", "Night"], ["Mine"]))

    def test_says_so_when_the_display_page_is_broken(self):
        m = moods.Moods(types.SimpleNamespace(page=lambda _p: object(), win=None))
        self.assertEqual(m.names(), ([], []))
        self.assertIn("didn't load", m.press("Movie"))


if __name__ == "__main__":
    unittest.main()
