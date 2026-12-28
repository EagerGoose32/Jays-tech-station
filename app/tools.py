"""Every program from outside that Tech Station uses or can manage for you: the list behind Settings → Tools.

Two lists. CATALOG has what Tech Station itself uses, and the well-known security tools. KALI (kali.json) has tools from Kali Linux,
by kind: what your own software sources carry can be installed, for the rest there's the maker's site. Kali's own software
source is never added: mixing it into Mint or Ubuntu breaks them sooner or later.

It's all dual-use gear you point at your own network or your own data: scanners, analyzers, password-hash auditors. Things whose job
is to deceive or break into other people (phishing kits, backdoors, exploit frameworks, login guessers, keystroke injectors, jammers)
aren't offered here on purpose. kali.json knows some as "Left out": if one is on this PC already it shows up, and can be updated and removed,
but nothing here installs it.

A new tool: a line in CATALOG or kali.json, and its package in TOOL_PKGS in root/jays-tech-station-helper (a test compares them).

No GTK here. Asking takes a moment, so not on the GTK thread: scan() looks at this PC, look_online() for newer versions."""
import importlib.metadata
import json
import os
import re
import shlex
import shutil
import sys
import time
import urllib.parse
import urllib.request

import privacy
import sysutil as su

HERE = os.path.dirname(os.path.abspath(__file__))
VENTOY = "/opt/ventoy"
GROUPS = [("station", "Tech Station itself"), ("drives", "Drives, backups & repair"), ("net", "Wi-Fi & network"),
          ("media", "Movies, TV, sound & capture"), ("devices", "Phone, mouse, keyboard & power"), ("security", "Security tools"),
          ("kali", "Kali tools you have"), ("addons", "For your add-ons"), ("apps", "Apps it works together with")]


def T(tid, name, group, what, *pkgs, need=False, **kw):
    """pkgs: all of these have to be there. "a|b" is one that goes by two names. need: the installer gets it, and something is broken
    without it. Extra: flatpak (its Flathub id), bins (its commands, if they're not called like the package), gui (the one with a window),
    cli (opens in a terminal), when (only show it if…), page (where to set it up instead of just installing), warn (say this first),
    cat (its kind, if it belongs between Kali's tools too)."""
    return {"id": tid, "name": name, "group": group, "what": what, "pkgs": pkgs, "need": need, "flatpak": "", "bins": (), "gui": "",
            "cli": "", "when": "", "page": "", "warn": "", "kind": "apt", "out": False, "cat": "", **kw}


CATALOG = [
    T("gtk", "GTK for Python", "station", "Draws every window of Tech Station", "python3-gi", "gir1.2-gtk-3.0", "python3-gi-cairo", need=True),
    T("psutil", "psutil", "station", "Memory, processor and which app uses what, on Health", "python3-psutil", need=True),
    T("xapp", "XApp", "station", "The icon in the tray", "gir1.2-xapp-1.0", need=True),
    T("pkexec", "pkexec", "station", "The password window for anything that needs an administrator", "pkexec|policykit-1", need=True),
    T("x11", "Screen tools", "station", "Resolution, screen layout and the Scroll Lock light (xrandr, xset, xprop, setxkbmap)",
      "x11-xserver-utils", "x11-utils", "x11-xkb-utils", need=True, bins=("xrandr",)),
    T("fetch", "Git and curl", "station", "Fetch new versions of Tech Station and Ventoy", "git", "curl"),
    T("flatpak", "Flatpak", "station", "Installs apps from Flathub, like OpenRGB", "flatpak"),

    T("smart", "smartmontools", "drives", "Reads how healthy your drives are", "smartmontools", need=True, bins=("smartctl",)),
    T("f3", "F3", "drives", "Finds out if a USB stick lies about its size", "f3", need=True, bins=("f3probe",)),
    T("ddrescue", "GNU ddrescue", "drives", "Copies what's left on a dying drive", "gddrescue", need=True, bins=("ddrescue",)),
    T("ventoy", "Ventoy", "drives", "Makes USB sticks that start any ISO you copy on", need=True, kind="ventoy"),
    T("parted", "parted", "drives", "Makes partitions when you format a stick", "parted", need=True),
    T("exfat", "exFAT tools", "drives", "Format sticks that Windows, Macs and TVs can read", "exfatprogs", need=True, bins=("mkfs.exfat",)),
    T("ntfs", "NTFS tools", "drives", "Read and format Windows drives", "ntfs-3g", need=True, bins=("mkfs.ntfs",)),
    T("udisks", "UDisks", "drives", "Mounts and ejects drives without a password", "udisks2", bins=("udisksctl",)),
    T("rsync", "rsync", "drives", "Does the copying for your backups", "rsync", need=True),
    T("timeshift", "Timeshift", "drives", "System snapshots, on the Backups page", "timeshift", gui="timeshift-launcher"),
    T("efi", "efibootmgr", "drives", "Restart into Windows once", "efibootmgr", need=True),
    T("hivex", "hivex", "drives", "Switches Windows' Safe Mode on and off from here", "python3-hivex", need=True),

    T("nm", "NetworkManager", "net", "Wi-Fi, hotspot and VPN connections", "network-manager", need=True, bins=("nmcli",),
      warn="Your connection can drop for a few seconds."),
    T("iw", "iw", "net", "Details about Wi-Fi, the hotspot, and scanning", "iw", need=True),
    T("bluez", "BlueZ", "net", "Everything Bluetooth", "bluez", bins=("bluetoothctl",), warn="Bluetooth can drop for a few seconds."),
    T("ieee", "Maker list", "net", "Says who made a device, from its address", "ieee-data", need=True),
    T("fping", "fping", "net", "Quickly finds who's on your network", "fping", need=True),
    T("qrencode", "qrencode", "net", "The QR code for your hotspot", "qrencode", need=True),
    T("ufw", "ufw", "net", "The firewall behind Network safety", "ufw"),

    T("kodi", "Kodi", "media", "Your movies, shows and TV channels", "kodi", need=True, flatpak="tv.kodi.Kodi", gui="kodi",
      warn="Close Kodi first, if it's open."),
    T("libmpv", "libmpv", "media", "Plays the picture on the TV tab", "libmpv2|libmpv1", need=True),
    T("mpv", "mpv", "media", "Shows what your capture card sees", "mpv", need=True),
    T("ffmpeg", "FFmpeg", "media", "Recording, lining subtitles up, and putting them inside a video", "ffmpeg", need=True),
    T("xvfb", "Hidden screen", "media", "Where Kodi updates its library without you seeing it", "xvfb", "xauth", need=True, bins=("Xvfb",)),
    T("v4l", "Video4Linux tools", "media", "Settings of capture cards and webcams", "v4l-utils", need=True, bins=("v4l2-ctl",)),
    T("pactl", "Sound tools", "media", "Volume, and where the sound goes (pactl, paplay)", "pulseaudio-utils", bins=("pactl",)),
    T("pipewire", "PipeWire tools", "media", "The sample rate of USB headphones and DACs (pw-metadata)", "pipewire-bin", bins=("pw-metadata",)),

    T("adb", "ADB", "devices", "Talks to your phone, watch and VR headset", "adb", need=True),
    T("scrcpy", "scrcpy", "devices", "Your phone's or headset's screen on this one", "scrcpy", need=True),
    T("xdotool", "xdotool", "devices", "Shortcuts that type text for you", "xdotool", need=True),
    T("openrgb", "OpenRGB", "devices", "Lights in keyboards and more", "openrgb", flatpak="org.openrgb.OpenRGB", gui="openrgb"),
    T("ppd", "Power profiles", "devices", "Power saver, balanced and performance", "power-profiles-daemon", bins=("powerprofilesctl",)),
    T("nvset", "NVIDIA settings", "devices", "Color and tearing options on the Graphics page", "nvidia-settings", gui="nvidia-settings", when="nvidia"),
    T("zram", "zram", "devices", "Squeezes memory instead of filling your drive", "systemd-zram-generator|zram-tools", page="health"),
    T("earlyoom", "earlyoom", "devices", "Closes the worst app before the PC freezes", "earlyoom", page="health"),

    T("nmap", "Nmap", "security", "Scan a network for open ports and services", "nmap", cli="nmap", cat="Network"),
    T("zenmap", "Zenmap", "security", "Nmap with a window", "zenmap", gui="zenmap", cat="Network"),
    T("wireshark", "Wireshark", "security", "Capture and dissect network traffic in depth", "wireshark", gui="wireshark", cat="Network"),
    T("tcpdump", "tcpdump", "security", "Capture packets from the command line. The Packet sniffer saves its captures with it", "tcpdump", need=True, cli="tcpdump", cat="Network"),
    T("aircrack", "Aircrack-ng", "security", "Monitor-mode Wi-Fi capture and WPA handshake auditing", "aircrack-ng", cli="aircrack-ng", cat="Wi-Fi & Bluetooth"),
    T("john", "John the Ripper", "security", "Audit password-hash strength / recover your own hashes", "john", cli="john", cat="Passwords"),
    T("johnny", "Johnny", "security", "John the Ripper with a window", "johnny", gui="johnny", cat="Passwords"),
    T("hashcat", "Hashcat", "security", "GPU-accelerated password-hash auditing / recovery", "hashcat", cli="hashcat", cat="Passwords"),
    T("gnupg", "GnuPG", "security", "The engine behind the Encryption page, and what locks your wallets", "gnupg", cli="gpg", bins=("gpg", "gpg2")),
    T("bip", "bip_utils", "security", "The key math behind the Wallet page", kind="pip", need=True, pip="bip-utils"),

    T("notify", "Notifications", "addons", "Pop-ups from Wi-Fi Hub, DS4 Hub and Phone Keys (notify-send)", "libnotify-bin", bins=("notify-send",),
      when="wifi-hub ds4-hub phone-keys", need=True),
    T("ds4sound", "Controller sounds", "addons", "Turn sounds into something a DualShock 4 can play (sox, sbcenc, aplay)", "sox", "sbc-tools", "alsa-utils",
      when="ds4-hub", need=True, bins=("sox",)),
    T("espeak", "eSpeak NG", "addons", "The voice in your controller", "espeak-ng", when="ds4-hub", need=True),
    T("gcc", "GCC", "addons", "Builds DS4 Hub's sound engine when you install it", "gcc", "libc6-dev", when="ds4-hub", need=True),
    T("evdev", "Virtual keyboard", "addons", "Lets your phone type and point (evdev and D-Bus for Python)", "python3-evdev", "python3-dbus", when="phone-keys", need=True),

    T("easyeffects", "Easy Effects", "apps", "Equalizer. The Audio page switches its presets", "easyeffects", flatpak="com.github.wwmm.easyeffects", gui="easyeffects"),
    T("jamesdsp", "JamesDSP", "apps", "Equalizer. The Audio page switches its presets", "jamesdsp", flatpak="me.timschneeberger.jdsp4linux", gui="jamesdsp"),
    T("fooyin", "Fooyin", "apps", "Music player. Tech Station knows its play modes", "fooyin", flatpak="org.fooyin.fooyin", gui="fooyin"),
    T("qflipper", "qFlipper", "apps", "The Flipper Zero's own program", "qflipper", gui="qFlipper", bins=("qFlipper",), page="flipper"),
    T("claude", "Claude Code", "apps", "Answers on the Ask tab. It keeps itself up to date", kind="claude", page="ask"),
]


def _kali():
    try:
        with open(os.path.join(HERE, "kali.json"), encoding="utf-8") as f:
            rows = json.load(f)
    except (OSError, ValueError) as e:
        print("kali tools:", e)
        return []
    mine = {p for t in CATALOG for one in t["pkgs"] for p in one.split("|")}
    return [T("kali:" + pkg, name, "kali", what, pkg, cat=cat, out=cat == "Left out", home=home, kali=page, cli=CALLED.get(pkg, pkg), bins=(CALLED.get(pkg, pkg),))
            for pkg, name, cat, what, home, page in rows if pkg not in mine]


# what you type to start them, if that's not the package's name. "": nothing to start
CALLED = {
    "afl++": "afl-fuzz", "beef-xss": "", "bulk-extractor": "bulk_extractor", "burpsuite": "BurpSuiteCommunity", "chirp": "chirpw", "clamav": "clamscan",
    "ettercap-graphical": "ettercap", "ewf-tools": "ewfinfo", "exploitdb": "searchsploit", "gdb-peda": "", "gef": "", "ghidra": "ghidraRun",
    "gnuradio": "gnuradio-companion", "gqrx-sdr": "gqrx", "gvm": "gvm-start", "hackrf": "hackrf_info", "hashcat-utils": "", "hydra-gtk": "xhydra", "hcxtools": "hcxpcapngtool",
    "i2c-tools": "i2cdetect", "ipv6toolkit": "scan6", "libimage-exiftool-perl": "exiftool", "libnfc-bin": "nfc-list",
    "maskprocessor": "mp64", "mdbtools": "mdb-ver", "metasploit-framework": "msfconsole", "set": "setoolkit", "impacket-scripts": "", "laudanum": "", "webshells": "", "name-that-hash": "nth", "oletools": "olevba", "osrframework": "osrf", "plaso": "log2timeline.py",
    "princeprocessor": "pp64", "pst-utils": "readpst", "radare2": "r2", "rizin-cutter": "cutter", "rtl-sdr": "rtl_test", "seclists": "",
    "sleuthkit": "fls", "statsprocessor": "sp64", "theharvester": "theHarvester", "ubertooth": "ubertooth-util", "uhd-host": "uhd_find_devices",
    "upx-ucl": "upx", "wordlists": ""}
WINDOWS = {  # these open one themselves
    "armitage", "autopsy", "burpsuite", "bytecode-viewer", "caido", "cherrytree", "chirp", "cutecom", "detect-it-easy", "dirbuster", "edb-debugger",
    "ettercap-graphical", "ghidra", "gnuradio", "gqrx-sdr", "guymager", "hexwalk", "hydra-gtk", "imhex", "inspectrum", "jd-gui", "legion", "maltego",
    "nmapsi4", "ophcrack", "rizin-cutter", "sdrangel", "sqlitebrowser", "stegosuite", "zaproxy"}
KALI = _kali()
ALL = {t["id"]: t for t in CATALOG + KALI}


def packages(t):
    """Every apt name a tool can go by."""
    return [p for one in t["pkgs"] for p in one.split("|")]


# the only packages the root helper installs, whatever the app asks. zram and earlyoom have their own switches on the Health page
INSTALLABLE = sorted({p for t in ALL.values() if t["page"] != "health" and not t["out"] for p in packages(t)} | {"earlyoom", "systemd-zram-generator", "zram-tools"})
# and the only ones it removes: nothing else on this PC or in Tech Station leans on them. The helper checks that again
REMOVABLE = sorted({p for t in ALL.values() if t["out"] or t["group"] in ("kali", "apps") or t["id"] in ("openrgb", "nmap", "zenmap", "wireshark", "aircrack", "john",
                                                                                         "johnny", "hashcat") for p in packages(t)})
UPDATABLE = sorted(p for t in KALI if t["out"] for p in packages(t))  # these it updates if you have them, and never installs


# ------------------------------------------------------------------ what's on this PC
def _english(cmd, timeout):
    return su.run(cmd, timeout=timeout, env={**os.environ, "LC_ALL": "C"})[1]  # we read what it says


def parse_policy(text):
    """`apt-cache policy a b c` → {package: (installed, newest, can it be downloaded?)}. "" is none."""
    out, pkg, have, new, got, at = {}, None, "", "", False, ""

    def keep():
        if pkg:
            out[pkg] = have, new, got
    for line in text.splitlines():
        if m := re.match(r"(\S+):$", line):
            keep()
            pkg, have, new, got, at = m[1], "", "", False, ""
        elif m := re.match(r"  (Installed|Candidate): (.+)$", line):
            v = "" if m[2] == "(none)" else m[2].strip()
            have, new = (v, new) if m[1] == "Installed" else (have, v)
        elif m := re.match(r" (?:\*\*\*|   ) (\S+) -?\d+", line):
            at = m[1]
        elif at and at == new and (m := re.match(r"\s+-?\d+ (\S+)", line)) and not m[1].startswith("/var/lib/dpkg"):
            got = True
    keep()
    return out


def flatpaks():
    """{id: (version, "user" or "system", where it's from)}"""
    out = {}
    for line in _english(["flatpak", "list", "--app", "--columns=application,version,installation,origin"], 20).splitlines():
        part = [p.strip() for p in line.split("\t")] + ["", "", ""]
        if part[0]:
            out[part[0]] = part[1], "user" if part[2] == "user" else "system", part[3] or "flathub"
    return out


def find(name):
    """A command, also where an app started from the menu doesn't look."""
    if su.FAKE or not name:
        return None
    more = ["/usr/sbin", "/sbin", "/snap/bin", *(os.path.join(su.HOME, d) for d in (".local/bin", "go/bin", ".cargo/bin"))]
    return shutil.which(name, path=os.pathsep.join([os.environ.get("PATH", ""), *more]))


def wanted(t):
    """Does it make sense on this PC? (sounds for a controller add-on you don't have don't)"""
    if not t["when"]:
        return True
    if t["when"] == "nvidia":
        return su.exists("/proc/driver/nvidia/version")
    at = {"wifi-hub": "wifi-hub/wifi-hub", "ds4-hub": "ds4-hub/app/hub.py", "phone-keys": "phone-keys/phonekeys.py"}
    return any(os.path.exists(os.path.join(su.HOME, ".local/share", at[a])) for a in t["when"].split())


def look(t, apt, flat, found):
    """How one tool is doing: {have, how, version, new, can, again, part}. how: apt, hand (a .deb or a copy you put there yourself), flatpak,
    pip, ventoy, claude. new: a newer version. can: how to get it, if you don't have it. again: can it be reinstalled? picks: its apt names here"""
    s = {"have": False, "how": "", "version": "", "new": "", "can": "", "again": False, "part": False, "picks": []}
    known = found.get(t["id"], "")
    if t["kind"] == "ventoy":
        v = su.read(VENTOY + "/ventoy/version")
        s.update(have=su.exists(VENTOY + "/Ventoy2Disk.sh"), how="ventoy", version=v, can="ventoy", again=True, new=known if v and newer(known, v) else "")
        return s
    if t["kind"] == "pip":
        try:
            v = importlib.metadata.version(t["pip"])
        except importlib.metadata.PackageNotFoundError:
            v = ""
        s.update(have=bool(v), how="pip", version=v, can="pip", again=True, new=known if v and newer(known, v) else "")
        return s
    if t["kind"] == "claude":
        import claudecode
        path = claudecode.find()
        s.update(have=bool(path), how="claude", version=parse_version(su.run([path, "--version"], timeout=10)[1]) if path else "")
        return s
    picks = []
    for one in t["pkgs"]:
        names = one.split("|")
        picks.append(next((p for p in names if apt.get(p, ("",))[0]), None) or next((p for p in names if apt.get(p, ("", "", 0))[2]), names[0]))
    rows = [apt.get(p, ("", "", False)) for p in picks]
    s["picks"] = picks
    if t["out"]:  # only if it's here already, and then only newer versions of it
        rows = [(have, new if have else "", got and bool(have)) for have, new, got in rows]
    if all(r[0] for r in rows):
        late = [r for r in rows if r[1] and r[1] != r[0]]
        ours = all(r[2] for r in rows)
        s.update(have=True, how="apt" if ours else "hand", version=rows[0][0], new=late[0][1] if late else "", again=ours and not t["out"])
        if not late and not ours and newer(known, rows[0][0]):
            s["new"] = known
        return s
    if t["flatpak"] in flat:
        v, whose, source = flat[t["flatpak"]]
        s.update(have=True, how="flatpak", version=v, new=known, again=True, whose=whose, source=source)
        return s
    s["part"] = any(r[0] for r in rows)
    if any(find(b) for b in t["bins"] or packages(t)) and not s["part"]:
        s.update(have=True, how="hand")
        return s
    if all(r[0] or r[2] for r in rows):
        s["can"] = "apt"
    elif t["flatpak"] and (su.FAKE or find("flatpak")):
        s["can"] = "flatpak"
    return s


def scan():
    """{id: how it's doing} for every tool that makes sense here."""
    some = [t for t in ALL.values() if wanted(t)]
    apt = parse_policy(_english(["apt-cache", "policy", *sorted({p for t in some for p in packages(t)})], 40))
    flat = flatpaks() if su.FAKE or find("flatpak") else {}
    found = checked().get("new") or {}
    return {t["id"]: look(t, apt, flat, found) for t in some}


def summary(states):
    """(how many Tech Station uses and you have, the names it needs and misses, the ids with a newer version)"""
    own = [t for t in CATALOG if t["id"] in states]
    return (sum(states[t["id"]]["have"] for t in own), [t["name"] for t in own if t["need"] and not states[t["id"]]["have"]],
            [i for i, s in states.items() if s["have"] and s["new"]])


# ------------------------------------------------------------------ versions
def parse_version(text):
    """Pull the first version-looking number out of a tool's --version blurb."""
    m = re.search(r"\b(\d+\.\d+(?:\.\d+)?(?:[-\w.]*)?)\b", text or "")
    return m.group(1) if m else ""


def short(v):
    """'7:6.1.1-3ubuntu5' → '6.1.1': the part the makers of the program gave it."""
    m = re.match(r"(?:\d+:)?v?([0-9][0-9A-Za-z.]*)", v or "")
    return m[1] if m else v or ""


def change(old, new):
    """'6.1.1 → 6.1.2'. If only the packaging changed, the whole version, or it looks like nothing did."""
    a, b = short(old), short(new)
    return f"{old} → {new}" if a == b else f"{a or '?'} → {b}"


def newer(new, old):
    """Is `new` a later version than `old`? By the numbers in what the makers call it."""
    def nums(v):
        return [int(n) for n in re.findall(r"\d+", short(v))]
    a, b = nums(new), nums(old)
    n = max(len(a), len(b))
    return bool(a and b) and a + [0] * (n - len(a)) > b + [0] * (n - len(b))


# ------------------------------------------------------------------ newer versions that apt doesn't know about
def checked():
    c = su.conf_get("tools_checked")
    return c if isinstance(c, dict) else {}


def forget(tid):
    """Just installed or updated: what we found before doesn't count any more."""
    c = checked()
    if tid in (c.get("new") or {}):
        su.conf_set("tools_checked", {**c, "new": {k: v for k, v in c["new"].items() if k != tid}})


def _ask(url, most=2_000_000):
    req = urllib.request.Request(url, headers={"User-Agent": "JaysTechStation"})
    with privacy.urlopen(req, "tools", timeout=15) as r:
        return r.geturl(), r.read(most).decode("utf-8", "replace")


def kali_version(page):
    """The version on a tool's page on kali.org. "" if it isn't on there."""
    m = re.search(r"\bversion\s*:\s*v?(\d[\w.+~-]*)", re.sub(r"<[^>]+>", " ", page), re.I)
    return m[1] if m else ""


def look_online(states):
    """Asks for the ones apt can't tell about. Remembers what it found, and returns the names it couldn't check."""
    privacy.check("tools")
    new, bad = {}, []

    def one(tid, fn):
        try:
            v = fn()
            if v:
                new[tid] = v
        except (OSError, ValueError, KeyError, TypeError) as e:
            print("tools:", tid, e)
            bad.append(ALL[tid]["name"])
    if states.get("ventoy", {}).get("have"):  # not GitHub's API: that one stops answering when a VPN shares its address
        one("ventoy", lambda: short(urllib.parse.urlsplit(_ask("https://github.com/ventoy/Ventoy/releases/latest", 1)[0]).path.rsplit("/", 1)[-1]))
    if states.get("bip", {}).get("have"):
        one("bip", lambda: json.loads(_ask("https://pypi.org/pypi/bip-utils/json")[1])["info"]["version"])
    boxed = {ALL[i]["flatpak"]: i for i, s in states.items() if s["how"] == "flatpak"}
    if boxed:
        privacy.note("tools", "Flathub")
        rc, out, _err = su.run(["flatpak", "remote-ls", "--updates", "--app", "--columns=application,version"], timeout=60)
        if rc:
            bad += [ALL[i]["name"] for i in boxed.values()]
        for line in out.splitlines() if rc == 0 else ():
            app, _tab, v = line.partition("\t")
            if app.strip() in boxed:
                new[boxed[app.strip()]] = v.strip() or "newer"
    for i, s in states.items():  # a .deb you got from its maker, like Maltego's
        if s["how"] == "hand" and s["version"] and ALL[i].get("kali"):
            one(i, lambda i=i: kali_version(_ask(f"https://www.kali.org/tools/{ALL[i]['kali']}/")[1]))
    su.conf_set("tools_checked", {"when": int(time.time()), "new": new})
    return bad


# ------------------------------------------------------------------ doing something about it
def step(t, s, do):
    """What to run to "install", "reinstall", "update" or "remove" it: ("helper" | "run" | "terminal", what). None: not from here."""
    how = s["how"] if s["have"] else s["can"]
    if how == "apt":
        if do == "remove":
            return ("helper", ["tool-remove", *s["picks"]]) if removable(t, s) else None
        return "helper", ["tool-install", *s["picks"], *{"reinstall": ["reinstall"], "update": ["upgrade"]}.get(do, [])]
    if how == "flatpak":
        base, mine = ["flatpak"], ["--user"] if s.get("whose") == "user" else []
        yes = ["-y", "--noninteractive"]
        return "run", base + {"install": ["install", *yes, "flathub"], "reinstall": ["install", *mine, *yes, "--reinstall", s.get("source", "flathub")],
                              "update": ["update", *mine, *yes], "remove": ["uninstall", *mine, *yes]}[do] + [t["flatpak"]]
    if how == "pip" and do != "remove":
        more = {"install": [], "reinstall": ["--force-reinstall", "--no-deps"], "update": ["--upgrade"]}[do]
        return "run", [sys.executable, "-m", "pip", "install", "--user", "--break-system-packages", *more, t["pip"]]
    if how == "ventoy" and do != "remove":
        import updates
        src = updates.source()
        return ("terminal", f"cd {shlex.quote(src)} && bash get-ventoy.sh --update") if src else None
    if how == "claude" and do == "update":
        return "terminal", "claude update"
    return None


def removable(t, s):
    if not s["have"] or t["need"]:
        return False
    return s["how"] == "flatpak" or s["how"] == "apt" and all(p in REMOVABLE for p in packages(t))


def all_updates(states):
    """Everything with a newer version that can go in one press: ([(kind, what)], their ids). One password for all of apt's."""
    late = [i for i, s in states.items() if s["have"] and s["new"] and s["how"] in ("apt", "flatpak", "pip")]
    return _together(states, late, "update"), late


def all_missing(states):
    lost = [t["id"] for t in CATALOG if t["need"] and t["id"] in states and not states[t["id"]]["have"] and states[t["id"]]["can"] in ("apt", "flatpak", "pip")]
    return _together(states, lost, "install"), lost


def _together(states, ids, do):
    apt = [i for i in ids if (states[i]["how"] if states[i]["have"] else states[i]["can"]) == "apt"]
    steps = [("helper", ["tool-install", *dict.fromkeys(p for i in apt for p in states[i]["picks"]), *(["upgrade"] if do == "update" else [])])] if apt else []
    return steps + [step(ALL[i], states[i], do) for i in ids if i not in apt]


# ------------------------------------------------------------------ looking through Kali's
OFFERED = [t for t in KALI if not t["out"]] + [t for t in CATALOG if t["cat"]]  # Kali has Nmap and Wireshark too
KINDS = list(dict.fromkeys(t["cat"] for t in OFFERED))


def search(words):
    """Kali tools that have all these words in their name, kind or what they do. The best match first."""
    ws = words.lower().replace("-", "").split()  # wifi is Wi-Fi
    if not ws:
        return []
    out = []
    for t in OFFERED:
        name, rest = (x.lower().replace("-", "") for x in (f"{t['pkgs'][0]} {t['name']}", f"{t['cat']} {t['what']}"))
        if all(w in name or w in rest for w in ws):
            out.append((not name.startswith(ws[0]), not all(w in name for w in ws), name, t))
    return [x[-1] for x in sorted(out, key=lambda x: x[:3])]


def by_kind(states, words=""):
    """[(kind, the ones you have or can install from here, the ones only their maker has)]. All of them by name, or what fits these
    words, with the best match and its kind first."""
    some = search(words) if words.strip() else sorted(OFFERED, key=lambda t: (KINDS.index(t["cat"]), t["name"].lower()))
    out = {}
    for t in some:
        s = states.get(t["id"])
        here = bool(s and (s["have"] or s["can"]))
        if s and (here or t["group"] == "kali"):  # one of ours that you can't get here has no maker's site to go to either
            out.setdefault(t["cat"], ([], []))[not here].append(t)
    return [(kind, *two) for kind, two in out.items()]


def starter(t):
    """(command, does it open a window by itself?) to start it, or None if there's nothing to start."""
    if t["group"] == "kali":
        return (t["cli"], t["pkgs"][0] in WINDOWS) if t["cli"] else None
    return (t["gui"], True) if t["gui"] else (t["cli"], False) if t["cli"] else None
