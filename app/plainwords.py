"""Search in plain English: "my computer is slow" should land on Health, even though no page is called that.
No GTK in here, so tests can run it anywhere. search.py does the rest."""
import re

# Words that say nothing about which page you want. (If a search is only these, they're all kept.)
FILLER = set("""a an the my your our this that these those it its it's i i'm im i've me we you he she they them is are was were be been
being am do does doesn't doesnt did didn't don't dont can can't cant cannot could couldn't would won't wont will isn't isnt aren't
to of in on at for from with by and or but so if as than then too very really just only even still again now
how what what's whats when where where's wheres which who who's whos why want wanna need needs trying try help please get gets getting
got make makes making let lets use using have has had having go goes going gone keep keeps keeping way ways thing things stuff
something anything someone somebody anyone everything work works working coming comes out up not isn there there's about into
some any all more much bit lot suddenly always sometimes issue issues problem problems fix fixing""".split())

# How people describe it, per page. Matching one of these beats matching a word on the page.
ASKS = {
    "health": "slow computer pc laptop hot overheating loud freezes freezing frozen stuck lag laggy lagging crashes crashing crashed "
              "restarts itself shuts down turns off by itself memory full out of memory errors broken healthy ok",
    "drives": "full disk no space left running out of space storage what is taking up using space free up space low disk space drive dying clicking usb stick not showing erase wipe format sell safely fake usb eject",
    "backups": "back up files photos save my files lost deleted file restore undo",
    "power": "battery drains dies dying dead fast battery life sleep turning off screen lid closes fan noise loud faster",
    "boot": "restart into windows bios",
    "display": "screen blurry too big too small text tiny resolution second monitor tv not detected flicker flickering brightness dark "
               "eyes night yellow",
    "graphics": "games slow low fps graphics card nvidia driver",
    "network": "internet no internet wifi connect share internet phone hotspot password",
    "channels": "slow wifi wifi slow weak bad signal drops dropping disconnects disconnecting neighbors crowded buffering",
    "bluetooth": "pair connect bluetooth headphones keeps disconnecting",
    "netwatch": "someone stealing my wifi neighbor using network intruder strangers kick people off who connected",
    "safety": "hotel cafe airport public wifi safe being watched hacked",
    "privacy": "privacy private how private is my pc tracking spying lock screen going around vpn",
    "online": "location where i am online offline what gets sent data vpn only",
    "sniffer": "what is my pc sending apps talking to",
    "pentest": "open ports exposed check my router",
    "crypto": "encrypt email file secret message password protect",
    "toolbox": "hacking tools kali linux install wireshark nmap maltego something is missing update tools",
    "wallet": "bitcoin seed phrase coins",
    "wardrive": "map wifi around me drive around",
    "scanlab": "hidden camera cameras being followed tracker on my car airtag following drone overhead plane police near",
    "audio": "no sound sound wrong speaker speakers output wrong device microphone mic quiet too quiet crackling can't hear hdmi",
    "headphones": "noise cancelling lost headphones find earbuds usb headphones headphones on a cable wired headphones",
    "mouse": "mouse too fast too slow sensitivity side buttons mouse lights",
    "keyboard": "keyboard lights keys wrong key remap change key shortcut open app hotkey",
    "controller": "gamepad controller connect ps4 buttons do nothing",
    "capture": "record screen record xbox console clip save video",
    "phone": "phone photos copy pictures from phone files remove bloatware mirror phone screen",
    "keys": "phone as keyboard phone as mouse touchpad remote control from couch",
    "watch": "smartwatch smart watch install app music on watch",
    "flipper": "flipper zero copy tv remote read key card scan cat chip",
    "quest": "vr headset quest link sideload",
    "androiddev": "build app apk install my app",
    "devlogs": "app crashes on phone crash log",
    "jobs": "check in client customer computer laptop repair ticket new job invoice estimate price fix pcs for people",
    "customers": "customer phone number address find customer",
    "repairkit": "repair usb stick bootable make stick iso ventoy pc won't boot windows repair rescue",
    "transfer": "move files to new pc new computer old computer copy everything",
    "media": "put on some music play an album something to watch",
    "tv": "watch tv something on put on cartoons subtitles captions subtitle file srt",
    "lab": "what did i just plug in what are my specs",
    "ask": "ask a question talk to ai claude explain this error",
    "home": "weather forecast rain snow temperature outside affirmation quote",
    "settings": "dark theme color font bigger letters text too small hard to read contrast flicker animations accessibility start with computer update tech station",
}

# Things people look for that live somewhere else. A straight answer beats "nothing found".
ELSEWHERE = [
    (("printer", "printers", "printing", "print", "scanner"), "Printers live in Mint's own settings: Menu → Printers."),
    (("virus", "viruses", "antivirus", "malware", "trojan", "spyware"),
     "Tech Station doesn't scan for viruses. Security scan checks what this PC leaves open to the network."),
    (("install", "installer", "program", "programs", "software", "store"), "Programs come from Mint's own Software Manager: Menu → Software Manager."),
    (("wallpaper", "desktop background"), "The desktop picture is in Mint's own settings: right-click the desktop → Change Desktop Background."),
]


def norm(text):
    return text.lower().replace("wi-fi", "wifi").replace("’", "'")


def words(query):
    """The words that matter: 'my wifi is slow' → ['wifi', 'slow']"""
    every = [w for w in (x.strip(".,!?;:\"'()") for x in norm(query).split()) if w]
    return [w for w in every if w not in FILLER] or every


def _stem(w):
    for end in ("ing", "ed", "es", "s"):
        if w.endswith(end) and len(w) - len(end) >= 4:
            w = w[:-len(end)]
            break
    return w.rstrip("e")


def _hits(word, vocab):
    """A whole word, the same word in another form (freezing / freeze), or the start of one."""
    return word in vocab or _stem(word) in {_stem(v) for v in vocab} or (len(word) >= 3 and any(v.startswith(word) for v in vocab))


def vocab(text):
    return set(re.findall(r"[a-z0-9][a-z0-9'.-]*", norm(text)))


def asked(pid, ws):
    """Is this how people describe that page's job?"""
    v = vocab(ASKS.get(pid, ""))
    return bool(ws) and all(w in v or _stem(w) in {_stem(x) for x in v} for w in ws)


def guess(spots, ws, most=5):
    """When no page matches every word: the ones that match best, best first. spots: [(key, page id, title and everyday words)]"""
    if not ws:
        return []
    known = [(key, vocab(ASKS.get(pid, "")), vocab(text)) for key, pid, text in spots]
    score = dict.fromkeys([k for k, _a, _t in known], 0)
    got = dict.fromkeys(score, 0)
    for w in ws:
        found = {k: 2 if _hits(w, a) else 1 for k, a, t in known if _hits(w, a) or _hits(w, t)}
        for k, how in found.items():
            score[k] += how / len(found)  # a word only one page knows says more than one they all know
            got[k] += 1
    ok = [k for k in score if got[k] * 2 >= len(ws) and got[k]]
    return sorted(ok, key=lambda k: (-got[k], -score[k]))[:most]


def elsewhere(ws):
    return next((say for keys, say in ELSEWHERE if set(keys) & set(ws)), None)
