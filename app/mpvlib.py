"""mpv inside our own window: it plays the file and the sound, and hands us each picture as pixels. Talks to libmpv, which comes with a
package of its own (libmpv2). No GTK in here."""
import ctypes as C
import json
import locale
import os
import re
import threading

import sysutil as su

LIBS = ("libmpv.so.2", "libmpv.so.1")
STRING, DOUBLE, SHUTDOWN, START_FILE, END_FILE, LOADED, PLAYING, CHANGED = 1, 5, 1, 6, 7, 8, 21, 22  # what mpv calls these numbers
EOF, ERROR = 0, 4
SIZE, FORMAT, STRIDE, PIXELS = 17, 18, 19, 20
SUBS = (".srt", ".ass", ".ssa", ".sub", ".idx", ".smi", ".vtt")  # files with subtitles
SUB_DIRS = {"subs", "sub", "subtitles", "subtitle"}                   # and the folders they come in
FILMS = (".mkv", ".mp4", ".avi", ".m4v", ".mov", ".ts", ".m2ts", ".wmv", ".mpg", ".mpeg", ".webm", ".flv", ".ogm", ".divx")
PARTS = re.compile(r"forced|\bsigns?\b|\bsongs?\b|commentary|karaoke", re.I)  # only a few lines of it, or somebody talking about the movie
DEAF = re.compile(r"(?<![a-z])(sdh|cc|hi)(?![a-z])|hearing", re.I)              # [DOOR CREAKS]
ASIDE = re.compile(r"commentary|audio descri|descriptive|\bAD\b|visually|karaoke|isolated", re.I)  # not the movie's own sound
# What you can pick: {code: (its name, the codes files use, what a track with no code may be called)}
LANGUAGES = {k: (name, {k, *codes.split()}, re.compile(rf"(?<![a-z])({'|'.join([*codes.split(), *names.split()])})(?![a-z])", re.I)) for k, name, codes, names in (
    ("en", "English", "eng", "en english"), ("es", "Spanish", "spa esp", "spanish español castellano latino"), ("fr", "French", "fre fra", "french français"),
    ("de", "German", "ger deu", "german deutsch"), ("it", "Italian", "ita", "italian italiano"), ("pt", "Portuguese", "por", "portuguese português"),
    ("nl", "Dutch", "dut nld", "dutch nederlands"), ("pl", "Polish", "pol", "polish polski"), ("sv", "Swedish", "swe", "swedish svenska"),
    ("ru", "Russian", "rus", "russian русский"), ("hi", "Hindi", "hin", "hindi"), ("ja", "Japanese", "jpn jap", "japanese 日本語"),
    ("ko", "Korean", "kor", "korean 한국어"), ("zh", "Chinese", "chi zho cmn yue", "chinese mandarin cantonese 中文"))}
DRM, NVIDIA, LISTS = "/sys/class/drm", "0x10de", 2 << 16 | 2  # (mpv takes more than one decoder to try since that version, 0.37)
_lib = None


def decoders(version):
    """Which chip unpacks the video, as options for mpv. By itself mpv tries NVIDIA first. In a laptop with two, that keeps the big one awake for
    as long as the show lasts, and the fans on, for work the small one does easily. So then it's the small one, and the other only if that can't."""
    nodes = {n: su.read(f"{DRM}/{n}/device/vendor").strip() for n in sorted(su.listdir(DRM)) if n.startswith("renderD")}
    small = [n for n, who in nodes.items() if who and who != NVIDIA]
    if version < LISTS or not small or NVIDIA not in nodes.values():
        return {"hwdec": "auto-copy-safe"}
    return {"hwdec": "vaapi-copy,auto-copy-safe", "vaapi-device": f"/dev/dri/{small[0]}"}  # (say which: the first can be either of them)


def _tongue(t):
    """The language a track says it is in, or "" if it doesn't."""
    lang = (t.get("lang") or "").lower().replace("_", "-").split("-")[0]
    return "" if lang in ("", "und", "unk", "mis", "mul", "zxx") else lang


def _speaks(t, want):
    _name, codes, called = LANGUAGES[want]
    return _tongue(t) in codes if _tongue(t) else bool(called.search(t.get("title") or ""))


def audio(tracks, want):
    """(the number of the track to hear, is that another language than you want?). want: one of LANGUAGES, or "" for what the file says.
    mpv goes by what the file calls its default, and that can be any language."""
    some = [t for t in tracks if t.get("type") == "audio"]
    if not some or want not in LANGUAGES:
        return None, False

    def worse(i):
        t = some[i]
        aside = bool(t.get("visual-impaired") or ASIDE.search(t.get("title") or ""))
        return aside, 0 if _speaks(t, want) else 2 if _tongue(t) else 1, not t.get("default"), i  # (one that doesn't say may still be it)
    t = some[min(range(len(some)), key=worse)]
    return t["id"], bool(_tongue(t)) and not _speaks(t, want)


def heard_as(tracks):
    """[(number, what to call it)] of the sound tracks, for a list to pick from."""
    out = []
    for k, t in enumerate((t for t in tracks if t.get("type") == "audio"), 1):
        lang = _tongue(t)
        name = next((n for n, codes, _c in LANGUAGES.values() if lang in codes), lang.upper())
        out.append((t["id"], " · ".join(dict.fromkeys(x for x in (name or f"Track {k}", (t.get("title") or "").strip()) if x))))
    return out


def _list(folder):
    try:
        return sorted(os.listdir(folder))
    except OSError:
        return []


def nearby(path):
    """The subtitle files that belong to it: next to it, or in a folder for them ("Subs", also with a folder in it for each episode).
    Not the ones of episode 10 for episode 1. Looks at the drive, so not on the GTK thread."""
    folder, name = os.path.split(path)
    if not os.path.isabs(path):
        return []
    stem, here = os.path.splitext(name)[0], _list(folder)
    alone = sum(f.lower().endswith(FILMS) for f in here) == 1  # then whatever is in "Subs" is about this one

    def some(at, all_=False):
        return [os.path.join(at, f) for f in _list(at) if f.lower().endswith(SUBS) and (all_ or f.startswith(stem + "."))]
    out = some(folder)
    for d in here:
        if d.lower() in SUB_DIRS:
            out += some(os.path.join(folder, d), alone) + some(os.path.join(folder, d, stem), True)
    # (an .idx and a .sub are one thing in two files, and the .idx is the one to open)
    return [f for f in out if not (f.lower().endswith(".sub") and any(x.lower() == f[:-4].lower() + ".idx" for x in out))]


def _whose(t, path, near):
    """What a subtitle file calls itself after the name of the movie, or None if it's about something else."""
    file, stem = t.get("external-filename") or "", os.path.splitext(os.path.basename(path))[0]
    name = os.path.basename(file)
    return name[len(stem):] if name.startswith(stem + ".") else name if file in near else None


def _by_name(name):
    """The language in a file name: "en" for .en.srt and .en.forced.srt. (.hi is hearing impaired, far more often than Hindi)"""
    m = re.search(r"[._-]([a-z]{2,3})(?:[._-](?:forced|sdh|cc|hi|full))*\.[a-z]+$", name, re.I)
    code = m[1].lower() if m else ""
    return next((k for k, (_n, codes, _c) in LANGUAGES.items() if code in codes and code != "hi"), "")


def subtitles(tracks, path, want="en", first="", sounds=False, near=()):
    """The number of the subtitles to show, or None. mpv's own choice skips those that don't say their language, and takes "forced" ones (only
    the lines in Klingon) over all of it. tracks: mpv's track-list. want: one of LANGUAGES. first: "file" for subtitle files before those inside
    the movie, "inside" the other way round, "" for whichever fits best. sounds: rather with [DOOR CREAKS]. near: files that are about this one,
    whatever they're called."""
    best = []
    _name, codes, called = LANGUAGES.get(want, LANGUAGES["en"])
    for i, t in enumerate(t for t in tracks if t.get("type") == "sub"):
        name, lang, file = t.get("title") or "", _tongue(t), bool(t.get("external"))
        if file:
            name = _whose(t, path, near)
            if name is None:
                continue
            lang = lang or _by_name(name)
        right = lang in codes or bool(called.search(name))
        if not right and (lang or any(c.search(name) for _n, _k, c in LANGUAGES.values())):
            continue
        part = bool(t.get("forced") or PARTS.search(name))
        place = first in ("file", "inside") and file != (first == "file")
        best.append((part, place, not right, bool(t.get("hearing-impaired") or DEAF.search(name)) != sounds, not t.get("default"), file, i, t["id"]))
    return min(best)[-1] if best else None


def captions(tracks):
    """Live TV has its captions inside the picture, and mpv lists them once for every size that picture comes in. Only those of the size that's on have
    words in them: their number, or None."""
    pictures = [t for t in tracks if t.get("type") == "video" and not t.get("albumart")]
    some = [t["id"] for t in tracks if t.get("type") == "sub" and t.get("codec") == "eia_608"]
    on = next((i for i, t in enumerate(pictures) if t.get("selected")), None)
    return some[on] if on is not None and len(some) == len(pictures) else None


def which(t):
    """What we remember subtitles by: their file, or their number if they're inside the movie."""
    return t and (t.get("external-filename") if t.get("external") else t["id"])


def read_as(tracks, path, near=()):
    """[(which, what to call it)] of the subtitles, for a list to pick from. which: its file, or its number if it's inside the movie."""
    out, k = [], 0
    for t in (t for t in tracks if t.get("type") == "sub"):
        k += 1
        file = t.get("external-filename") if t.get("external") else ""
        if file:
            if _whose(t, path, near) is not None:
                out.append((file, os.path.basename(file)))
            continue
        lang, title = _tongue(t), (t.get("title") or "").strip()
        name = next((n for n, codes, _c in LANGUAGES.values() if lang in codes), lang.upper())
        out.append((t["id"], " · ".join(dict.fromkeys(x for x in (name or f"Track {k}", title, "forced" * bool(t.get("forced")), "inside the file") if x))))
    return out


class _Param(C.Structure):
    _fields_ = [("type", C.c_int), ("data", C.c_void_p)]


class _Event(C.Structure):
    _fields_ = [("id", C.c_int), ("error", C.c_int), ("userdata", C.c_uint64), ("data", C.c_void_p)]


class _End(C.Structure):
    _fields_ = [("reason", C.c_int), ("error", C.c_int), ("entry", C.c_int64)]


class _Property(C.Structure):
    _fields_ = [("name", C.c_char_p), ("format", C.c_int), ("data", C.c_void_p)]


_Update = C.CFUNCTYPE(None, C.c_void_p)


def lib():
    """libmpv, or None if it isn't installed."""
    global _lib
    if _lib is None:
        for name in LIBS:
            try:
                m = C.CDLL(name)
            except OSError:
                continue
            m.mpv_create.restype = C.c_void_p
            m.mpv_client_api_version.restype = C.c_ulong
            m.mpv_wait_event.restype = C.POINTER(_Event)
            m.mpv_wait_event.argtypes = [C.c_void_p, C.c_double]
            for f, args in (("mpv_initialize", [C.c_void_p]), ("mpv_set_option_string", [C.c_void_p, C.c_char_p, C.c_char_p]),
                            ("mpv_command_async", [C.c_void_p, C.c_uint64, C.POINTER(C.c_char_p)]), ("mpv_command", [C.c_void_p, C.POINTER(C.c_char_p)]),
                            ("mpv_wakeup", [C.c_void_p]), ("mpv_observe_property", [C.c_void_p, C.c_uint64, C.c_char_p, C.c_int]),
                            ("mpv_get_property_string", [C.c_void_p, C.c_char_p]), ("mpv_free", [C.c_void_p]),
                            ("mpv_set_property_async", [C.c_void_p, C.c_uint64, C.c_char_p, C.c_int, C.c_void_p]), ("mpv_terminate_destroy", [C.c_void_p]),
                            ("mpv_render_context_create", [C.POINTER(C.c_void_p), C.c_void_p, C.POINTER(_Param)]), ("mpv_render_context_free", [C.c_void_p]),
                            ("mpv_render_context_set_update_callback", [C.c_void_p, _Update, C.c_void_p]), ("mpv_render_context_update", [C.c_void_p]),
                            ("mpv_render_context_render", [C.c_void_p, C.POINTER(_Param)])):
                getattr(m, f).argtypes = args
            m.mpv_render_context_set_update_callback.restype = m.mpv_render_context_free.restype = m.mpv_terminate_destroy.restype = m.mpv_wakeup.restype = None
            m.mpv_render_context_update.restype = C.c_uint64
            m.mpv_get_property_string.restype, m.mpv_free.restype = C.c_void_p, None
            _lib = m
            break
    return _lib


class Player:
    """One mpv. picture(): there's a new one in `take()`. told(what, n): "playing" (also when it's there after a seek()), "over" or "bad", about
    the nth thing you asked play() for. Both come from threads of their own. `at` and `long`: how far in it is and how long it takes, in
    seconds. `aspect`: how many times as wide as it's high. 0 if it doesn't know (yet).
    Nothing here waits for mpv, so a drive that has to wake up can't hold up the window."""

    def __init__(self, width, height, picture, told, subs=False, speak="", mine=None, read=None, own=None, heard=None, **options):
        self.m = lib()
        if self.m is None:
            raise OSError("libmpv isn't installed")
        locale.setlocale(locale.LC_NUMERIC, "C")  # mpv won't start without it: it reads and writes numbers with a point
        self.picture, self.told, self.closed, self.asked = picture, told, False, 0
        self.subs, self.sub, self._choice = subs, None, threading.Lock()  # do you want subtitles, and which ones does this file have
        self.read = {"want": "en", "first": "", "sounds": False, **(read or {})}  # what kind of subtitles (see subtitles())
        self.own, self.near = dict(own or {}), []  # {file: {"pick": which, "shift": seconds}} where you picked them yourself, and the files that belong to this one
        self.heard = dict(heard or {})  # {file: {"subs": which, "shift": seconds}} where we listened for it (subsync.known())
        self.speak, self.mine = speak, dict(mine or {})  # the language you want to hear, and {file: track} where you picked one yourself
        self.tracks, self.path, self.track, self.foreign = [], "", None, False  # foreign: this one isn't in your language, so it gets subtitles
        self.at = self.long = self.aspect = 0.0
        self.h = C.c_void_p(self.m.mpv_create())
        if not self.h:
            raise OSError("mpv didn't start")
        for k, v in {"vo": "libmpv", "config": "no", "terminal": "no", "input-default-bindings": "no", "osc": "no", "osd-level": "0", "idle": "yes",
                     "ytdl": "no", "load-scripts": "no", "sid": "no", "sub-auto": "fuzzy",
                     "audio-client-name": "Tech Station TV", **decoders(self.m.mpv_client_api_version()), **options}.items():
            self.m.mpv_set_option_string(self.h, k.replace("_", "-").encode(), str(v).encode())
        if self.m.mpv_initialize(self.h) < 0:
            self.m.mpv_terminate_destroy(self.h)
            raise OSError("mpv didn't start")
        for name in (b"time-pos", b"duration"):
            self.m.mpv_observe_property(self.h, 0, name, DOUBLE)
        self._lock, self._want, self._done = threading.Lock(), (width, height), bytearray(width * height * 4)
        self._make_room()
        self._due = threading.Event()
        self._called = _Update(lambda _x: self._due.set())  # (kept: C has it too)
        self.r, kind = C.c_void_p(), C.c_char_p(b"sw")
        if self.m.mpv_render_context_create(C.byref(self.r), self.h, (_Param * 2)(_Param(1, C.cast(kind, C.c_void_p)), _Param(0, None))) < 0:
            self.m.mpv_terminate_destroy(self.h)
            raise OSError("this mpv can't draw in our window")
        self.m.mpv_render_context_set_update_callback(self.r, self._called, None)
        self._threads = [threading.Thread(target=f, daemon=True) for f in (self._draw, self._listen)]
        for t in self._threads:
            t.start()

    def _make_room(self):
        """For pictures of the size you want now. Later only on the thread that draws. True if that's another size."""
        with self._lock:
            if self._want == (getattr(self, "width", 0), getattr(self, "height", 0)):
                return False
            self.width, self.height = self._want
            self.stride = self.width * 4
            self._room = C.create_string_buffer(self.stride * self.height + 64)
            self._at = (C.addressof(self._room) + 63) & ~63  # (faster for mpv on a round address)
        self._size, self._format, self._row = (C.c_int * 2)(self.width, self.height), C.c_char_p(b"bgr0"), C.c_size_t(self.stride)
        self._params = (_Param * 5)(_Param(SIZE, C.cast(self._size, C.c_void_p)), _Param(FORMAT, C.cast(self._format, C.c_void_p)),
                                    _Param(STRIDE, C.cast(C.pointer(self._row), C.c_void_p)), _Param(PIXELS, self._at), _Param(0, None))
        return True

    # ------------------------------------------------------------ threads
    def _draw(self):
        while True:
            self._due.wait()
            self._due.clear()
            if self.closed:
                return
            other = self._make_room()
            if self.m.mpv_render_context_update(self.r) & 1 or other:
                self.m.mpv_render_context_render(self.r, self._params)  # (waits for the moment this picture is due)
                with self._lock:
                    if len(self._done) != self.stride * self.height:
                        self._done = bytearray(self.stride * self.height)
                    C.memmove((C.c_char * len(self._done)).from_buffer(self._done), self._at, len(self._done))
                if not self.closed:
                    self.picture()

    def _listen(self):
        n = 0
        while not self.closed:
            e = self.m.mpv_wait_event(self.h, -1).contents
            if e.id == SHUTDOWN:
                return
            if self.closed:
                return
            if e.id == START_FILE:
                n = C.cast(e.data, C.POINTER(C.c_int64)).contents.value  # (mpv counts them too)
            elif e.id == LOADED:
                self._choose()
            elif e.id == CHANGED:
                what = C.cast(e.data, C.POINTER(_Property)).contents
                if n == self.asked:  # (not where the last one was)
                    setattr(self, "at" if what.name == b"time-pos" else "long", C.cast(what.data, C.POINTER(C.c_double)).contents.value if what.format == DOUBLE else 0.0)
            elif e.id == PLAYING:
                if n == self.asked:  # (it doesn't say so if it's the same as the last one's)
                    self.at, self.long, self.aspect = (float(self._get(name) or 0) for name in ("time-pos", "duration", "video-params/aspect"))
                self.told("playing", n)
            elif e.id == END_FILE:
                end = C.cast(e.data, C.POINTER(_End)).contents
                if end.reason in (EOF, ERROR):  # (or it made room for the next one)
                    self.told("over" if end.reason == EOF else "bad", end.entry)

    def _get(self, name):
        """Waits for mpv, so only on the thread that listens."""
        at = self.m.mpv_get_property_string(self.h, name.encode())
        if not at:
            return ""
        try:
            return C.string_at(at).decode(errors="replace")
        finally:
            self.m.mpv_free(at)

    def _tracks(self):
        return json.loads(self._get("track-list") or "[]")

    def _load(self, tracks, files):
        """The tracks there are with these subtitle files too, where mpv didn't find them by itself. It opens them, so without holding _choice."""
        have = {t.get("external-filename") for t in tracks}
        some = [f for f in dict.fromkeys(files) if f not in have]
        for f in some:
            self.m.mpv_command(self.h, (C.c_char_p * 4)(b"sub-add", os.fsencode(f), b"auto", None))  # (one that's no good just isn't in the list then)
        return self._tracks() if some else tracks

    def _choose(self):
        """Before its first picture: which sound, and which subtitles."""
        path = self._get("path")
        own, near, tracks = self.own.get(path, {}), nearby(path), []
        try:
            tracks = self._tracks()
            tracks = self._load(tracks, near + [f for f in [own.get("pick")] if isinstance(f, str)])
        except (ValueError, OSError) as e:  # (it plays without them)
            print("tv: tracks:", e)
        with self._choice:
            self.tracks, self.path, self.near = tracks, path, near
            self.track = next((t["id"] for t in tracks if t.get("type") == "audio" and t.get("selected")), None)
            self._pick_audio()
            self._pick_subs()
            self._show_subs()

    def _pick_subs(self):
        """The ones you picked for this file, or else the best there are."""
        pick = self.own.get(self.path, {}).get("pick")
        subs = [t for t in self.tracks if t.get("type") == "sub"]
        yours = next((t["id"] for t in subs if pick is not None and pick == (t.get("external-filename") if t.get("external") else t["id"])), None)
        inside = captions(self.tracks) if yours is None else None
        self.sub = next((n for n in (yours, inside) if n is not None), None)
        if self.sub is None:
            self.sub = subtitles(self.tracks, self.path, near=self.near, **self.read)

    def _pick_audio(self):
        which, self.foreign = audio(self.tracks, self.speak)
        if self.mine.get(self.path) in [n for n, _name in heard_as(self.tracks)]:
            which, self.foreign = self.mine[self.path], False
        self.foreign = self.foreign and self.speak == self.read["want"]  # (then subtitles help)
        if which is not None and which != self.track:
            self.track = which
            self.put("aid", which)

    def _show_subs(self):
        self.put("sub-delay", self.delay())
        self.put("sid", self.sub if (self.subs or self.foreign) and self.sub is not None else "no")

    def _shown(self):
        """mpv's description of the subtitles this file has, or None."""
        return next((t for t in self.tracks if t.get("type") == "sub" and t["id"] == self.sub), None)

    def by_hand(self):
        """Did you move these yourself?"""
        return "shift" in self.own.get(self.path, {})

    def delay(self):
        """So many seconds later (or sooner) the subtitles come: what you said, or else what we heard."""
        mine, heard = self.own.get(self.path, {}), self.heard.get(self.path, {})
        if "shift" in mine:
            return mine["shift"]
        return heard.get("shift") or 0 if heard and heard.get("subs") == which(self._shown()) else 0

    # ------------------------------------------------------------ what you can ask
    def want_subs(self, on):
        """Now, and for whatever comes next."""
        with self._choice:
            self.subs, self.foreign = on, False
            self._show_subs()

    def want_audio(self, speak):
        """Another language, now and for whatever comes next."""
        with self._choice:
            self.speak = speak
            self._pick_audio()
            self._show_subs()

    def want_read(self, **read):
        """Another kind of subtitles, now and for whatever comes next."""
        with self._choice:
            self.read.update(read)
            self._pick_audio()
            self._pick_subs()
            self._show_subs()

    def reads(self):
        """(which subtitles this file shows, or None, [(which, what to call it)])"""
        with self._choice:
            t = self._shown()
            some = read_as(self.tracks, self.path, [*self.near, self.own.get(self.path, {}).get("pick")])
        return which(t), some

    def to_hear(self):
        """(its file, which subtitles, mpv's description of the sound and of the subtitles), or None. For subsync.Listen."""
        with self._choice:
            subs = self._shown()
            sound = next((t for t in self.tracks if t.get("type") == "audio" and t["id"] == self.track), None)
            return (self.path, which(subs), sound, subs) if subs and sound and not sound.get("external") else None

    def line_up(self, path, heard, over=False):
        """What we heard about that file: {"subs", "shift"}, or None to forget it. over: also if you moved them yourself. True: something moved."""
        with self._choice:
            was = self.delay()
            self.heard.pop(path, None)
            if heard:
                self.heard[path] = heard
            if path != self.path:
                return False
            if over:
                self._keep(shift=None)
            self.put("sub-delay", self.delay())
            return self.delay() != was

    def show(self, pick):
        """These subtitles with what's on now, because you say so: a file, or the number of what's inside it. None: the best there are again.
        False if it's no good. Opens the file, so not on the GTK thread."""
        path, tracks = self.path, self.tracks
        if isinstance(pick, str):
            tracks = self._load(tracks, [pick])
            if not any(t.get("external-filename") == pick for t in tracks):
                return False
        with self._choice:
            if path != self.path:  # the next one started
                return False
            self.tracks = tracks
            self._keep(pick=pick)
            self._pick_subs()
            self._show_subs()
        return True

    def look_again(self, file):
        """There's a new subtitle file for what's on now, or other words in one it had. True: it shows subtitles. Not on the GTK thread."""
        path = self.path
        old = next((t["id"] for t in self.tracks if t.get("external-filename") == file), None)
        if old is not None:
            self.m.mpv_command(self.h, (C.c_char_p * 3)(b"sub-remove", str(old).encode(), None))
        near = nearby(path)
        tracks = self._load(self._tracks(), [*near, file])
        with self._choice:
            if path != self.path:  # the next one started
                return False
            self.tracks, self.near = tracks, near
            self._pick_subs()
            self._show_subs()
            return self.sub is not None

    def shift(self, secs):
        """What's on now has them too early (more than 0) or too late."""
        with self._choice:
            self._keep(shift=secs)
            self.put("sub-delay", secs)

    def _keep(self, **what):
        if not self.path:
            return
        moved = bool(self.heard.get(self.path, {}).get("shift"))  # (then 0 is a choice too)
        now = {k: v for k, v in {**self.own.get(self.path, {}), **what}.items() if v or k == "shift" and v == 0 and moved}
        self.own.pop(self.path, None)
        if now:
            self.own[self.path] = now  # (the newest at the end)

    def size(self, width, height):
        """From the next picture on. The one that's on comes again, so also if it's a still."""
        with self._lock:
            self._want = width, height
        self._due.set()

    def hear(self, track):
        """This track of what's on now, because you say so. Returns its file."""
        with self._choice:
            self.mine[self.path], self.track, self.foreign = track, track, False
            self.put("aid", track)
            self._show_subs()
            return self.path

    def take(self, into):
        """The newest picture, into a buffer of ours. False: it still has another size."""
        with self._lock:
            if len(into) != len(self._done):
                return False
            into[:] = self._done
            return True

    def do(self, *words):
        if not self.closed:
            self.m.mpv_command_async(self.h, 0, (C.c_char_p * (len(words) + 1))(*[str(w).encode(errors="surrogateescape") for w in words], None))

    def put(self, name, value):
        if not self.closed:
            self.m.mpv_set_property_async(self.h, 0, name.encode(), STRING, C.byref(C.c_char_p(str(value).encode())))

    def play(self, path, at=0.0, secs=None):
        """at: how far in, 0 to 1. That's as exact as the video has whole pictures, so up to ten seconds early. secs: or exactly there. Returns its number, for told()."""
        self.put("start", f"{secs:.3f}" if secs is not None else f"{at * 100:.3f}%" if at > 0 else "none")
        self.put("pause", "no")
        self.put("aid", "auto")  # (or it looks for the number the last one had)
        self.asked += 1
        self.at = self.long = 0.0
        self.do("loadfile", path)
        return self.asked

    def seek(self, secs, rough=False):
        """Go to that second of what's on. rough: the nearest picture it can show at once, for while you wind."""
        self.do("seek", f"{max(0.0, secs):.3f}", "absolute+keyframes" if rough else "absolute+exact")

    def close(self, wait=5):
        """Takes a moment: not on the GTK thread. In this order, or mpv takes us down with it."""
        if self.closed:
            return
        self.do("stop")      # quiet, whatever happens next
        self.closed = True
        self._due.set()
        self.m.mpv_wakeup(self.h)
        for t in self._threads:
            if t is not threading.current_thread():
                t.join(wait)
        if any(t.is_alive() for t in self._threads):
            return print("tv: mpv is stuck, so we leave it")
        self.m.mpv_render_context_free(self.r)
        self.m.mpv_terminate_destroy(self.h)
