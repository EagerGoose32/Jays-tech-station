"""Subtitles for an episode that has none: looks for them online and puts them next to the video, where Kodi and every other player find them
too. And, only if you ask for it, inside the video (put_inside). No GTK in here, and all of it takes a while."""
import difflib
import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import mpvlib
import privacy
import sysutil as su

SITE = "https://api.gestdown.info"  # hands out what's on Addic7ed and SuperSubtitles. Shows only. Free, and without an account
AGENT = "JaysTechStation (github.com/EagerGoose32/Jays-tech-station)"
AGAIN = 7 * 86400                   # seconds until we ask once more for one that nobody had
TRIES = 4                           # files we look into, at most
BIG = 3 << 20                       # bytes: more than any subtitles
SPARE = 100 << 20                   # bytes that have to stay free on the drive
INSIDE = (".srt", ".ass", ".ssa")   # what we can put inside a video
SOURCES = ({"web", "webdl", "webrip", "dsnp", "nf", "amzn", "hmax", "max", "hulu", "atvp"}, {"dvd", "dvdrip", "bluray", "bdrip", "brrip", "bd", "remux", "hddvd"},
           {"hdtv", "pdtv", "tvrip", "dsr"})
_lock = threading.Lock()


class Trouble(Exception):
    """What to tell you."""


# ------------------------------------------------------------------ what we know
def _file():
    return os.path.join(su.HOME, ".config/jays-tech-station/tv-subtitles.json")


def known():
    """{video: {"file": the subtitles we got, "was": their md5, "tried": [ids], "none": when nobody had any, "lang"}}"""
    try:
        with open(_file(), encoding="utf-8") as f:
            r = json.load(f)
        return r if isinstance(r, dict) else {}
    except (OSError, ValueError):
        return {}


def _keep(video, **what):
    with _lock:
        all_ = known()
        all_[video] = what
        try:
            os.makedirs(os.path.dirname(_file()), exist_ok=True)
            su.write_private(_file(), json.dumps(all_))
        except OSError as e:  # (then we ask again next time)
            print("subtitles, what we know:", e)


# ------------------------------------------------------------------ asking
def _ask(path):
    """Its answer as bytes, or None if there's no such thing."""
    try:
        with privacy.urlopen(urllib.request.Request(SITE + path, headers={"User-Agent": AGENT}), "subs", timeout=20) as r:
            return r.read(BIG)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise Trouble("The subtitle site is busy. Try again later." if e.code in (423, 429, 503) else f"The subtitle site answered with an error ({e.code}).") from e
    except privacy.Blocked as e:
        raise Trouble(str(e)) from e
    except OSError as e:
        raise Trouble("The subtitle site can't be reached.") from e


def _json(path):
    try:
        return json.loads(_ask(path) or b"{}")
    except ValueError as e:
        raise Trouble("The subtitle site said something strange.") from e


def plain(name):
    """For comparing names: "King of the Hill (1997)" → "king of the hill"."""
    name = re.sub(r"\((19|20)\d\d\)\s*$", "", name.lower()).replace("&", " and ").replace("'", "").replace("’", "")
    return " ".join(re.sub(r"[\W_]+", " ", name).split())


def _show(title):
    """Its number there. Only if the name is really the same, and only one is called that."""
    some = _json("/shows/search/" + urllib.parse.quote(re.sub(r"\s*\((19|20)\d\d\)\s*$", "", title), safe="")).get("shows") or []
    same = [s for s in some if s["name"].strip().lower() == title.strip().lower()] or [s for s in some if plain(s["name"]) == plain(title)]
    return same[0]["id"] if len(same) == 1 else None


def same_episode(ours, theirs):
    """Not everyone counts episodes the same way, so their title has to look like ours. If one of them has no real title, we can't tell."""
    a, b = plain(ours), plain(theirs)
    if any(not x or re.fullmatch(r"(episode|part|chapter)? ?\d*|tb[ad]", x) for x in (a, b)):
        return True
    if difflib.SequenceMatcher(None, a, b).ratio() > 0.6:
        return True
    a, b = set(a.split()) - {"the", "a", "of", "and"}, set(b.split()) - {"the", "a", "of", "and"}
    return len(a & b) >= 0.6 * max(1, min(len(a), len(b)))  # (two short ones in one episode, and only one of them named)


def _source(words):
    return next((i for i, some in enumerate(SOURCES) if words & some), None)


def _words(text):
    return set(re.sub(r"[\W_]+", " ", re.sub(r"\bweb[ ._-]?dl\b", "webdl", re.sub(r"\bblu-ray\b", "bluray", text.lower()))).split())


def order(some, video, sounds=False):
    """The best first: made for the same copy of the show, then what most people took. sounds: rather with [DOOR CREAKS]."""
    name = os.path.splitext(os.path.basename(video))[0]
    ours, group = _words(name), _words(name.rsplit("-", 1)[1]) if "-" in name else set()

    def worse(c):
        words = _words(f"{c.get('version') or ''} {c.get('release') or ''}")
        a, b = _source(ours), _source(words)
        return not (group and len(group) == 1 and group <= words), 1 if a is None or b is None else 0 if a == b else 2, bool(c.get("hearingImpaired")) != sounds, -(c.get("downloadCount") or 0)
    return sorted((c for c in some if c.get("completed", True)), key=worse)


# ------------------------------------------------------------------ is it any good
def text_of(data):
    """Those files come in all kinds of letters."""
    for kind in ("utf-8-sig", "utf-16") if data[:2] in (b"\xff\xfe", b"\xfe\xff") else ("utf-8-sig",):
        try:
            return data.decode(kind).replace("\r\n", "\n").replace("\r", "\n")
        except UnicodeDecodeError:
            pass
    return data.decode("cp1252", errors="replace").replace("\r\n", "\n").replace("\r", "\n")


SRT = re.compile(r"^(\d+):(\d\d):(\d\d)[,.](\d{1,3})[ \t]*-->[ \t]*(\d+):(\d\d):(\d\d)[,.](\d{1,3})", re.M)
ASS = re.compile(r"^Dialogue:[^,\n]*,(\d+):(\d\d):(\d\d)\.(\d\d),(\d+):(\d\d):(\d\d)\.(\d\d)", re.M)


def kind_of(text):
    """".srt", ".ass", or "" if it isn't subtitles."""
    return ".ass" if "[Script Info]" in text and ASS.search(text) else ".srt" if SRT.search(text) else ""


def _secs(h, m, s, part):
    return int(h) * 3600 + int(m) * 60 + int(s) + int(part) / 10 ** len(part)


def fits(text, long):
    """Can this be about a video of that many seconds? Not if somebody still talks after it, or never does in the second half."""
    ends = [_secs(*m.groups()[:4]) for m in (ASS if kind_of(text) == ".ass" else SRT).finditer(text)]
    return len(ends) > 2 and (not long or 0.5 * long < max(ends) < long + 5)


# ------------------------------------------------------------------ getting them
def _save(video, text, lang, sounds):
    """Next to the video. Never over something that's there."""
    stem, kind = os.path.splitext(video)[0], kind_of(text)
    for n in ("", *(f".{i}" for i in range(2, 50))):
        path = f"{stem}{n}.{lang}{'.sdh' if sounds else ''}{kind}"
        try:
            with open(path, "x", encoding="utf-8") as f:
                f.write(text)
            return path
        except FileExistsError:
            continue
        except OSError as e:
            try:
                if os.path.exists(path):
                    os.remove(path)  # (only half of it: the drive is full)
            except OSError:
                pass
            raise Trouble(f"The subtitles can't be saved next to the video: {e.strerror or e}.") from e
    raise Trouble("There are too many subtitle files next to that video already.")


def find(x, show, long=0, lang="en", sounds=False, another=False):
    """The file with subtitles we got for this episode, or None if nobody has any. x, show: from kodi.read(). long: how many seconds it really takes.
    another: those we got weren't right, so the next one takes their place."""
    if not show:
        return None
    video, was = x["file"], known().get(x["file"], {})
    if was.get("lang") != lang:
        was = {}
    if not another and time.time() - was.get("none", 0) < AGAIN:
        return None
    tried = list(was.get("tried", []))
    number = _show(show["title"])
    r = _json(f"/subtitles/get/{number}/{x['season']}/{x['episode']}/{urllib.parse.quote(lang)}") if number else {}
    some = order(r.get("matchingSubtitles") or [], video, sounds) if same_episode(x["title"], (r.get("episode") or {}).get("title") or "") else []
    if another and some and all(c["subtitleId"] in tried for c in some):
        raise Trouble("Those were all of them.")
    for c in [c for c in some if c["subtitleId"] not in tried][:TRIES]:
        tried.append(c["subtitleId"])
        text = text_of(_ask(c["downloadUri"]) or b"")
        if not kind_of(text) or not fits(text, long):
            continue
        old = was.get("file")
        if another and old and _md5(old) == was.get("was") and old.endswith(kind_of(text)):  # ours, and you didn't change it
            try:
                with open(old, "w", encoding="utf-8") as f:
                    f.write(text)
            except OSError as e:
                raise Trouble(f"The subtitles can't be saved: {e.strerror or e}.") from e
            path = old
        else:
            path = _save(video, text, lang, bool(c.get("hearingImpaired")))
        _keep(video, file=path, was=_md5(path), tried=tried, lang=lang)
        return path
    if another:
        _keep(video, **{**was, "tried": tried, "lang": lang})
        raise Trouble("There aren't any others that fit.")
    _keep(video, none=time.time(), tried=tried, lang=lang)
    return None


def _md5(path):
    try:
        with open(path, "rb") as f:
            return hashlib.md5(f.read(BIG)).hexdigest()
    except OSError:
        return ""


# ------------------------------------------------------------------ inside the video
def later(text, secs):
    """The same subtitles, so many seconds later (or sooner). What would come before the beginning is left out."""
    if not secs:
        return text

    def stamp(t, ass):
        t = round(t * (100 if ass else 1000))
        a, unit = divmod(t, 100 if ass else 1000)
        return f"{a // 3600}:{a // 60 % 60:02}:{a % 60:02}.{unit:02}" if ass else f"{a // 3600:02}:{a // 60 % 60:02}:{a % 60:02},{unit:03}"

    def times(m):
        g = m.groups()
        return max(0.0, _secs(*g[:4]) + secs), _secs(*g[4:]) + secs
    if kind_of(text) == ".ass":
        out = []
        for line in text.split("\n"):
            m = ASS.match(line)
            if m:
                a, b = times(m)
                if b <= 0:
                    continue
                line = f"{line[:m.start(1)]}{stamp(a, True)},{stamp(b, True)}{line[m.end():]}"
            out.append(line)
        return "\n".join(out)
    out = []
    for part in re.split(r"\n[ \t]*\n", text.strip()):
        m = SRT.search(part)
        if m and times(m)[1] > 0:
            a, b = times(m)
            out.append(f"{len(out) + 1}\n{stamp(a, False)} --> {stamp(b, False)}{part[m.end():]}")
    return "\n\n".join(out) + "\n"


class PutInside:
    """Makes a new .mkv with everything that was in the old one and these subtitles, checks that nothing is missing or different, and only then
    puts it in the place of the old one. Nothing is converted. run() on a thread; far: 0 to 1; stop() leaves the old one as it is."""

    def __init__(self, video, subs, lang="en", shift=0):
        self.video, self.subs, self.lang, self.shift = os.path.realpath(video), subs, lang, shift
        self.far, self.stopped, self._p, self.over = 0.0, False, None, threading.Event()
        self.number = 0  # which subtitles in the video these are, once they're in it (1 is the first)

    @staticmethod
    def can(video, subs):
        return isinstance(subs, str) and video.lower().endswith(".mkv") and subs.lower().endswith(INSIDE)

    def stop(self):
        self.stopped = True
        p = self._p
        if p:
            p.kill()

    def _look(self, path):
        r = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_chapters", "-of", "json", path], capture_output=True, stdin=subprocess.DEVNULL)
        d = json.loads(r.stdout or b"{}")
        if r.returncode or not d.get("streams"):
            raise Trouble("That video can't be read.")
        facts = [(s.get("codec_type"), s.get("codec_name"), s.get("extradata_size"), (s.get("tags") or {}).get("language"), (s.get("tags") or {}).get("title"),
                  {k: v for k, v in (s.get("disposition") or {}).items() if v}) for s in d["streams"]]
        return facts, [(c.get("start"), c.get("end"), c.get("tags")) for c in d.get("chapters", [])]

    def _run(self, cmd, step):
        """Reads the list of everything in the file (when, how big, which bytes) that ffmpeg writes. {stream: one number for all of that}"""
        sums = {}
        self._p = p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL, text=True)
        said = []
        t = threading.Thread(target=lambda: said.append(p.stderr.read()[-400:]), daemon=True)
        t.start()
        if self.stopped:
            p.kill()
        for i, line in enumerate(p.stdout):
            if line[0] != "#":
                n, _dts, pts, _long, size, md5 = (v.strip() for v in line.split(",")[:6])
                sums.setdefault(int(n), hashlib.md5()).update(f"{pts},{size},{md5};".encode())
            if not i % 2000:
                step()
        p.wait()
        t.join(5)
        if self.stopped:
            raise Trouble("Stopped. Your video is as it was.")
        if p.returncode:
            raise Trouble(f"That didn't work, so your video is as it was. {(said or [''])[0].strip()[-160:]}")
        return {n: h.hexdigest() for n, h in sums.items()}

    def run(self):
        folder, name = os.path.split(self.video)
        new, words = (os.path.join(folder, f".{os.path.splitext(name)[0]}.tech-station{x}") for x in ("-new", "-subs" + os.path.splitext(self.subs)[1].lower()))
        try:
            before = os.stat(self.video)
            if shutil.disk_usage(folder).free < before.st_size + SPARE:
                raise Trouble(f"That drive needs {before.st_size / 1e9:.1f} GB free for a moment, and it hasn't got that.")
            self._make(new, words, before)
        except OSError as e:
            raise Trouble(f"That didn't work, so your video is as it was: {e.strerror or e}.") from e
        finally:
            for f in (new, words):
                try:
                    os.remove(f)
                except OSError:
                    pass
            self.over.set()

    def _make(self, new, words, before):
        with open(self.subs, "rb") as f:
            text = later(text_of(f.read(BIG)), self.shift)
        if not kind_of(text):
            raise Trouble("Those aren't subtitles we can put inside a video.")
        with open(words, "w", encoding="utf-8") as f:
            f.write(text)
        streams, chapters = self._look(self.video)
        n = sum(s[0] == "subtitle" for s in streams)
        self.number = n + 1
        name, codes, _called = mpvlib.LANGUAGES.get(self.lang, mpvlib.LANGUAGES["en"])
        code = next((c for c in ("eng", "spa", "fre", "ger", "ita", "por", "dut", "pol", "swe", "rus", "hin", "jpn", "kor", "chi") if c in codes), "und")
        every = ["-map", "0", "-map", "-0:t?", "-c", "copy", "-f", "framehash", "-hash", "md5", "pipe:1"]

        def step():
            try:
                self.far = min(0.7, 0.7 * os.path.getsize(new) / before.st_size)
            except OSError:
                pass
        # (the times stay exactly what they were: copyts and those two. And no track becomes the default one that wasn't)
        was = self._run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-copyts", "-i", self.video, "-i", words, "-map", "0", "-map", "1:0", "-c", "copy",
                         f"-metadata:s:s:{n}", f"language={code}", f"-metadata:s:s:{n}", f"title={name}", f"-disposition:s:{n}", "0", "-map_metadata", "0", "-map_chapters", "0",
                         "-avoid_negative_ts", "disabled", "-default_mode", "passthrough", "-max_interleave_delta", "0", "-f", "matroska", new, *every], step)
        with open(new, "rb") as f:  # what really is on the drive, not what's still in memory
            os.fsync(f.fileno())
            os.posix_fadvise(f.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
        self.far = 0.75
        now = self._run(["ffmpeg", "-nostdin", "-v", "error", "-copyts", "-i", new, *every], lambda: setattr(self, "far", min(0.97, self.far + 0.002)))
        after, its = self._look(new)
        extra = [s for s in after if s[0] == "subtitle"][n:]
        rest = list(after)
        if len(extra) == 1:
            rest.remove(extra[0])
        theirs = {k: v for k, v in was.items() if streams[k][0] != "attachment"}
        fresh = len(streams) if after[-1] == (extra or [None])[0] else next((i for i, s in enumerate(after) if extra and s is extra[0]), -1)
        same = [v for k, v in sorted(now.items()) if k != fresh] == [v for _k, v in sorted(theirs.items())]
        if len(extra) != 1 or rest != streams or its != chapters or not same or fresh not in now:
            raise Trouble("The new file wasn't exactly like the old one, so your video is as it was. The subtitles next to it work just as well.")
        at = os.stat(self.video)
        if (at.st_size, at.st_mtime_ns) != (before.st_size, before.st_mtime_ns):
            raise Trouble("Something else changed that video meanwhile, so it's left alone.")
        if self.stopped:
            raise Trouble("Stopped. Your video is as it was.")
        try:
            shutil.copystat(self.video, new)
        except OSError:
            pass  # (some drives don't keep those)
        os.replace(new, self.video)
        self.far = 1.0
