"""python3 -m unittest discover tests   (subtitles from the internet, and inside a video. Nothing here goes online: the site is a pretend one)"""
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
import mpvlib  # noqa: E402
import privacy  # noqa: E402
import subhunt as sh  # noqa: E402
import sysutil as su  # noqa: E402


def srt(last=1290, word="hi"):
    return "\r\n".join(f"{i + 1}\r\n00:{t // 60:02}:{t % 60:02},000 --> 00:{t // 60:02}:{t % 60 + 1:02},500\r\n{word} {i}\r\n" for i, t in enumerate(range(10, last, 40)))


def sub(i, version="", **more):
    return {"subtitleId": i, "version": version, "release": "", "completed": True, "hearingImpaired": False, "downloadCount": 1, "downloadUri": f"/subtitles/download/{i}", **more}


class Base(unittest.TestCase):
    def setUp(self):
        self.top = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.top)
        self.asked, self.site, self.files, self.title, self.broken = [], [sub("a")], {"a": srt()}, "Part One", None
        for obj, name, new in ((su, "HOME", self.top), (privacy, "urlopen", self.open)):
            p = mock.patch.object(obj, name, new)
            p.start()
            self.addCleanup(p.stop)
        self.x = {"id": 1, "season": 4, "episode": 3, "title": "Part One", "file": os.path.join(self.top, "Hill - S04E03 - WEBDL-1080p-NTb.mkv")}
        self.show = {"title": "Hill"}

    def open(self, req, service, timeout=0):
        self.assertEqual(service, "subs")
        path = req.full_url.removeprefix(sh.SITE)
        self.asked.append(path)
        if self.broken:
            raise self.broken
        if path.startswith("/shows/search/"):
            r = json.dumps({"shows": [{"id": "h", "name": "Hill"}, {"id": "x", "name": "Hill Street"}]})
        elif path.startswith("/subtitles/get/"):
            r = json.dumps({"matchingSubtitles": self.site, "episode": {"title": self.title}})
        else:
            r = self.files[path.rsplit("/", 1)[1]]
        return io.BytesIO(r if isinstance(r, bytes) else r.encode())

    def find(self, **more):
        return sh.find(self.x, self.show, more.pop("long", 1300), **more)


class Finding(Base):
    def test_found(self):
        f = self.find()
        self.assertEqual(self.asked, ["/shows/search/Hill", "/subtitles/get/h/4/3/en", "/subtitles/download/a"])
        self.assertEqual(f, self.x["file"][:-4] + ".en.srt")
        with open(f) as o:
            self.assertTrue(o.read().startswith("1\n00:00:10,000"))
        self.assertIsNone(sh.find(self.x, None))          # a movie: not on there

    def test_never_over_yours(self):
        mine = self.x["file"][:-4] + ".en.srt"
        with open(mine, "w") as f:
            f.write("mine")
        got = self.find()
        self.assertEqual(got, self.x["file"][:-4] + ".2.en.srt")
        with open(mine) as f:
            self.assertEqual(f.read(), "mine")
        self.assertIn(got, mpvlib.nearby(self.x["file"]))

    def test_only_if_it_fits(self):
        self.site = [sub("long", downloadCount=9), sub("short", downloadCount=8), sub("junk", downloadCount=7), sub("a")]
        self.files.update(long=srt(2600), short=srt(300), junk="<html>Sorry</html>")
        with open(self.find()) as f:
            self.assertEqual(f.read(), srt().replace("\r\n", "\n"))
        self.assertEqual(len(self.asked), 6)

    def test_another_episode(self):
        self.title = "Something Else Entirely"
        self.assertIsNone(self.find())
        for a, b, same in (("Bills Are Made to Be Broken", "bills are made to be broken!", True), ("Episode 3", "Whatever", True), ("", "Whatever", True), ("Pilot", "The Return", False),
                           ("The Algae's Always Greener / SpongeGuard on Duty", "The Algae's Always Greener", True), ("Rugrats & Co", "Rugrats and Co", True)):
            self.assertEqual(sh.same_episode(a, b), same, (a, b))

    def test_nobody_has_it(self):
        self.site = []
        self.assertIsNone(self.find())
        self.assertIsNone(self.find())
        self.assertEqual(len(self.asked), 2)               # we don't keep asking
        with mock.patch.object(time, "time", lambda t=time.time(): t + sh.AGAIN + 1):
            self.find()
        self.find(lang="fr")                              # another language is another question
        self.assertEqual(len(self.asked), 6)

    def test_trouble(self):
        for e, said in ((privacy.Blocked("Waiting for your VPN"), "Waiting"), (urllib.error.URLError("x"), "reached"), (urllib.error.HTTPError("u", 429, "", {}, None), "busy"),
                        (TimeoutError(), "reached")):
            self.broken = e
            with self.assertRaisesRegex(sh.Trouble, said):
                self.find()
        self.assertEqual(sh.known(), {})                  # so it tries again next time
        self.broken = urllib.error.HTTPError("u", 404, "", {}, None)
        self.assertIsNone(self.find())

    def test_try_another(self):
        self.site = [sub("a", downloadCount=5), sub("b")]
        self.files["b"] = srt(word="better")
        f = self.find()
        self.assertEqual(self.find(another=True), f)      # in the place of the ones that weren't right
        with open(f) as o:
            self.assertIn("better", o.read())
        with self.assertRaisesRegex(sh.Trouble, "all of them"):
            self.find(another=True)
        with open(f, "a") as o:
            o.write("\n99\n00:20:00,000 --> 00:20:01,000\nyour own line\n")
        self.site.append(sub("c"))
        self.files["c"] = srt(word="third")
        self.assertNotEqual(self.find(another=True), f)   # you worked on that one

    def test_the_best_first(self):
        some = [sub("tv", "HDTV", downloadCount=999), sub("web", "DSNP, WEB-DL", downloadCount=3), sub("ntb", "DSNP", release="DSNP.WEB-DL.1080p-NTb"), sub("half", completed=False),
                sub("deaf", "WEB-DL", downloadCount=5, hearingImpaired=True), sub("what", downloadCount=50)]
        self.assertEqual([c["subtitleId"] for c in sh.order(some, self.x["file"])], ["ntb", "web", "deaf", "what", "tv"])
        self.assertEqual([c["subtitleId"] for c in sh.order(some, "/m/Hill 4x03.avi", sounds=True)][0], "deaf")

    def test_letters(self):
        for data in ("é", "\ufeffé", ):
            self.assertEqual(sh.text_of(data.encode()), "é")
        self.assertEqual(sh.text_of("é\r\n".encode("utf-16")), "é\n")
        self.assertEqual(sh.text_of(b"\xe9"), "é")

    def test_timing(self):
        text = "1\n00:00:01,000 --> 00:00:02,000\ngone\n\n2\n00:00:09,500 --> 00:00:11,000 X1:2\ntwo\nlines\n"
        self.assertEqual(sh.later(text, -5), "1\n00:00:04,500 --> 00:00:06,000 X1:2\ntwo\nlines\n")
        ass = "[Script Info]\n[Events]\nDialogue: 0,0:00:01.00,0:00:02.00,D,,0,0,0,,gone\nDialogue: 0,0:59:59.50,1:00:01.00,D,,0,0,0,,a, b"
        self.assertEqual(sh.later(ass, 1).split("\n")[-1], "Dialogue: 0,1:00:00.50,1:00:02.00,D,,0,0,0,,a, b")
        self.assertNotIn("gone", sh.later(ass, -5))


@unittest.skipUnless(shutil.which("ffmpeg"), "needs ffmpeg")
class Inside(unittest.TestCase):
    def setUp(self):
        self.top = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.top)
        at = lambda n: os.path.join(self.top, n)  # noqa: E731
        with open(at("es.srt"), "w") as f:
            f.write("1\n00:00:01,000 --> 00:00:03,000\nhola\n")
        with open(at("m.txt"), "w") as f:
            f.write(";FFMETADATA1\ntitle=T\n[CHAPTER]\nTIMEBASE=1/1000\nSTART=0\nEND=9000\ntitle=One\n")
        self.film, self.subs = at("A Film.mkv"), at("A Film.en.srt")
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=64x48:duration=9", "-f", "lavfi", "-i", "sine=duration=9", "-i", at("es.srt"), "-i", at("m.txt"), "-map", "0",
                        "-map", "1", "-map", "2", "-map_metadata", "3", "-map_chapters", "3", "-metadata:s:s:0", "language=spa", "-attach", at("m.txt"), "-metadata:s:t",
                        "mimetype=text/plain", self.film], check=True)
        with open(self.subs, "w") as f:
            f.write("1\n00:00:01,000 --> 00:00:02,000\none é\n\n2\n00:00:04,000 --> 00:00:05,000\ntwo\n")
        os.utime(self.film, (1e9, 1e9))
        self.was = self.bytes()

    def bytes(self):
        with open(self.film, "rb") as f:
            return f.read()

    def clean(self):
        self.assertEqual([f for f in os.listdir(self.top) if "tech-station" in f], [])

    def test_everything_stays(self):
        job = sh.PutInside(self.film, self.subs, "en", 1.5)
        before = job._look(self.film)
        job.run()
        after, chapters = job._look(self.film)
        self.assertEqual([(s[0], s[3], s[4]) for s in after if s not in before[0]], [("subtitle", "eng", "English")])
        self.assertEqual((len(after), chapters, os.stat(self.film).st_mtime, job.far), (len(before[0]) + 1, before[1], 1e9, 1.0))
        r = subprocess.run(["ffmpeg", "-v", "error", "-i", self.film, "-map", "0:s:1", "-f", "srt", "-"], capture_output=True, text=True).stdout
        self.assertIn("00:00:02,500 --> 00:00:03,500\none é", r)
        self.clean()

    def test_it_stays_as_it_was(self):
        def different(job, *_a, real=sh.PutInside._run):
            r = real(job, *_a)
            return {**r, 0: "other"} if "pipe:1" in _a[0] and "matroska" not in _a[0] else r
        for patch, said in ((mock.patch.object(sh.PutInside, "_run", different), "exactly like"), (mock.patch.object(shutil, "disk_usage", lambda _p: mock.Mock(free=5)), "free for a moment")):
            with patch, self.assertRaisesRegex(sh.Trouble, said):
                sh.PutInside(self.film, self.subs).run()
            self.assertEqual(self.bytes(), self.was)
            self.clean()
        job = sh.PutInside(self.film, self.subs)
        job.stop()
        with self.assertRaisesRegex(sh.Trouble, "Stopped"):
            job.run()
        with open(self.subs, "w") as f:
            f.write("not subtitles")
        with self.assertRaisesRegex(sh.Trouble, "aren't subtitles"):
            sh.PutInside(self.film, self.subs).run()
        self.assertEqual(self.bytes(), self.was)
        self.clean()

    def test_a_broken_video(self):
        with open(self.film, "r+b") as f:
            f.write(b"\0" * 4000)
        self.was = self.bytes()
        with self.assertRaises(sh.Trouble):
            sh.PutInside(self.film, self.subs).run()
        self.assertEqual(self.bytes(), self.was)
        self.clean()

    def test_which_ones(self):
        for v, s, ok in (("/a.mkv", "/a.srt", True), ("/a.mp4", "/a.srt", False), ("/a.mkv", 2, False), ("/a.mkv", None, False), ("/a.mkv", "/a.sub", False)):
            self.assertEqual(sh.PutInside.can(v, s), ok)


if __name__ == "__main__":
    unittest.main()
