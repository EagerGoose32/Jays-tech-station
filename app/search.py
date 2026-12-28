"""Search the whole hub: every page's titles, sections, settings, buttons and tips are read
straight from the widgets (so it never goes stale), plus a few everyday words per page.
Picking a result opens the page, switches to the right sub-tab, scrolls to it and flashes it."""
import re

from gi.repository import GLib, Gtk

import plainwords

WORDS = {
    "media": "media music song album albums cover now playing player lounge couch movie movies films shows watch listen kodi dim lights clock full screen fullscreen",
    "tv": "tv television channels channel guide zap flip crt tube old retro 2000s static cartoons sleep timer reminder remind pause menu closed captions subtitles subs kodi picture brightness contrast color warmth look sound voices lip sync late night bass treble backlight weather channel forecast jazz music",
    "lab": "lab wifi around me nearby networks signal strength nerd bench gear gadgets my gear add plugged in usb alfa board arduino esp32 serial port sdr specs specifications neofetch what pc do i have machine copy specs",
    "ask": "ask ai claude claude code assistant chat chatbot question help me explain what does this mean",
    "health": "ram memory cpu temperature temps zram swap earlyoom freeze crash crashed error errors log logs journal what went wrong failed service history graph overheating hot throttle shut down power cut segfault system uptime",
    "watch": "galaxy watch pixel watch smartwatch wear os wearos files music ringtones watch face faces tiles always on display aod brightness battery saver debloat apps sideload wireless debugging pair theater",
    "settings": "settings preferences options home page list sidebar customize pin reorder rename category categories hide accent color theme text size font compact tray startup login autostart notifications export import backup reset about version tools update updates upgrade check github new version changelog",
    "drives": "usb flash stick thumb ssd nvme hdd disk drive format iso ventoy smart wipe fake f3 speed test eject rescue ddrescue recover dying failing image clone certificate erase destroy sanitize nist",
    "backups": "backup timeshift snapshot rsync restore versions copy",
    "power": "battery turbo sleep suspend lid power profile cpu speed fans performance",
    "graphics": "gpu nvidia geforce rtx gtx amd prime intel driver fps nvenc power limit tearing",
    "display": "monitor screen resolution refresh rate hz brightness night light tv hdmi scaling rotate",
    "network": "wifi wi-fi usb adapter dongle hotspot internet onboard built-in wlan swap access point ap tether share internet qr code password ssid devices connected clients",
    "bluetooth": "pair pairing connect disconnect unpair forget rename headphones earbuds speaker controller battery bt bluez devices",
    "netwatch": "network watch who is on my wifi devices lan scan bandwidth data usage hog kick off pause block throttle slow down limit arp device list freeloader mac address router my network parental controls netcut",
    "wallet": "wallet crypto cryptocurrency bitcoin ethereum litecoin dogecoin btc eth seed recovery phrase mnemonic bip39 bip44 xpub address keys import export generate self custody cold storage",
    "crypto": "crypto pgp gpg gnupg encrypt decrypt sign verify signature key keychain keyring keypair public private passphrase openpgp armor message secure",
    "toolbox": "toolbox tools security pentest launcher install update upgrade reinstall remove uninstall dependencies dependency missing programs packages apt flathub kali linux "
               "maltego nmap wireshark tcpdump aircrack john the ripper hashcat gnupg kodi ffmpeg adb scrcpy ventoy version check launch",
    "pentest": "pentest penetration testing security audit port scan nmap open ports services tls ssl certificate https encryption wifi security wpa wep vulnerability exposed internet lab authorized own network",
    "sniffer": "packet sniffer capture pcap wireshark tcpdump dns names traffic protocols top talkers monitor network analyze devices sites trackers ads privacy risk sort signal device type read packets contents payload hex inspect analysis own network",
    "wardrive": "wigle wardriving war driving gadgets airpods earbuds buds airtag tracker trackers map gps scan "
                "networks bluetooth devices nearby location find me 6ghz",
    "scanlab": "scan lab scanner planes plane aircraft helicopter flight adsb ads-b police cops body cam bodycam axon flock "
               "alpr plate reader camera drone remote id surveillance tracker airtag flipper glasses radar rf sentinel monitor mode deauth alfa adapter antenna",
    "audio": "sound volume speaker speakers mic microphone jamesdsp easyeffects easy effects pulseeffects bass presets eq equalizer headphones output input usb dac sound card wired sample rate khz bit perfect lossless hi-res flac",
    "headphones": "headphones earbuds headset sennheiser accentum momentum hdb btd dongle usb cable wired usb-c anc noise cancelling cancellation transparency eq "
                  "equalizer bass boost multipoint connected devices sidetone wind smart pause touch controls firmware find lost "
                  "location battery wearing podcast",
    "mouse": "mouse mice gaming dpi rgb lighting colour color buttons macro macros polling side buttons driver pointer speed acceleration",
    "keyboard": "keyboard keyboards rgb lighting lights backlight colour color effects rainbow breathing wave per-key paint openrgb led scroll lock shortcuts shortcut hotkey hotkeys binding bindings keybind keybinds macro remap remapping caps lock escape ctrl super windows key disable compose accents repeat rate delay typing",
    "controller": "ds4 dualshock gamepad playstation controller sounds haunted",
    "capture": "xbox hdmi record recording replay clip obs stream capture card screenshot hdcp",
    "phone": "adb android samsung pixel debloat bloat mirror scrcpy photos apk",
    "keys": "phone keys keyboard remote touchpad pin receiver phone keyboard",
    "privacy": "privacy private score audit dashboard leaks lock screen firewall mac address hostname camera microphone encryption "
               "recent files thumbnails telemetry flatpak permissions vpn",
    "online": "privacy private tracking location gate forget history leaves this pc sent weather online internet offline requests what went out location places forget vpn only",
    "safety": "safe safety check vpn public wifi hotel cafe dorm dns hijack firewall ufw evil twin portal login mac address spoofing",
    "channels": "channel channels planner congestion crowded wifi channel 2.4 5ghz 6ghz hotspot signal walk best spot",
    "boot": "restart reboot windows safe mode bios uefi boot dual boot no networking",
    "androiddev": "android dev developer build gradle gradlew assemble apk install run android studio project "
                  "wireless debugging pair code wifi adb",
    "devlogs": "logcat logs crash crashes stack trace anr not responding freeze bug report bugreport android dev",
    "devapp": "app inspector package version sdk permissions grant revoke deep link intent broadcast clear data "
              "uninstall force stop databases shared prefs run-as private files ram memory android dev",
    "devtools": "developer options show taps pointer location layout bounds overdraw gpu rendering animation scale "
                "dark mode font size text size screen size density dpi demo mode status bar screenshots battery "
                "doze port forward reverse localhost screenshot screen record mirror scrcpy stay awake android dev",
    "flipper": "flipper zero qflipper dolphin nfc rfid infrared remote sub-ghz subghz badusb bad usb gpio uart u2f ibutton firmware microsd key card tag",
    "quest": "vr virtual reality meta oculus quest pico sideload headset refresh",
    "repairkit": "toolkit stick ventoy iso library update download checksum sha256 mint ubuntu systemrescue diagnostics diag checkup client pc bitlocker kit",
    "jobs": "jobs job board ticket repair check in check-in claim ticket drop off photos condition quote estimate invoice receipt report bill price list house call fee waived paid unpaid zelle venmo cash guarantee warranty comeback bitlocker recovery key before after business terms",
    "customers": "customers customer clients client contacts phone email address history",
    "transfer": "data transfer migrate migration copy files old pc new pc user folder documents pictures desktop bookmarks verify checksum manifest",
}


def _cls(w, name):
    try:
        return w.get_style_context().has_class(name)
    except Exception:  # noqa: BLE001
        return False


def _kids(w):
    if isinstance(w, Gtk.Container):
        try:
            return w.get_children()
        except Exception:  # noqa: BLE001
            return []
    return []


def _card_title(w):
    """The title of the card (section) a widget sits in."""
    p = w.get_parent()
    while p is not None:
        if _cls(p, "card"):
            for c in _kids(p):
                if isinstance(c, Gtk.Label) and _cls(c, "h"):
                    return c.get_text()
            return ""
        p = p.get_parent()
    return ""


def _stack_title(w):
    """The sub-tab name ('Lighting', 'Gadgets', …) if the widget is inside an inner tab stack."""
    child, p = w, w.get_parent()
    while p is not None:
        if isinstance(p, Gtk.Stack):
            try:
                t = p.child_get_property(child, "title")
                if t:
                    return t
            except Exception:  # noqa: BLE001
                pass
        if isinstance(p, Gtk.Notebook):
            t = p.get_tab_label_text(child)
            if t:
                return t
        child, p = p, p.get_parent()
    return ""


def crawl(pages):
    """[{text, rank, page, widget, crumb}] for everything worth finding."""
    out, seen = [], set()

    def add(page, w, text, rank):
        text = " ".join((text or "").split())
        if len(re.findall(r"[A-Za-z]", text)) < 3 or len(text) > 400:
            return
        key = (page.id, text.lower())
        if key in seen:
            return
        seen.add(key)
        parts = []
        for x in (page.title, _stack_title(w), _card_title(w)):
            if x and x != text and x not in parts:
                parts.append(x)
        crumb = " › ".join(parts)
        out.append({"text": text, "rank": rank, "page": page, "widget": w, "crumb": crumb})

    def walk(page, w, depth=0):
        if depth > 60:
            return
        if isinstance(w, Gtk.Button) and not isinstance(w, (Gtk.ComboBox, Gtk.Switch)):
            label = w.get_label() if hasattr(w, "get_label") else None
            if label:
                add(page, w, label, 2)
                return
        if isinstance(w, Gtk.Label) and not isinstance(w.get_parent(), Gtk.Button):
            text = w.get_text()
            if _cls(w, "h1"):
                add(page, w, text, 0)
            elif _cls(w, "h"):
                add(page, w, text, 1)
            elif _cls(w, "dim") or _cls(w, "small") or _cls(w, "note") or len(text) > 70:
                add(page, w, text, 3)
            else:
                add(page, w, text, 2)
        if isinstance(w, Gtk.Stack):
            for c in _kids(w):
                try:
                    t = w.child_get_property(c, "title")
                except Exception:  # noqa: BLE001
                    t = None
                if t and w is not getattr(page.app.win, "stack", None):
                    add(page, c, t, 1)
        for c in _kids(w):
            walk(page, c, depth + 1)

    for p in pages:
        if getattr(p, "widget", None) is not None:
            walk(p, p.widget)
    return out


def _spots(pages):
    """(title, page id, everyday words, tab or None, page) for every page, and for pages that are tabs in another one."""
    out = []
    for p in pages:
        parts = getattr(p, "parts", {})
        out.append((p.title, "" if p.id in parts else p.id, None, p))
        for pid, part in parts.items():
            out.append((p.tabs.child_get_property(part.widget, "title"), pid, pid, p))
    return [(title, pid, WORDS.get(pid, ""), tab, p) for title, pid, tab, p in out]


def search(entries, pages, query, limit=40):
    ws = plainwords.words(query)
    if not ws:
        return []
    q = " ".join(ws)
    res, named = [], set()
    text_pages = {e["page"].id for e in entries
                  if all(w in plainwords.norm(e["text"]) or w in plainwords.norm(e["crumb"]) for w in ws)}
    spots = _spots(pages)

    def hit(i, score):
        title, _pid, _more, tab, p = spots[i]
        named.add((p.id, title.lower()))
        res.append((score, {"text": title, "page": p, "widget": None, "tab": tab, "crumb": p.title if tab else "Page", "rank": 0}))
    for i, (title, pid, more, _tab, p) in enumerate(spots):  # page-level hits (title + everyday words)
        name, asked = plainwords.norm(title), plainwords.asked(pid, ws)
        hay = name + " " + plainwords.norm(more)
        if not asked and not all(w in hay for w in ws) or (p.id, title.lower()) in named:
            continue
        if q in name:
            hit(i, -2 if name.startswith(q) else -1)
        elif asked:  # that's how people describe what this page is for
            hit(i, -0.5)
        else:  # matched an everyday word only: the real hits on that page come first
            hit(i, 20 if p.id in text_pages else 1.5 if q in hay else 6)  # 6: the words are there, but not together
    if not named:  # no page knows all those words: the ones that know most of them
        best = plainwords.guess([(i, s[1], s[0] + " " + s[2]) for i, s in enumerate(spots) if s[1]], ws)
        for n, i in enumerate(best):
            hit(i, 3 + n / 10)
    for e in entries:
        t = plainwords.norm(e["text"])
        if (e["page"].id, e["text"].lower()) in named:
            continue
        if not all(w in t or w in plainwords.norm(e["crumb"]) for w in ws):
            continue
        if q in t:
            i = t.find(q)
            where = 0 if i == 0 else (1 if not t[i - 1].isalnum() else 2)
        else:
            where = 3
        res.append((e["rank"] * 2 + where + len(t) / 400, e))
    res.sort(key=lambda r: r[0])
    return [e for _s, e in res[:limit]]


def snippet(text, query, width=78):
    t = text
    ws = plainwords.words(query)
    i = t.lower().find(ws[0]) if ws else -1
    if len(t) > width:
        start = max(0, min(i - 20, len(t) - width)) if i >= 0 else 0
        t = ("…" if start else "") + t[start:start + width].strip() + ("…" if start + width < len(text) else "")
    esc = GLib.markup_escape_text(t)
    for w in sorted(set(ws), key=len, reverse=True):
        esc = re.sub("(" + re.escape(GLib.markup_escape_text(w)) + ")", r"<b><span foreground='#ff8a8d'>\1</span></b>",
                     esc, flags=re.I)
    return esc


def reveal(win, entry):
    """Open the page, switch inner tabs / expanders so the widget shows, scroll to it, flash it."""
    page = entry["page"]
    win.show_page(entry.get("tab") or page.id)
    w = entry.get("widget")
    if w is None:
        return
    child, p = w, w.get_parent()
    while p is not None:
        if isinstance(p, Gtk.Stack) and p is not win.stack:
            p.set_visible_child(child)
        elif isinstance(p, Gtk.Notebook):
            n = p.page_num(child)
            if n >= 0:
                p.set_current_page(n)
        elif isinstance(p, Gtk.Expander):
            p.set_expanded(True)
        child, p = p, p.get_parent()

    def scroll():
        sc = w.get_parent()
        while sc is not None and not isinstance(sc, Gtk.ScrolledWindow):
            sc = sc.get_parent()
        if sc is not None and sc.get_child() is not None:
            inner = sc.get_child()
            if isinstance(inner, Gtk.Viewport) and inner.get_child() is not None:
                inner = inner.get_child()
            xy = w.translate_coordinates(inner, 0, 0)
            if xy:
                adj = sc.get_vadjustment()
                adj.set_value(max(0, min(xy[1] - 80, adj.get_upper() - adj.get_page_size())))
        target = w
        # light up the whole setting row, not just its label
        par = w.get_parent()
        if isinstance(w, Gtk.Label) and isinstance(par, Gtk.Box) and len(_kids(par)) <= 3 and not _cls(par, "card"):
            gp = par.get_parent()
            target = gp if isinstance(gp, Gtk.Box) and not _cls(gp, "card") and len(_kids(gp)) <= 3 else par
        ctx = target.get_style_context()
        ctx.add_class("search-hit")
        GLib.timeout_add(1800, lambda: (ctx.remove_class("search-hit"), False)[1])
        return False
    GLib.timeout_add(180, scroll)
