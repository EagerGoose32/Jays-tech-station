"""Desktop controls: the pad as a mouse and keyboard, without AntiMicroX.

Uses XTest, the part of X11 (what draws your desktop) that lets a program press keys and move
the mouse. Cursor math is copied from AntiMicroX so the same speed number feels the same.
"""
import collections, ctypes, math, os, threading, time
import amx
import hubcore as core

DEAD, FULL = 8000 / 32767, 32000 / 32767     # stick: ignore below this / flat out from here
SCROLL_DEAD = 10000 / 32767
SNAP = math.sin(math.radians(12.5))          # this close to straight counts as straight
TICK = 0.008
SETTLE = 3.0                                 # seconds Tech Station gets to pick up a pad that just came (back)


def curve(d):
    """AntiMicroX's "Enhanced Precision": slow in the middle, quick at the edge."""
    d = max(0.0, min(1.0, d))
    return d * 0.37 if d <= 0.4 else d - 0.252 if d <= 0.75 else d * 2.008 - 1.008


def stick(x, y):
    """Raw 0-255 stick bytes -> -1..1"""
    return tuple(max(-1.0, min(1.0, (v - 128) / 127)) for v in (x, y))


def cursor(x, y, speed):
    """Stick position -> pixels per second, (across, down)."""
    dist = math.hypot(x, y)
    if dist <= DEAD:
        return 0.0, 0.0
    out = []
    for v in (x, y):
        part = abs(v) / dist                 # how much of the push goes this way
        dead = max(DEAD * part, dist * SNAP)
        out.append(math.copysign(curve((abs(v) - dead) / (FULL - dead)) * speed * 20, v) if abs(v) > dead else 0.0)
    return tuple(out)


def scroll(x, y):
    """Stick position -> X mouse button that means scrolling that way (4 up, 5 down, 6 left, 7 right)."""
    if math.hypot(x, y) <= SCROLL_DEAD:
        return None
    if abs(y) >= abs(x):
        return 4 if y < 0 else 5
    return 6 if x < 0 else 7


class Screen:
    """Our line to the X server."""
    def __init__(self, env):
        self.x, self.t = ctypes.CDLL("libX11.so.6"), ctypes.CDLL("libXtst.so.6")
        x, t, ptr, num, wide = self.x, self.t, ctypes.c_void_p, ctypes.c_int, ctypes.c_ulong
        x.XOpenDisplay.argtypes, x.XOpenDisplay.restype = [ctypes.c_char_p], ptr
        x.XStringToKeysym.argtypes, x.XStringToKeysym.restype = [ctypes.c_char_p], wide
        x.XKeysymToKeycode.argtypes, x.XKeysymToKeycode.restype = [ptr, wide], ctypes.c_ubyte
        x.XkbKeycodeToKeysym.argtypes, x.XkbKeycodeToKeysym.restype = [ptr, ctypes.c_ubyte, num, num], wide
        x.XFlush.argtypes = [ptr]
        t.XTestFakeKeyEvent.argtypes = t.XTestFakeButtonEvent.argtypes = [ptr, ctypes.c_uint, num, wide]
        t.XTestFakeRelativeMotionEvent.argtypes = [ptr, num, num, wide]
        # by default one odd key would make X kill the whole program, so shrug errors off
        x.XDefaultRootWindow.argtypes, x.XDefaultRootWindow.restype = [ptr], wide
        x.XInternAtom.argtypes, x.XInternAtom.restype = [ptr, ctypes.c_char_p, num], wide
        x.XGetWindowProperty.argtypes = [ptr, wide, wide, ctypes.c_long, ctypes.c_long, num, wide] + [ptr] * 5
        x.XGetInputFocus.argtypes, x.XFree.argtypes = [ptr, ptr, ptr], [ptr]
        self.shrug = ctypes.CFUNCTYPE(num, ptr, ptr)(lambda *_: 0)
        x.XSetErrorHandler.argtypes = [ptr]
        x.XSetErrorHandler(ctypes.cast(self.shrug, ptr))
        if env.get("XAUTHORITY"):
            os.environ["XAUTHORITY"] = env["XAUTHORITY"]
        self.d = x.XOpenDisplay(env.get("DISPLAY", ":0").encode())
        if not self.d:
            raise OSError("no desktop to control yet")
        self.active_atom = x.XInternAtom(self.d, b"_NET_ACTIVE_WINDOW", 0)

    def button(self, n, down):
        self.t.XTestFakeButtonEvent(self.d, n, int(down), 0)

    def key(self, code, down):
        self.t.XTestFakeKeyEvent(self.d, code, int(down), 0)

    def move(self, dx, dy):
        self.t.XTestFakeRelativeMotionEvent(self.d, dx, dy, 0)

    def flush(self):
        self.x.XFlush(self.d)

    def prop(self, win, atom):
        """Read one property of a window: a number for window ids, bytes for text."""
        kind, size, count, rest = ctypes.c_ulong(), ctypes.c_int(), ctypes.c_ulong(), ctypes.c_ulong()
        data = ctypes.c_void_p()
        bad = self.x.XGetWindowProperty(self.d, win, atom, 0, 256, 0, 0, *(ctypes.byref(v) for v in (kind, size, count, rest, data)))
        if bad or not data.value:
            return None
        try:
            if size.value == 32:
                return ctypes.cast(data, ctypes.POINTER(ctypes.c_ulong))[0] if count.value else None
            return ctypes.string_at(data, count.value)
        finally:
            self.x.XFree(data)

    def front(self):
        """Names of the program whose window is in front, lowercase."""
        win = self.prop(self.x.XDefaultRootWindow(self.d), self.active_atom)
        if not win:                              # no window manager, e.g. logged straight into Kodi
            got, how = ctypes.c_ulong(), ctypes.c_int()
            self.x.XGetInputFocus(self.d, ctypes.byref(got), ctypes.byref(how))
            win = got.value
        name = self.prop(win, 67) if win > 1 else None      # 67 = WM_CLASS
        return (name or b"").decode(errors="replace").lower().split("\0")

    def codes(self, combo):
        """"ctrl+shift+t" -> the physical keys to press, in order. None if it isn't a key."""
        out = []
        for name in combo.split("+"):
            name = name.strip()
            name = {"ctrl": "Control_L", "shift": "Shift_L", "alt": "Alt_L", "super": "Super_L"}.get(name.lower(), name)
            sym = self.x.XStringToKeysym(name.encode())
            code = self.x.XKeysymToKeycode(self.d, sym) if sym else 0
            if not code:
                return None
            if self.x.XkbKeycodeToKeysym(self.d, code, 0, 0) != sym == self.x.XkbKeycodeToKeysym(self.d, code, 0, 1):
                out.append(self.x.XKeysymToKeycode(self.d, self.x.XStringToKeysym(b"Shift_L")))
            out.append(code)
        return out


def reads_pad(front, kodi=True, settling=False):
    """Which program in front (its window names) uses the pad by itself. Tech Station leaves a note with its process number
    while it does, so with controller support off there, the mouse keeps working. settling: the pad just came (back), so that
    note may still be on its way. Without the wait, ✕ in Tech Station would be a real Enter for a moment."""
    if kodi and "kodi" in front:
        return "Kodi"
    if any(n.startswith("techstation") for n in front):
        try:
            with open(os.path.join(core.RUNTIME, "jays-tech-station-pad")) as f:
                if os.path.exists(f"/proc/{int(f.read())}"):
                    return "Tech Station"
        except (OSError, ValueError):
            pass
        if settling:
            return "Tech Station"
    return ""


class Desk(threading.Thread):
    def __init__(self, eng, env):
        super().__init__(daemon=True)
        self.eng, self.env = eng, env
        self.lock, self.wake = threading.RLock(), threading.Event()
        self.screen, self.tried = None, -99.0
        self.changes = collections.deque()   # every button change, so quick taps aren't missed
        self.axes, self.was = None, frozenset()
        self.down = {}                       # pad button -> what we're holding down for it
        self.override = None                 # on/off set from the pad, until it reconnects
        self.amx_open, self.amx_at = False, -99.0
        self.aside, self.front_at = "", -99.0        # a window in front that reads the pad itself: "Kodi" or "Tech Station"
        self.met, self.settle = None, 0.0    # the pad we last saw, and until when it counts as only just connected
        self.left = [0.0, 0.0]               # leftover fractions of a pixel
        self.wheel, self.wheel_at = None, 0

    # ----- called by the engine -----
    def feed(self, held):
        self.changes.append(held)
        self.wake.set()

    def sticks(self, axes):
        self.axes = axes
        if not self.wake.is_set() and axes and any(abs(v - 128) > 28 for v in axes):
            self.wake.set()

    def switch(self, mode):
        self.override = not self.wanted() if mode == "toggle" else mode == "on"
        self.wake.set()
        return "Desktop controls " + ("on" if self.override else "off")

    def wanted(self):
        return self.eng.cfg["desk"]["on"] if self.override is None else self.override

    def state(self):
        """One line for the app's Desktop tab."""
        if not self.wanted():
            return "Off"
        if self.eng.cfg["paused"]:
            return "Paused with everything else"
        if not self.eng.pad:
            return "Waiting for the controller"
        if self.amx_open:
            return "Standing aside while AntiMicroX is open, so nothing happens twice"
        if self.aside:
            return f"Standing aside while {self.aside} is in front, it reads the pad itself"
        return "Working" if self.screen else "Can't reach your desktop yet"

    def active(self):
        return bool(self.wanted() and not self.eng.cfg["paused"] and self.eng.pad and self.screen and not self.amx_open and not self.aside)

    # ----- pressing things -----
    def claimed(self, held):
        """Your own keybinds beat the desktop controls."""
        return any(set(r["trigger"].get("buttons", [])) == held
                   and (r["trigger"].get("mode") != "hold" or len(held) > 1) for r in self.eng.rules("button"))

    def press(self, b, held):
        do = self.eng.cfg["desk"]["hold" if "ps" in held else "map"].get(b, "")
        kind, _, what = do.partition(":")
        got = []
        if kind == "mouse":
            got = [("button", int(what))]
        elif kind == "key":
            codes = self.screen.codes(what)
            if not codes:
                return self.eng.note(f"There's no key called “{what}”")
            got = [("key", c) for c in codes]
        elif do == "osk":
            threading.Thread(target=self.eng.spawn, args=(["bash", "-c", core.OSK],), daemon=True).start()
        for how, n in got:
            getattr(self.screen, how)(n, True)
        if got:
            self.down[b] = got

    def release(self, b):
        mine = self.down.pop(b, [])
        for how, n in reversed(mine):
            if not any((how, n) in other for other in self.down.values()):     # another button still holds it
                getattr(self.screen, how)(n, False)

    def let_go(self):
        """Nothing may stay stuck down: not when the pad dies, not when the hub quits."""
        with self.lock:
            if self.screen and self.down:
                for b in list(self.down):
                    self.release(b)
                self.screen.flush()

    # ----- the loop -----
    def run(self):
        last = time.monotonic()
        while True:
            busy = False
            try:
                with self.lock:
                    now = time.monotonic()
                    self.look_around(now)
                    busy = self.step(now, min(0.05, now - last))
                    last = now
            except Exception as e:
                self.eng.note(f"Desktop controls tripped: {e}")
                time.sleep(1)
            if busy:
                time.sleep(TICK)
            else:
                self.wake.wait(0.5)
                last = time.monotonic()
            self.wake.clear()

    def look_around(self, now):
        pad = self.eng.pad
        if pad is not self.met:                  # came, went, or dropped out and is back already
            self.met, self.settle, self.front_at = pad, now + SETTLE, -99.0
        if not pad:
            return
        if now - self.amx_at > 1:
            self.amx_at, self.amx_open = now, bool(amx.pids())
        if not self.screen and self.wanted() and now - self.tried > 3:
            self.tried = now
            try:
                self.screen = Screen(self.env())
            except OSError as e:
                self.eng.note(f"Desktop controls: {e}")
        if self.screen and now - self.front_at > 0.1:
            was, self.front_at = self.aside, now
            self.aside = reads_pad(self.screen.front(), self.eng.cfg["desk"]["kodi_aside"], now < self.settle)
            if self.aside != was and self.wanted():
                self.eng.note(f"{self.aside} is in front, desktop controls stand aside" if self.aside else "Desktop controls are back")

    def step(self, now, dt):
        on = self.active()
        if not on:
            self.let_go()
        while self.changes:
            held = self.changes.popleft()
            before, self.was = self.was, held
            if not self.screen:
                continue
            for b in before - held:
                self.release(b)
            if on and not self.eng.recording and not self.claimed(held):
                for b in held - before:
                    self.press(b, held)
            self.screen.flush()
        if not on or not self.axes:
            self.left, self.wheel = [0.0, 0.0], None
            return False
        cfg, axes = self.eng.cfg["desk"], self.axes
        speed = cursor(*stick(*axes[:2]), cfg["mouse"])
        if any(speed):
            go = []
            for i in (0, 1):
                self.left[i] += speed[i] * dt
                go.append(int(self.left[i]))
                self.left[i] -= go[i]
            if any(go):
                self.screen.move(*go)
        else:
            self.left = [0.0, 0.0]
        way = scroll(*stick(*axes[2:]))
        if way and (way != self.wheel or now >= self.wheel_at):
            self.screen.button(way, True)
            self.screen.button(way, False)
            self.wheel_at = now + 1 / cfg["scroll"]
        self.wheel = way
        self.screen.flush()
        return bool(any(speed) or way)
