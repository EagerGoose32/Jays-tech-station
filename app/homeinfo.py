"""What the Home page says: a line and an icon for every page, the category doors, the common jobs and what needs a look.
No GTK in here, so tests can run it anywhere."""
import layout
import shelf
import sysutil as su

# One plain line per page. Write it for someone who's used Linux for a week.
ABOUT = {
    "health": "Temperatures, memory and what went wrong lately",
    "drives": "Space, drive health, USB sticks, erasing",
    "backups": "Save copies of your files, get them back",
    "power": "Battery, sleep, speed, restart into Windows",
    "display": "Brightness, night light, screens, graphics card",
    "network": "Your connection, adapters, hotspot, best channel",
    "bluetooth": "Pair and manage headphones, controllers and more",
    "wardrive": "Map the Wi-Fi around you while you move",
    "scanlab": "Spot cameras, trackers, drones and planes",
    "netwatch": "Who's on my Wi-Fi? See them, pause them",
    "sniffer": "Which sites and devices this PC is talking to",
    "pentest": "Open ports and weak spots. Not a virus scan",
    "safety": "Is this Wi-Fi safe? For hotels and cafés",
    "crypto": "Lock files and messages with a key (PGP)",
    "toolbox": "What this hub uses, security and Kali tools",
    "wallet": "Make and keep crypto wallet keys, offline",
    "privacy": "How private this PC is, and what this app sends",
    "audio": "Speakers, mic, headphones and USB sound",
    "mouse": "Speed, buttons and lights",
    "keyboard": "Lights, key changes and shortcuts",
    "controller": "PlayStation controller: buttons, sounds, battery",
    "capture": "Record or play a console through a capture card",
    "phone": "Copy photos, mirror the screen, remove junk apps",
    "keys": "Use your phone as a keyboard and touchpad",
    "watch": "Smartwatch: apps, music, settings",
    "quest": "Set up and sideload a VR headset",
    "flipper": "Battery, first steps and what it's good for",
    "androiddev": "Build, install and debug Android apps",
    "jobs": "Check in a repair, quotes, bills and customers",
    "repairkit": "Make and update the repair USB stick",
    "transfer": "Move someone's files from an old PC to a new one",
    "settings": "Updates, startup, look, your data",
}

# A drawing in app/icons for every page
ICONS = {
    "health": "heart-pulse", "drives": "hard-drive", "backups": "archive-restore", "power": "battery-charging", "display": "monitor",
    "network": "wifi", "bluetooth": "bluetooth", "wardrive": "map-pin", "scanlab": "radar",
    "netwatch": "users", "sniffer": "waypoints", "pentest": "scan-search", "safety": "shield-check", "crypto": "lock",
    "toolbox": "toolbox", "wallet": "wallet", "privacy": "eye-off",
    "audio": "volume-2", "mouse": "mouse", "keyboard": "keyboard", "controller": "gamepad-2", "capture": "video",
    "phone": "smartphone", "keys": "touchpad", "watch": "watch", "quest": "rectangle-goggles", "flipper": "nfc", "androiddev": "code",
    "jobs": "clipboard-list", "repairkit": "usb", "transfer": "folder-sync",
}
ANY_ICON = "app-window"
# The categories on Home, each a door you open: (its icon, what's behind it)
DOORS = {
    "system": ("laptop", "Health, drives, backups, power and screens"),
    "wireless": ("radio-tower", "Wi-Fi, Bluetooth, mapping signals nearby"),
    "security": ("shield", "Who's on my Wi-Fi, safety, privacy, locks"),
    "devices": ("headphones", "Sound, mouse, keyboard, phone, VR"),
    "work": ("wrench", "For fixing other people's PCs"),
}
ADDONS = {"scanlab", "controller", "keys"}  # not everyone has these pages

# "What do you need?" on Home: (what you'd say, the page or tab it opens)
COMMON = [("My Wi-Fi is slow", "channels"), ("Sound from the wrong place", "audio"), ("PC is slow or hot", "health"),
          ("Back up my files", "backups"), ("Install a program", "app:mintinstall.desktop"), ("Update my PC", "app:mintupdate.desktop"),
          ("Who's on my Wi-Fi?", "netwatch")]  # (app: only if you have it)
REPAIR = ["jobs", "repairkit", "transfer"]  # "Pin these to the top" behind the Repair kit door
NO_BACKUP = ("info", "No backup yet", "Tech Station hasn't backed up your files. If this drive dies, they go with it.", "backups")

HOT = 90              # °C, and it has to stay there a while
HOT_NOTES = 3         # readings in a row (they're 10 seconds apart)
BACKUP_LATE = 14 * 86400
SETTLE_IN = 3 * 86400  # how long someone new is left alone about backups


# ---------------------------------------------------------------- pins
def pins(available=None):
    """Pinned pages, in the order you pinned them. A page whose add-on is gone is skipped, not forgotten."""
    mine = su.conf_get("home_pins")
    mine = shelf.starters() if mine is None else [p for p in mine or [] if isinstance(p, str)]
    return mine if available is None else [p for p in mine if p in available or shelf.ours(p)]


def chosen():
    """Did you ever pin or unpin something yourself? Until then there are a few usual folders."""
    return su.conf_get("home_pins") is not None


def move(pid, by):
    """One place to the left (-1) or right (+1)."""
    mine = pins()
    i = mine.index(pid)
    j = max(0, min(len(mine) - 1, i + by))
    mine.insert(j, mine.pop(i))
    su.conf_set("home_pins", mine)


def pin(pid, on=None):
    """Pin or unpin (on=None: the other way round). True if it's pinned now."""
    mine = pins()
    on = pid not in mine if on is None else on
    if on and pid not in mine:
        mine.append(pid)
    elif not on:
        mine = [p for p in mine if p != pid]
    su.conf_set("home_pins", mine)
    return on


# ---------------------------------------------------------------- what needs a look
def memory(big):
    """What to do when memory runs out, with who has the most of it. big: [(app, bytes)], biggest first."""
    what = "Save your work and close something, or Linux will pick an app and close it for you."
    return "Biggest: " + ", ".join(f"{n} ({su.human(b)})" for n, b in big) + ". " + what if big else what


def nag(now):
    """Is it time to mention that there's no backup? Not if you said no, and not in your first days."""
    return not su.conf_get("home_no_nag") and now - (su.conf_get("home_since") or 0) > SETTLE_IN


def notices(now, notes, full=False, found=(), last_backup=None, space=(), nag=False, big=()):
    """[(level, title, detail, page)], worst first. Empty means there's nothing to say, so Home shows nothing.
    notes: vitals' (when, readings). found: the Health page's findings you haven't cleared. space: what space.notices() says.
    big: the apps with the most memory. nag: mention it if there's never been a backup (until you say you don't want to hear it)."""
    out = list(space)
    if full:
        out.append(("bad", "Memory is almost full", memory(big), "health"))
    temps = [v.get("cpu_t") for _t, v in list(notes)[-HOT_NOTES:]]
    if len(temps) == HOT_NOTES and all(t is not None and t >= HOT for t in temps):
        out.append(("warn", f"The processor is running hot ({temps[-1]:.0f}°C)", "Fine for a moment. If it stays there, check the "
                    "fans and vents.", "health"))
    real = sorted((f for f in found if f["level"] in ("bad", "warn")), key=lambda f: f["level"] != "bad")
    if real:
        names = [f["title"] for f in real]
        level = "bad" if any(f["level"] == "bad" for f in real) else "warn"
        out.append((level, names[0] if len(real) == 1 else f"{len(real)} things worth a look",
                    "From this PC's log, the last 7 days." if len(real) == 1 else
                    " · ".join(names[:3]) + (f" · and {len(names) - 3} more" if len(names) > 3 else ""), "health"))
    if last_backup and now - last_backup > BACKUP_LATE:
        out.append(("warn", f"Your last backup was {int((now - last_backup) // 86400)} days ago", "Plug in the backup drive when you "
                    "get a chance.", "backups"))
    if nag and not last_backup:
        out.append(NO_BACKUP)
    return sorted(out, key=lambda n: n[0] != "bad")


def live(notes):
    """'CPU 54°C · graphics 47°C · memory 36%' from the newest reading, or ''."""
    if not notes:
        return ""
    v = notes[-1][1]
    return " · ".join(f"{name} {v[k]:.0f}{unit}" for k, name, unit in
                      (("cpu_t", "CPU", "°C"), ("gpu_t", "graphics", "°C"), ("ram", "memory", "%")) if v.get(k) is not None)


# ---------------------------------------------------------------- the doors
def door_line(gid, facts):
    """What's going on behind a category right now, or "" if there's nothing to say. Only what isn't on Home anyway.
    facts: live (the readings), online, signal (of your Wi-Fi, in %), vpn (what check_vpn() calls it), devices, jobs."""
    get = facts.get
    if gid == "system":
        return get("live") or ""
    if gid == "wireless":  # not the name of your Wi-Fi: Home ends up in screenshots
        return f"Wi-Fi signal {get('signal')}%" if get("signal") else "" if get("online") is None else "Online" if get("online") else "Offline"
    if gid == "security":
        return (get("vpn") or "").replace(", can't tell where name lookups go", "")
    if gid == "devices":
        return f"{get('devices')} connected" if get("devices") else ""
    if gid == "work":
        n = get("jobs")
        return "" if not n else "1 open job" if n == 1 else f"{n} open jobs"
    return ""


def door(group, pages, titles):
    """(icon, what's behind it) for a category. pages: the ones you haven't hidden. titles: {page: its name}.
    One you made or rearranged yourself is described by what's in it now."""
    usual = next((set(g["pages"]) for g in layout.DEFAULT if g["id"] == group["id"]), None)
    icon, line = DOORS.get(group["id"], (ICONS.get(pages[0], ANY_ICON) if pages else ANY_ICON, ""))
    if usual is not None and set(pages) <= usual and usual - set(pages) <= ADDONS:
        return icon, line
    names = [titles.get(p, p) for p in pages]
    return icon, ", ".join(names[:3]) + (f" and {len(names) - 3} more" if len(names) > 3 else "")
