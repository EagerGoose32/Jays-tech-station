"""Which apps are busy and which hold the memory. Programs are gathered under the app that started them, so a browser's
forty helpers count as one. Memory is each program's own (what it shares with others isn't counted forty times over).
Reads /proc only. No GTK in here."""
import os
import re

import sysutil as su

PROC = "/proc"
PAGE = os.sysconf("SC_PAGE_SIZE")
# What starts your apps but isn't one: an app is whatever sits right below one of these.
STARTERS = {"systemd", "init", "kthreadd", "cinnamon", "cinnamon-sessio", "cinnamon-launch", "gnome-shell", "gnome-session-b", "plasmashell",
            "xfce4-session", "xfce4-panel", "mate-session", "mate-panel", "bash", "zsh", "fish", "sh", "dash", "login", "sshd", "lightdm",
            "dbus-daemon", "sudo", "su", "gnome-terminal-", "gnome-terminal", "konsole", "tmux: server", "reaper", "csd-media-keys", "nemo-desktop"}
# Wrappers with names nobody knows: use the name of the biggest program inside instead.
WRAPPERS = {"bwrap", "srt-bwrap", "pv-bwrap", "pressure-vessel", "pv-adverb", "flatpak", "python3", "python", "java", "node", "env", "xdg-dbus-proxy",
            "wine64-preloade", "wine-preloader", "wineserver", "electron", "AppRun", "snap", "gamemoderun", "steam-runtime-l"}
NICE = {"firefox-bin": "Firefox", "firefox": "Firefox", "chrome": "Chrome", "chromium": "Chromium", "brave": "Brave", "code": "VS Code",
        "Discord": "Discord", "discord": "Discord", "steam": "Steam", "steamwebhelper": "Steam", "spotify": "Spotify", "kodi.bin": "Kodi",
        "kodi-x11": "Kodi", "obs": "OBS", "soffice.bin": "LibreOffice", "thunderbird-bin": "Thunderbird", "thunderbird": "Thunderbird",
        "cinnamon": "Cinnamon (the desktop)", "Xorg": "Xorg (the screen)", "nemo": "Files (Nemo)", "studio": "Android Studio"}


def programs():
    """{pid: (name, parent, processor ticks, own memory in bytes)}"""
    out = {}
    if su.FAKE and PROC == "/proc":
        return out
    try:
        pids = [d for d in os.listdir(PROC) if d.isdigit()]
    except OSError:
        return out
    for pid in pids:
        try:
            with open(f"{PROC}/{pid}/stat", encoding="utf-8", errors="replace") as f:
                stat = f.read()
            with open(f"{PROC}/{pid}/statm") as f:
                pages = f.read().split()
            name, rest = stat[stat.index("(") + 1:stat.rindex(")")], stat[stat.rindex(")") + 2:].split()
            out[int(pid)] = (name, int(rest[1]), int(rest[11]) + int(rest[12]), max(0, int(pages[1]) - int(pages[2])) * PAGE)
        except (OSError, ValueError, IndexError):
            continue  # it closed while we were looking
    return out


def head(pid, progs):
    """The app a program belongs to: go up until the next one up is only a starter."""
    seen = set()
    while pid not in seen:
        seen.add(pid)
        up = progs[pid][1]
        if up not in progs or up <= 2 or progs[up][0] in STARTERS:
            return pid
        pid = up
    return pid


def gather(progs):
    """{pid of the app: [its programs' pids]}, leaving out Linux's own threads."""
    groups = {}
    for pid, (_n, up, _c, mem) in progs.items():
        if pid == 2 or (up == 2 and not mem):
            continue
        groups.setdefault(head(pid, progs), []).append(pid)
    return groups


def name_of(app, pids, progs):
    raw = progs[app][0]
    if raw in WRAPPERS or raw.startswith("pressure-vessel"):
        named = [p for p in pids if progs[p][0] not in WRAPPERS] or pids
        raw = progs[max(named, key=lambda p: progs[p][3])][0]
    return NICE.get(raw, re.sub(r"\.(exe|bin)$", "", raw))


class Meter:
    """take() twice and it can say who was busy in between."""

    def __init__(self):
        self.before, self.total = {}, None

    def take(self, total_ticks):
        """{app: [percent of the whole processor, bytes]}. total_ticks: every core's time so far (/proc/stat)."""
        progs, out = programs(), {}
        span = (total_ticks - self.total) if self.total is not None and total_ticks else 0
        for app, pids in gather(progs).items():
            busy = sum(max(0, progs[p][2] - self.before[p]) for p in pids if p in self.before)
            row = out.setdefault(name_of(app, pids, progs), [0.0, 0])
            row[0] += 100 * busy / span if span > 0 else 0
            row[1] += sum(progs[p][3] for p in pids)
        self.before, self.total = {p: v[2] for p, v in progs.items()}, total_ticks
        return out


def top(apps, by, n=5, least=0.0):
    """[(name, value)] of the biggest. by: 0 processor, 1 memory."""
    rows = sorted(((k, v[by]) for k, v in apps.items() if v[by] > least), key=lambda r: -r[1])
    return rows[:n]


# ------------------------------------------------------------------ memory: who keeps growing, and is it nearly full?
GROWN = 500 * 2**20     # at least this much more…
TIMES = 1.5             # …and at least this many times bigger…
OVER = 30 * 60          # …over at least this long


def growing(track):
    """track: [(when, {app: bytes})], oldest first. Apps that have climbed steadily and are still up there:
    [(name, first bytes, last bytes, seconds)], biggest climb first. Going up and down doesn't count."""
    out = []
    if not track:
        return out
    for name in track[-1][1]:
        pts = []
        for when, apps in reversed(track):  # back to when it was opened
            if name not in apps:
                break
            pts.append((when, apps[name]))
        pts.reverse()
        if len(pts) < 6 or pts[-1][0] - pts[0][0] < OVER:
            continue
        third = len(pts) // 3
        parts = [sorted(v for _t, v in pts[i * third:(i + 1) * third if i < 2 else None]) for i in range(3)]
        a, b, c = (p[len(p) // 2] for p in parts)
        first, last = pts[0][1], pts[-1][1]
        if a * 1.05 < b and b * 1.05 < c and last >= c * 0.9 and last - first >= GROWN and last >= first * TIMES:
            out.append((name, first, last, pts[-1][0] - pts[0][0]))
    return sorted(out, key=lambda g: g[1] - g[2])


def nearly_full(recent, swap_left):
    """recent: [(when, percent of memory in use)] of the last minute or two. swap_left: percent of swap still free (0 with
    none). True when apps are about to be closed for lack of memory: already full, or filling so fast it soon will be."""
    if not recent or swap_left > 40:
        return False
    when, now = recent[-1]
    if now >= 94:
        return True
    old = [p for p in recent if when - p[0] >= 30]
    if now < 80 or not old:
        return False
    speed = (now - old[-1][1]) / (when - old[-1][0])
    return speed > 0 and (98 - now) / speed < 90
