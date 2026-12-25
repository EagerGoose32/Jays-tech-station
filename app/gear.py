"""Your gear, for the Lab: what you own stays on the shelf, plugged in or not. You add things yourself, and anything you plug in or pair
is added by itself. No windows in here."""
import btdev as bt
import sysutil as su

# what there is: (its name, its drawing, its page, what it's good for)
KINDS = {
    "flipper": ("Flipper Zero", "nfc", "flipper", "Remotes, key cards, tags and radio"),
    "wifi": ("USB Wi-Fi adapter", "wifi", "wardrive", "Finds and maps the Wi-Fi around you"),
    "headset": ("VR headset", "rectangle-goggles", "quest", "Apps, clips and mirroring"),
    "phone": ("Phone", "smartphone", "phone", "Photos, screen, and apps you don't want"),
    "watch": ("Smartwatch", "watch", "watch", "Apps, music and settings"),
    "controller": ("Game controller", "gamepad-2", "controller", "Buttons, lights and sounds"),
    "headphones": ("Headphones", "headphones", "headphones", "Noise control and sound"),
    "sound": ("USB sound device", "speaker", "audio", "DACs, microphones and other sound gear"),
    "board": ("ESP32 or Arduino", "code", "", "Plug it in to see its port"),
    "sdr": ("Radio stick (SDR)", "radar", "toolbox", "Listens to almost anything on the air"),
    "capture": ("Capture card", "video", "capture", "Play or record a console"),
    "mouse": ("Gaming mouse", "mouse", "mouse", "Speed, buttons and lights"),
    "keyboard": ("RGB keyboard", "keyboard", "keyboard", "Lights and key changes"),
}
OVER_BT = {"gamepad-2": "controller", "headphones": "headphones", "smartphone": "phone", "watch": "watch"}  # btdev's drawings
CANT_TELL = {"mouse", "keyboard"}  # any mouse looks the same from here, so we don't claim it isn't there
OWN = "own:"  # something that isn't in the list: own:<its name>
MOST_NAME, MOST_NOTE = 40, 2000


# ------------------------------------------------------------------ what you have
def mine():
    """In the order you got them: kinds, and own:<name> for things of your own."""
    got = su.conf_get("lab_gear") or []
    return [k for k in got if isinstance(k, str) and (k in KINDS or k.startswith(OWN))]


def add(kind):
    if kind not in mine():
        su.conf_set("lab_gear", [*mine(), kind])
    off = [k for k in su.conf_get("lab_gear_off") or [] if k != kind]
    su.conf_set("lab_gear_off", off)


def remove(kind):
    """Off the shelf. It won't put itself back, though you still see it while it's plugged in."""
    su.conf_set("lab_gear", [k for k in mine() if k != kind])
    if kind in KINDS:
        su.conf_set("lab_gear_off", sorted({*(su.conf_get("lab_gear_off") or []), kind}))
    else:
        set_note(kind, "")


def notice(kinds):
    """You plugged these in, so you have them."""
    off, have = su.conf_get("lab_gear_off") or [], mine()
    new = [k for k in dict.fromkeys(kinds) if k in KINDS and k not in off and k not in have]
    if new:
        su.conf_set("lab_gear", have + new)
    return new


def add_own(name):
    name = " ".join(name.split())[:MOST_NAME]
    if name:
        add(OWN + name)
    return name


def note(kind):
    return str((su.conf_get("lab_gear_notes") or {}).get(kind, ""))


def set_note(kind, text):
    notes = dict(su.conf_get("lab_gear_notes") or {})
    notes.pop(kind, None)
    if text.strip():
        notes[kind] = text.strip()[:MOST_NOTE]
    su.conf_set("lab_gear_notes", notes)


# ------------------------------------------------------------------ what's here now
def over_bluetooth(objs):
    """[(kind, name, connected, battery text)] for what you paired."""
    out = []
    for _path, d, parts in bt.devices(objs)[0]:
        kind = OVER_BT.get(bt.drawing_of(d))
        if kind:
            out.append((kind, bt.name_of(d), bool(d.get("Connected")), bt.battery_text(parts) if d.get("Connected") else ""))
    return out


def shelf(cards, paired, pages):
    """What the Lab shows: [{id, kind, icon, name, line, say, do, here}], what's here first. cards: bench.gear(). pages: is there such a
    page? Remembers what's new."""
    notice([c["kind"] for c in cards] + [k for k, *_rest in paired])
    out = [{**c, "here": True} for c in cards]
    there = {c["kind"] for c in cards}

    def opens(kind):
        page = KINDS[kind][2]
        return ("Open", "page:" + page) if page and pages(page) else ("", "")
    for kind, name, on, power in paired:
        if on and kind not in there:
            say, do = opens(kind)
            line = "Connected over Bluetooth" + (f" · {power}" if power else "")
            out.append({"id": f"bt:{kind}:{name}", "kind": kind, "icon": KINDS[kind][1], "name": name, "line": line, "say": say, "do": do, "here": True})
    there |= {c["kind"] for c in out}
    known = {}
    for kind, name, _on, _power in paired:
        known.setdefault(kind, name)
    for kind in mine():
        if kind in there:
            continue
        if kind.startswith(OWN):
            first = note(kind).split("\n")[0]
            out.append({"id": kind, "kind": kind, "icon": "tag", "name": kind[len(OWN):], "line": first or "Click Notes to write something down",
                        "say": "Notes", "do": "note:" + kind, "here": True})
            continue
        name, icon, _page, about = KINDS[kind]
        say, do = opens(kind)
        unsure = kind in CANT_TELL
        out.append({"id": kind, "kind": kind, "icon": icon, "name": known.get(kind, name), "line": about if unsure else "Not connected", "say": say,
                    "do": do, "here": unsure})
    return out


def rest():
    """The kinds you don't have on the shelf."""
    have = mine()
    return [k for k in KINDS if k not in have]
