"""python3 -m unittest discover tests   (the Media and Lab tabs, and what the Lab knows about what you plug in)"""
import os
import sqlite3
import sys
import tempfile
import threading
import time
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "app"), HERE]
import gi  # noqa: E402

try:
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk, Gtk
    SCREEN = Gtk.init_check(None)[0] and Gdk.Screen.get_default() is not None
except (ValueError, ImportError):
    SCREEN = False
import bench  # noqa: E402
import flipper as fz  # noqa: E402
import gear as gr  # noqa: E402
import gamepad as gp  # noqa: E402
import hwinfo  # noqa: E402
import players  # noqa: E402
import sysutil as su  # noqa: E402
import wardrive  # noqa: E402
from test_home_window import until  # noqa: E402


class Pretend(unittest.TestCase):
    """A pretend PC in a folder."""

    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.top, self.store = t.name, {}
        for obj, name, new in ((su, "FAKE", t.name), (su, "_fake_cmds", {}), (su, "conf_get", lambda k, d=None: self.store.get(k, d)),
                               (su, "conf_set", self.store.__setitem__)):
            p = mock.patch.object(obj, name, new)
            p.start()
            self.addCleanup(p.stop)

    def put(self, path, text=""):
        path = os.path.join(self.top, "fs", path.lstrip("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(text)

    def usb(self, at, vid, pid, maker="", name="", tty="", kinds=()):
        d = f"{bench.USB}/{at}"
        for k, v in (("idVendor", vid), ("idProduct", pid), ("manufacturer", maker), ("product", name)):
            self.put(f"{d}/{k}", v + "\n")
        if tty:
            self.put(f"{d}/{at}:1.0/" + (f"{tty}/x" if tty.startswith("ttyUSB") else f"tty/{tty}/x"))
        for i, (a, b) in enumerate(kinds):
            self.put(f"{bench.USB}/{at}/{at}:1.{i}/bInterfaceClass", a)
            self.put(f"{bench.USB}/{at}/{at}:1.{i}/bInterfaceSubClass", b)


class Bench(Pretend):
    def names(self):
        return {c["name"]: (c["line"], c["say"], c["do"]) for c in bench.gear()}

    def test_what_you_plug_in(self):
        self.put(f"{bench.USB}/usb1/idVendor", "1d6b")
        self.usb("1-1", "0483", "5740", "Flipper Devices Inc.", "Flipper Bob", tty="ttyACM0")
        self.usb("1-2", "303a", "1001", "Espressif", tty="ttyACM1")
        self.usb("1-3", "1a86", "7523", tty="ttyUSB0")
        self.usb("1-4", "2833", "0186", "Oculus", "Quest 3S", kinds=[("ff", "42")])
        self.usb("1-5", "04e8", "6860", "SAMSUNG", "Phone", kinds=[("06", "01"), ("ff", "42")])
        self.usb("1-6", "054c", "09cc")
        self.put("/sys/class/net/wlx1/wireless/x")
        self.put("/sys/class/net/wlx1/type", "803")
        self.assertEqual(self.names(), {
            "Flipper Zero": ("Plugged in · /dev/ttyACM0", "Open", "page:flipper"),
            "ESP32 board": ("/dev/ttyACM1", "Copy port", "copy:/dev/ttyACM1"),
            "Serial board (CH340)": ("/dev/ttyUSB0", "Copy port", "copy:/dev/ttyUSB0"),
            "Quest 3S": ("Ready for apps", "Open", "page:quest"),
            "Samsung phone": ("Ready to debug", "Open", "page:phone"),
            "DualShock 4": ("On a cable", "Open", "page:controller"),
            "USB Wi-Fi adapter": ("Listening to everything (monitor mode) · wlx1", "Start a drive", "page:wardrive")})

    def test_what_isnt_for_the_lab(self):
        self.usb("1-1", "0483", "5740", "STMicroelectronics", "A printer", tty="ttyACM0")  # the same number as a Flipper
        self.usb("1-2", "046d", "c52b", "Logitech", "Receiver")
        self.usb("1-3", "04e8", "61f5", "Samsung", "Portable SSD", kinds=[("08", "06")])
        self.usb("1-4", "0403", "6001", "Someone", "Not a serial port")
        self.put("/sys/class/net/wlp2/wireless/x")
        self.assertEqual(self.names(), {})

    def test_specs_dont_say_who_you_are(self):
        for f in (hwinfo.cpu_name, hwinfo.nvidia_name, hwinfo.gpus, hwinfo.system_drive):
            f.cache_clear()
            self.addCleanup(f.cache_clear)
        self.put("/etc/os-release", 'NAME="x"\nPRETTY_NAME="Linux Mint 22"\n')
        self.put("/proc/meminfo", "MemTotal:       16227304 kB\n")
        self.put("/proc/uptime", "93900.1 5\n")
        with mock.patch.object(bench.platform, "node", lambda: "secret-host"):
            rows = dict(bench.specs())
            self.assertEqual((rows["System"], rows["Memory"], rows["Awake for"]), ("Linux Mint 22", "15 GB", "1 day 2 h"))
            text = bench.as_text(bench.specs())
        self.assertNotIn("secret-host", text)
        self.assertNotIn(os.path.basename(os.path.expanduser("~")) + "@", text)

    def test_the_log(self):
        self.assertEqual(bench.drives_log(), [])
        self.assertFalse(os.path.exists(self.top + "/wardrive.db"))  # looking doesn't make one
        now = time.mktime((2026, 12, 24, 21, 0, 0, 0, 0, -1))
        with mock.patch.object(wardrive, "own_devices", dict, create=True):
            db = wardrive.connect(self.top + "/wardrive.db")
        db.execute("INSERT INTO sessions(kind,name,started,ended,distance,new_wifi,new_bt) VALUES('live','',?,?,3218.7,1214,6)", (now - 86400, now))
        db.execute("INSERT INTO sessions(kind,name,started,distance) VALUES('live','',?,0)", (now,))  # still driving
        db.executemany("INSERT INTO networks(mac,type) VALUES(?,?)", [("a", "WIFI"), ("b", "WIFI"), ("c", "BLE")])
        db.commit()
        db.close()
        a, b = bench.drives_log(now=now)
        self.assertEqual(a[1:3], ("1,214 new networks", "Your last drive, yesterday · 2.0 mi · 6 new Bluetooth"))
        self.assertEqual(b[1:3], ("2 networks on your map", "And 1 Bluetooth devices"))
        with open(self.top + "/wardrive.db", "w") as f:
            f.write("broken")
        self.assertEqual(bench.drives_log(), [])
        self.assertTrue(issubclass(sqlite3.DatabaseError, sqlite3.Error))


class Gear(Pretend):
    def names(self, cards=(), paired=()):
        return [(g["name"], g["line"], g["here"]) for g in gr.shelf(list(cards), list(paired), lambda _p: True)]

    def test_stays_until_you_take_it_off(self):
        esp = {"id": "1-1", "kind": "board", "icon": "code", "name": "ESP32 board", "line": "/dev/ttyACM0", "say": "Copy port", "do": "copy:/dev/ttyACM0"}
        self.assertEqual(self.names([esp]), [("ESP32 board", "/dev/ttyACM0", True)])
        self.assertEqual(self.names(), [("ESP32 or Arduino", "Not connected", False)])
        gr.remove("board")
        self.assertEqual(self.names(), [])
        self.assertEqual(self.names([esp]), [("ESP32 board", "/dev/ttyACM0", True)])  # you still see it while it's in
        self.assertEqual(self.names(), [])                                             # but it doesn't put itself back
        gr.add("board")
        self.assertEqual(len(self.names()), 1)

    def test_bluetooth(self):
        self.assertEqual(self.names(paired=[("controller", "DualShock 4", True, "65%"), ("watch", "Watch8", False, "")]),
                         [("DualShock 4", "Connected over Bluetooth · 65%", True), ("Watch8", "Not connected", False)])

    def test_a_mouse_never_says_its_gone(self):
        gr.add("mouse")
        self.assertEqual(self.names(), [("Gaming mouse", "Speed, buttons and lights", True)])

    def test_your_own_things(self):
        self.assertEqual(gr.add_own("  Old   scanner "), "Old scanner")
        self.assertEqual(gr.add_own("   "), "")
        gr.set_note("own:Old scanner", "127.6 planes\n162.4 weather\n")
        self.assertEqual(self.names(), [("Old scanner", "127.6 planes", True)])
        gr.remove("own:Old scanner")
        self.assertEqual((self.names(), self.store["lab_gear_notes"], self.store.get("lab_gear_off")), ([], {}, []))

    def test_every_kind_has_a_page_and_a_drawing(self):
        import layout
        pages = {p for g in layout.DEFAULT for p in g["pages"]} | set(layout.INSIDE)
        for kind, (_n, icon, page, _a) in gr.KINDS.items():
            self.assertTrue(not page or page in pages, kind)
            self.assertTrue(os.path.exists(os.path.join(HERE, "..", "app", "icons", icon + ".svg")), kind)


class PretendFlipper(threading.Thread):
    """The other end of the cable, answering the way its firmware does (cli_shell.c, cli_main_commands.c and storage_cli.c)."""
    INFO = {"hardware.model": "Flipper Zero", "hardware.name": "Rufu", "firmware.branch.name": "1.4.3", "firmware.version": "1.4.3"}
    POWER = {"charge.level": "87", "charge.state": "charging", "battery.voltage": "4105"}

    def __init__(self, card=True, hello=True, mute=False):
        super().__init__(daemon=True)
        self.fd, self.end = os.openpty()
        self.port, self.card, self.hello, self.mute, self.heard = os.ttyname(self.end), card, hello, mute, []

    def say(self, text):
        os.write(self.fd, text.encode())

    def run(self):
        if self.hello and not self.mute:
            self.say("\x1b[38;5;208m\r\n  _.-------.._ \r\nWelcome to Flipper Zero Command Line Interface!\r\n\x1b[0m\r\n>: ")
        line = ""
        try:
            while True:
                for c in os.read(self.fd, 100).decode():
                    if self.mute:
                        continue
                    if c != "\r":
                        line += c
                        self.say(c)
                        continue
                    if line:
                        self.heard.append(line)
                    self.say("\r\n" + self.answer(line) + "\r\n>: ")
                    line = ""
        except OSError:
            pass

    def answer(self, line):
        both = {"info device": self.INFO, "info power": self.POWER}
        if line in both:
            return "".join(f"{k:<30}: {v}\r\n" for k, v in both[line].items())
        if line == "storage info /ext":
            return ("Label: FLIPPER SD\r\nType: FAT32\r\n31166976KiB total\r\n29360128KiB free\r\n27SM SD32G v8.0\r\n" if self.card else
                    "Storage error: SD card not present\r\n")
        return ""


class Flipper(unittest.TestCase):
    def meet(self, **kw):
        f = PretendFlipper(**kw)
        import tty
        tty.setraw(f.end)
        f.start()
        self.addCleanup(os.close, f.end)
        return f

    def test_how_its_doing(self):
        f = self.meet()
        self.assertEqual(fz.read(fz.ask(f.port)), {"name": "Rufu", "battery": 87, "charging": True, "firmware": "1.4.3",
                                                   "sd": (31166976 * 1024, 29360128 * 1024)})
        self.assertEqual(f.heard, list(fz.ASK))  # three questions, and nothing else

    def test_no_card_and_no_hello(self):
        self.assertIsNone(fz.read(fz.ask(self.meet(card=False, hello=False).port))["sd"])

    def test_what_goes_wrong(self):
        with mock.patch.object(fz, "WAIT", 0.3), self.assertRaises(fz.Trouble) as e:
            fz.ask(self.meet(mute=True).port)
        self.assertEqual(e.exception.why, "quiet")
        for err, why in ((13, "access"), (16, "busy"), (2, "quiet")):
            with mock.patch.object(fz.os, "open", side_effect=OSError(err, "x")), self.assertRaises(fz.Trouble) as e:
                fz.ask("/dev/ttyACM9")
            self.assertEqual(e.exception.why, why)
        with self.assertRaises(fz.Trouble):
            fz.read({q: "some other gadget" for q in fz.ASK})


class Levers(unittest.TestCase):
    def test_l2_and_r2(self):
        pad = gp.Pad([0, 1, 2, 3, 4, 5, 0x10, 0x11], [0x130, 0x138], "playstation")
        send = lambda n, v, kind=2: pad.feed(gp.EVENT.pack(0, v, kind, n))  # noqa: E731
        self.assertEqual(send(2, -32767, 2 | gp.FIRST), [])
        self.assertEqual([send(5, v) for v in (-20000, 5000, 20000, -5000, -32767)], [[], [("r2", True)], [], [], [("r2", False)]])
        self.assertEqual(send(2, 32767), [("l2", True)])
        self.assertEqual(send(1, 1, 1), [])  # the same lever as a button. Once is enough
        old = gp.Pad([0, 1, 2, 5, 0x10, 0x11], [0x130, 0x138], "xbox")  # there, 5 is the right stick
        self.assertEqual(old.feed(gp.EVENT.pack(0, 1, 1, 1)), [("l2", True)])
        old.feed(gp.EVENT.pack(0, 32767, 2, 3))
        self.assertEqual(old.scroll, 1)

    def test_they_change_rooms(self):
        import padnav
        nav = padnav.Nav(None)
        at, went = ["home"], []
        tab = lambda on=True: types.SimpleNamespace(get_visible=lambda: on)  # noqa: E731
        nav.win = types.SimpleNamespace(rooms={"home": tab(), "media": tab(), "lab": tab()}, go=lambda p: (went.append(p), at.__setitem__(0, p)))
        nav._page = lambda: at[0]
        for by in (1, 1, 1, -1):
            nav._room(by)
        at[0] = "drives"
        nav._room(1)
        self.assertEqual(went, ["media", "lab", "home", "lab", "home"])
        nav.win.rooms["media"] = tab(False)  # switched off in Settings
        nav._room(1)
        self.assertEqual(went[-1], "lab")


@unittest.skipUnless(SCREEN, "needs a screen")
class Pages(Pretend):
    def setUp(self):
        super().setUp()
        import ui
        ui.install_css()
        self.went, self.said, self.awake = [], [], []
        win = self.win = Gtk.Window(default_width=1200, default_height=800)
        win.pages, win.hidden_pages, win.view, win.bottom = {}, {"pentest"}, Gtk.Stack(), Gtk.Box()
        win.fullscreen = lambda: self.went.append("full")
        win.unfullscreen = lambda: self.went.append("back")
        self.app = types.SimpleNamespace(
            win=win, say=self.said.append, open_page=self.went.append, page=lambda p: types.SimpleNamespace(title=p.title()) if p != "scanlab" else None,
            vitals=types.SimpleNamespace(peak=lambda _k: None), inhibit=lambda *_a: self.awake.append(1) or 7, uninhibit=self.awake.append)
        self.addCleanup(win.destroy)

    def show(self, page):
        self.win.view.add_named(page.widget, "pages")
        self.win.add(self.win.view)
        self.win.show_all()
        page.shown()
        self.addCleanup(page.hidden)
        return page

    def test_lab(self):
        from pages.lab import LabPage
        lab = self.show(LabPage(self.app))
        self.assertTrue(until(lambda: lab.empty.get_visible()))
        texts = []

        def read(w):
            if isinstance(w, Gtk.Label):
                texts.append(w.get_text())
            if isinstance(w, Gtk.Container):
                w.foreach(read)
        read(lab.tools)
        self.assertIn("Wardrive", texts)
        self.assertFalse({"Pentest", "Scanlab"} & set(texts))  # one you hid, and one you don't have
        self.usb("1-1", "303a", "1001", tty="ttyACM0")
        lab.refresh()
        self.assertTrue(until(lambda: lab.cards.get_visible() and len(lab.cards.tiles) == 1))
        self.assertFalse(lab.empty.get_visible())
        self.assertEqual(self.said[-1], "ESP32 board is here.")
        self.assertEqual(self.store["lab_gear"], ["board"])  # and it stays when you unplug it
        card = lab.cards.tiles[0]
        lab.refresh()
        until(lambda: not lab._busy)
        self.assertIs(lab.cards.tiles[0], card)  # nothing changed, so nothing is drawn again
        chip = {c.get_child().get_accessible().get_name(): c.get_child() for c in lab.chips.get_children()}
        self.assertNotIn("I have: ESP32 or Arduino", chip)
        chip["I have: Flipper Zero"].clicked()
        self.assertEqual([(g["kind"], g["here"]) for g in lab.gear], [("board", True), ("flipper", False)])
        self.assertTrue(lab.ask.get_visible())
        lab._done()
        self.assertFalse(lab.ask.get_visible())
        lab._do("page", "quest")
        self.assertEqual(self.went, ["quest"])

    def test_the_flipper_page(self):
        from pages.flipper import FlipperPage
        for name, new in (("find", lambda: self.port), ("app", lambda: None), ("app_open", lambda: False), ("look", lambda _p: self.look())):
            p = mock.patch.object(fz, name, new)
            p.start()
            self.addCleanup(p.stop)
        self.port, self.look = None, None
        page = self.show(FlipperPage(self.app))
        self.assertTrue(until(lambda: page._at))
        self.assertIn("Not plugged in", page.line.get_text())
        self.assertFalse(page.facts.get_visible() or page.allow.get_visible() or page.again.get_visible())

        def no():
            raise fz.Trouble("access")
        self.port, self.look = "/dev/ttyACM0", no
        page.refresh()
        self.assertTrue(until(page.allow.get_visible))
        self.look = lambda: {"name": "Rufu", "battery": 87, "charging": True, "firmware": "1.4.3", "sd": None}
        page._look(True)
        self.assertTrue(until(page.facts.get_visible))
        self.assertTrue(page.battery.get_mapped())
        self.assertEqual((page.name.get_text(), page.battery.get_text(), page.card.get_text()), ("Rufu the Flipper", "87% ⚡", "None in it"))
        self.assertFalse(page.allow.get_visible())

    def test_media_and_the_lights(self):
        from pages.media import MediaPage
        media = MediaPage(self.app)
        media.dim.attach(self.win)
        self.show(media)
        self.assertTrue(until(lambda: media.quiet.get_visible()))
        media.music.refresh = lambda: None
        song = players.player("x", {"PlaybackStatus": "Playing", "CanPause": True, "Metadata": {"xesam:title": "One", "xesam:artist": ["Two"]}}, {})
        media.music._show(song)
        self.assertTrue(media.music.widget.get_visible())
        self.assertFalse(media.quiet.get_visible())
        self.assertFalse(media.music.flip.get_visible())
        media.dim_btn.clicked()
        dim = media.dim
        self.assertEqual((dim.on, self.win.view.get_visible_child_name(), dim.title.get_text(), dim.by.get_text()), (True, "dimmed", "One", "Two"))
        self.assertFalse(self.win.bottom.get_visible())
        self.assertEqual(self.awake, [1])  # the screen stays on while it plays
        pressed = []
        media.music._ask = pressed.append
        key = lambda v: dim.key(types.SimpleNamespace(keyval=v, is_modifier=False))  # noqa: E731
        key(Gdk.KEY_space)
        self.assertTrue(dim.on and pressed)
        media.music._show(None)
        dim._show()
        self.assertEqual(self.awake, [1, 7])  # nothing plays: it may go to sleep
        self.assertFalse(dim.song.get_visible())
        key(Gdk.KEY_a)
        self.assertEqual((dim.on, self.win.view.get_visible_child_name(), self.went), (False, "pages", ["full", "back"]))
        media.dim.open()
        media.hidden()  # you closed the window
        self.assertFalse(dim.on)


if __name__ == "__main__":
    unittest.main()
