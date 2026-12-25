"""python3 -m unittest discover tests   (albums from your music folder, and drives that open at login)"""
import base64
import os
import struct
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "app"), HERE]
import albums as al  # noqa: E402
import automount as am  # noqa: E402
import sysutil as su  # noqa: E402

PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")


def safe(n):
    return bytes((n >> s) & 127 for s in (21, 14, 7, 0))


def mp3(ver, frames, flags=0):
    body = b""
    for fid, data in frames:
        size = len(data).to_bytes(3, "big") if ver == 2 else safe(len(data)) if ver == 4 else struct.pack(">I", len(data))
        body += fid + size + (b"" if ver == 2 else b"\0\0") + data
    if flags & 0x80:
        body = body.replace(b"\xff", b"\xff\x00")
    body += b"\0" * 30
    return b"ID3" + bytes((ver, 0, flags)) + safe(len(body)) + body


def flac(words, pic):
    said = b"".join(struct.pack("<I", len(w)) + w for w in (x.encode() for x in words))
    note = struct.pack("<I", 3) + b"abc" + struct.pack("<I", len(words)) + said
    art = struct.pack(">I", 3) + struct.pack(">I", 9) + b"image/png" + struct.pack(">I", 0) + b"\0" * 16 + struct.pack(">I", len(pic)) + pic
    out = b"fLaC" + b"\0" + (34).to_bytes(3, "big") + b"\0" * 34
    return out + b"\x04" + len(note).to_bytes(3, "big") + note + b"\x86" + len(art).to_bytes(3, "big") + art + b"sound"


def box(kind, body):
    return struct.pack(">I", len(body) + 8) + kind + body


class Albums(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.top = t.name

    def put(self, path, data=b""):
        path = os.path.join(self.top, path)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)
        return path

    def test_finds_albums(self):
        for f in ("A/One/1.mp3", "A/One/2.mp3", "A/One/10.mp3", "B/Two/CD1/01.flac", "B/Two/Disc 2/01.flac", "loose/x.mp3",
                  ".Trash/T/1.mp3", ".Trash/T/2.mp3", "docs/a.txt", "docs/b.txt", "A/One/._1.mp3"):
            self.put(f)
        for i in range(al.MOST + 1):
            self.put(f"heap/{i}.mp3")
        os.symlink(self.top, os.path.join(self.top, "loop"))
        self.assertEqual(al.scan(self.top), [os.path.join(self.top, p) for p in ("A/One", "B/Two")])
        self.assertEqual([os.path.basename(s) for s in al.songs(self.top + "/A/One")], ["1.mp3", "2.mp3", "10.mp3"])
        self.assertEqual([s[len(self.top):] for s in al.songs(self.top + "/B/Two")], ["/B/Two/CD1/01.flac", "/B/Two/Disc 2/01.flac"])

    def test_reads_names_and_covers(self):
        art = b"\0image/png\0\x03\0" + PNG
        wide = b"\x01" + "Ünder".encode("utf-16")
        for i, data in enumerate((mp3(3, [(b"TALB", wide), (b"TPE1", b"\0Guest"), (b"TPE2", b"\0Band"), (b"APIC", art)]),
                                  mp3(3, [(b"TALB", wide), (b"TPE2", b"\0Band"), (b"APIC", art)], 0x80),
                                  mp3(4, [(b"TALB", "\x03Ünder".encode()), (b"TPE2", b"\x03Band"), (b"APIC", b"\x01image/png\0\x03\xff\xfea\0\0\0" + PNG)]),
                                  mp3(2, [(b"TAL", wide), (b"TP1", b"\0Band"), (b"PIC", b"\0PNG\x03\0" + PNG)]))):
            names, pic = al.tags(self.put(f"{i}.mp3", data))
            self.assertEqual((names["album"], names.get("by") or names["artist"], pic), ("Ünder", "Band", PNG), i)
        names, pic = al.tags(self.put("a.flac", flac(["ALBUM=Ünder", "ALBUMARTIST=Band", "artist=Guest", "junk"], PNG)))
        self.assertEqual((names, pic), ({"album": "Ünder", "by": "Band", "artist": "Guest"}, PNG))

        def said(kind, data):
            return box(kind, box(b"data", b"\0" * 8 + data))
        ilst = box(b"ilst", said(b"\xa9alb", "Ünder".encode()) + said(b"aART", b"Band") + said(b"covr", PNG))
        m4a = box(b"ftyp", b"M4A ") + box(b"moov", box(b"mvhd", b"\0" * 20) + box(b"udta", box(b"meta", b"\0" * 4 + ilst))) + box(b"mdat", b"x")
        self.assertEqual(al.tags(self.put("a.m4a", m4a)), ({"album": "Ünder", "by": "Band"}, PNG))

    def test_broken_songs_dont_matter(self):
        whole = [("x.mp3", mp3(3, [(b"TALB", b"\0Name"), (b"APIC", b"\0image/png\0\x03\0" + PNG)])), ("x.flac", flac(["ALBUM=Name"], PNG)),
                 ("x.m4a", box(b"moov", box(b"udta", box(b"meta", b"\0" * 4 + box(b"ilst", box(b"\xa9alb", box(b"data", b"\0" * 8 + b"N")))))))]
        for name, data in whole:
            for cut in range(len(data)):
                self.assertEqual(len(al.tags(self.put(name, data[:cut]))), 2)
                self.assertEqual(len(al.tags(self.put(name, data[:cut] + b"\xff\xff\xff\xff" + data[cut + 4:]))), 2)
        os.mkfifo(os.path.join(self.top, "pipe.mp3"))
        self.assertEqual(al.tags(os.path.join(self.top, "pipe.mp3")), ({}, None))  # and it doesn't wait forever

    def test_about(self):
        self.put("Band/Record/1.ogg")
        self.put("Band/Record/2.ogg")
        self.put("Band/Record/back.png", b"no")
        self.put("Band/Record/Folder.PNG", PNG)
        self.assertEqual(al.about(self.top + "/Band/Record"), {"path": self.top + "/Band/Record", "name": "Record", "by": "Band", "cover": PNG})
        self.assertIsNone(al.about(self.top + "/gone"))

    def test_the_cover_of_one_song(self):
        other = PNG + b"other"
        self.put("Mix/Folder.png", PNG)
        self.assertEqual(al.cover_of(self.put("Mix/1.flac", flac(["ALBUM=X"], other))), other)  # its own first
        self.assertEqual(al.cover_of(self.put("Mix/2.ogg")), PNG)
        self.assertIsNone(al.cover_of(self.put("Bare/1.ogg")))
        self.assertIsNone(al.cover_of(self.top + "/gone/1.flac"))

    def test_deals_others(self):
        for i in range(8):
            for t in "12":
                self.put(f"B/{i}/{t}.mp3", mp3(3, [(b"TALB", b"\0" + str(i).encode())]))
        all_ = al.scan(self.top)
        first = [a["path"] for a in al.some(all_, 5)]
        self.assertEqual(len(set(first)), 5)
        next_ = [a["path"] for a in al.some(all_, 5, first)]
        self.assertEqual((len(set(next_)), next_[:3]), (5, [p for p in next_ if p not in first]))  # new ones first, then it starts over
        self.assertEqual(al.some([], 5), [])

    def test_which_player(self):
        class App:
            def __init__(self, i):
                self.i = i

            def get_id(self):
                return self.i
        a, b = App("fooyin.desktop"), App("vlc.desktop")
        with mock.patch.object(su, "conf_get", lambda k, d=None: None):
            self.assertIsNone(al.chosen([a, b]))
            self.assertIs(al.chosen([b]), b)
        with mock.patch.object(su, "conf_get", lambda k, d=None: "vlc.desktop"):
            self.assertIs(al.chosen([a, b]), b)
            self.assertIs(al.chosen([a]), a)
        self.assertTrue(al.is_fooyin(App("org.fooyin.fooyin.desktop")))


PART = {"name": "sda3", "path": "/dev/sda3", "fstype": "ntfs", "size": 600 * 10**9, "uuid": "01DA2B3C4D5E6F70", "label": "Media/Games", "mountpoints": [None]}


class AtLogin(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.ran, self.answer = [], (0, "Mounted", "")
        for what in (mock.patch.object(am, "AUTO", t.name + "/autostart"), mock.patch.object(su, "run", self.run_)):
            what.start()
            self.addCleanup(what.stop)

    def run_(self, cmd, timeout=10, **_k):
        self.ran.append(cmd)
        return self.answer

    def test_only_drives_that_make_sense(self):
        inside, usb = {"kind": "internal"}, {"kind": "usb"}
        self.assertTrue(am.fits(inside, PART))
        self.assertTrue(am.fits(inside, {**PART, "mountpoints": ["/media/me/Media_Games"]}))
        self.assertFalse(am.fits(usb, PART))
        for change in ({"fstype": "swap"}, {"fstype": "crypto_LUKS"}, {"fstype": None}, {"size": 100 * 2**20}, {"uuid": None}, {"uuid": "a b;rm"},
                       {"mountpoints": ["/"]}, {"mountpoints": ["/mnt/extra"]}):
            self.assertFalse(am.fits(inside, {**PART, **change}), change)

    def test_on_and_off(self):
        self.assertEqual(am.set_on(PART, True), "")
        self.assertEqual(self.ran, [["udisksctl", "mount", "--no-user-interaction", "-b", "/dev/sda3"]])  # tried right away
        self.assertTrue(am.is_on(PART["uuid"]))
        with open(am._file(PART["uuid"])) as f:
            text = f.read()
        self.assertIn("Exec=udisksctl mount --no-user-interaction -b /dev/disk/by-uuid/01DA2B3C4D5E6F70\n", text)
        with open(am._file(PART["uuid"]), "w") as f:
            f.write(text.replace("enabled=true", "enabled=false"))
        self.assertFalse(am.is_on(PART["uuid"]))  # switched off in Startup Applications
        self.assertEqual(am.set_on(PART, False), "")
        self.assertEqual((os.listdir(am.AUTO), am.set_on(PART, False)), ([], ""))

    def test_a_strange_name_stays_one_line(self):
        am.set_on({**PART, "label": "x\nExec=evil"}, True)
        with open(am._file(PART["uuid"])) as f:
            self.assertEqual([ln[:9] for ln in f if ln.startswith("Exec")], ["Exec=udis"])

    def test_not_saved_if_it_doesnt_open(self):
        for err, say in (("NotAuthorizedCanObtain", "administrator"), ("wrong fs type, bad option, bad superblock", "Windows"), ("boom", "boom")):
            self.answer = (1, "", err)
            self.assertIn(say, am.set_on(PART, True))
            self.assertFalse(am.is_on(PART["uuid"]))
        self.answer = (1, "", "GDBus.Error:org.freedesktop.UDisks2.Error.AlreadyMounted: x")
        self.assertEqual(am.set_on(PART, True), "")


if __name__ == "__main__":
    unittest.main()
