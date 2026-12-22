"""Makes sense of what the packet sniffer sees: what kind of device each one is, and how much it (or a site)
costs you in privacy. Everything here is a judgement from clues, with the reasons kept so the page can show
them. No GTK in here, so it's easy to test."""
import re

KINDS = {  # id: (name, emoji), in the order "sort by type" uses: the nosiest first
    "camera": ("Camera", "📷"), "speaker": ("Smart speaker", "🔊"), "tv": ("TV", "📺"),
    "phone": ("Phone", "📱"), "watch": ("Watch", "⌚"), "computer": ("Computer", "💻"),
    "console": ("Game console", "🎮"), "iot": ("Smart home", "💡"), "printer": ("Printer", "🖨"),
    "nas": ("Storage / server", "🗄"), "router": ("Router", "🌐"), "me": ("This PC", "🖥"),
    "unknown": ("Not sure", "❔")}
ORDER = {k: i for i, k in enumerate(KINDS)}

# (pattern, kind). First match wins, so the exact ones come first.
SAYS = [  # services and systems a device announces
    (r"_axis-video|_rtsp\._|_onvif|onvif|networkvideotransmitter|ipcam|_dahua|hikvision", "camera"),
    (r"_googlecast|_androidtvremote|_roku|roku/|_amzn-wplay|smart-?tv|mediarenderer|dial-multiscreen|webos|tizen|"
     r"_viziocast|bravia|_airplay\._tcp.*tv", "tv"),
    (r"_sonos|sonos|_spotify-connect|_alexa|_raop\._tcp", "speaker"),
    (r"_ipp|_ipps|_printer|_pdl-datastream|_scanner|_uscan|laserjet|printbasic", "printer"),
    (r"_apple-mobdev2|_remotepairing|_mi-connect|android-dhcp|_fmp|_companion-link", "phone"),
    (r"_smb\._tcp|_adisk|_nfs|_afpovertcp|synology|qnap|_plexmediasvr|_kodi", "nas"),
    (r"msft 5\.0|_workstation|_rfb|_ssh\._tcp|windows|microsoft-windows|macos|darwin", "computer"),
    (r"_hap\._|_homekit|_hue|_miio|_matter|_esphomelib|_shelly|_wled|_tplink|belkin|wemo|ssdp.*hue|espressif", "iot"),
    (r"internetgatewaydevice|wfadevice|miniupnpd|openwrt|wlanaccesspoint", "router")]
NAMES = [  # what people and factories call things
    (r"\b(cam|camera|doorbell|nvr|dvr|webcam|arlo|wyze ?cam|blink|ring)\b|ipc[-_]|reolink|eufy", "camera"),
    (r"\btv\b|roku|chromecast|firestick|fire-?tv|aftv|bravia|appletv|apple-tv|shield|webos|tizen", "tv"),
    (r"\becho|alexa|homepod|nest-?(mini|hub|audio)|google-?home|sonos|speaker", "speaker"),
    (r"iphone|ipad|pixel|galaxy-?(s|a|z|note|tab)|android|oneplus|\bphone\b|\bsm-[a-z]\d", "phone"),
    (r"watch", "watch"), (r"playstation|\bps[345]\b|xbox|nintendo|switch-|steamdeck|quest", "console"),
    (r"printer|epson|brother|officejet|deskjet|laserjet|\bhp[0-9a-f]{6}\b|canon", "printer"),
    (r"macbook|imac|desktop-|laptop|thinkpad|\bpc\b|surface|chromebook|ubuntu|\bmint\b", "computer"),
    (r"\bnas\b|diskstation|synology|qnap|plex|raspberry|octopi|\bpi\b|server", "nas"),
    (r"bulb|\bplug|thermostat|\bnest\b|\bhue\b|tasmota|esp[-_]|shelly|wled|roomba|vacuum|\bfridge|\bwasher|kasa|tuya", "iot"),
    (r"router|gateway|openwrt|unifi|eero|orbi|deco\b|extender", "router")]
MAKERS = [
    (r"hikvision|dahua|reolink|wyze|arlo|amcrest|axis comm|ezviz|ring llc|foscam|lorex|swann", "camera"),
    (r"roku|vizio|tcl |hisense|skyworth", "tv"), (r"sonos|bose|harman", "speaker"),
    (r"nintendo|sony interactive|valve", "console"),
    (r"seiko epson|brother ind|canon|lexmark|xerox|kyocera", "printer"),
    (r"synology|qnap|western digital|raspberry", "nas"),
    (r"espressif|tuya|signify|philips light|shelly|allterco|irobot|ecobee|nest labs|belkin|lifx|itead", "iot"),
    (r"netgear|tp-?link|ubiquiti|eero|arris|commscope|technicolor|sagemcom|linksys|cisco|aruba|ruckus|mikrotik|"
     r"zyxel|d-link|actiontec|juniper|meraki|cambium", "router"),
    (r"intel corp|dell|lenovo|hewlett|asustek|micro-star|gigabyte|liteon|azurewave|framework", "computer")]

# Companies whose whole job is ads and tracking, or a device reporting home about you. Matched on the end of the name.
TRACKERS = set("""doubleclick.net googlesyndication.com googleadservices.com google-analytics.com googletagmanager.com
googletagservices.com app-measurement.com adservice.google.com 2mdn.net facebook.net graph.facebook.com
scorecardresearch.com adnxs.com criteo.com criteo.net taboola.com outbrain.com amazon-adsystem.com adsrvr.org
rubiconproject.com pubmatic.com openx.net casalemedia.com moatads.com quantserve.com hotjar.com mixpanel.com
segment.io segment.com amplitude.com appsflyer.com appsflyersdk.com adjust.com branch.io kochava.com adform.net
bidswitch.net smartadserver.com 3lift.com sharethrough.com media.net bluekai.com demdex.net omtrdc.net krxd.net
rlcdn.com agkn.com crwdcntrl.net tapad.com teads.tv yieldmo.com chartbeat.net chartbeat.com newrelic.com nr-data.net
fullstory.com clarity.ms bat.bing.com ads-twitter.com analytics.tiktok.com ads.linkedin.com unityads.unity3d.com
applovin.com ironsrc.com vungle.com inmobi.com chartboost.com moloco.com""".split())
REPORTS_HOME = set("""samsungacr.com samsungads.com samsungcloudsolution.com samba.tv alphonso.tv inscape.tv
lgsmartad.com ads.roku.com logs.roku.com device-metrics-us.amazon.com device-metrics-us-2.amazon.com
vortex.data.microsoft.com events.data.microsoft.com settings-win.data.microsoft.com telemetry.microsoft.com
incoming.telemetry.mozilla.org crashlytics.com firebaselogging-pa.googleapis.com metrics.icloud.com
metrics.apple.com data.mistat.xiaomi.com tracking.miui.com""".split())


def on_list(name, listed):
    """ads.example.com matches example.com, but notexample.com doesn't."""
    parts = name.lower().rstrip(".").split(".")
    return any(".".join(parts[i:]) in listed for i in range(len(parts) - 1))


def level(score):
    return "High" if score >= 50 else ("Medium" if score >= 25 else "Low")


def _first(rules, text):
    text = text.lower()
    return next((k for rx, k in rules if text and re.search(rx, text)), None)


def device_kind(d, vendor="", name="", gateway=False, me=False):
    """(kind, what gave it away)."""
    if me:
        return "me", ""
    if gateway:
        return "router", "it's where your network leads"
    said = " ".join(d.get("says", []) + [d.get("system", "")])
    names = " ".join([name] + d.get("names", []))
    for rules, text, how in ((SAYS[:4], said, "what it announces"), (NAMES, names, "its name"),
                             (SAYS, said, "what it announces"), (MAKERS, vendor, "who made it")):
        k = _first(rules, text)
        if k:
            return k, how
    return "unknown", ""


BASE = {  # what a kind of device costs you just by being what it is
    "camera": (40, "It's a camera: whoever runs its app or cloud can see through it"),
    "speaker": (25, "Smart speakers have microphones that are always waiting for their name"),
    "tv": (25, "Smart TVs and streaming sticks usually report what you watch"),
    "iot": (10, "Smart home gadgets tell their maker when you use them"),
    "unknown": (10, "Nothing says what it is")}


def device_risk(d, kind, sites=(), private=False):
    """(score 0-100, [reasons]), worst reason first. sites: the names this device talked to."""
    why = []
    if kind in BASE:
        why.append(BASE[kind])
    plain = d.get("plain", {})
    for what, pts, text in (("Telnet", 40, "Uses Telnet: passwords and all in plain text"),
                            ("FTP", 35, "Uses FTP: files and passwords in plain text"),
                            ("video", 35, "Streams video without encryption"),
                            ("mail", 30, "Fetches mail without encryption"),
                            ("web", 15, "Uses unencrypted web pages (http)"),
                            ("smart home (MQTT)", 15, "Sends smart home messages without encryption")):
        if plain.get(what):
            why.append((pts, text))
    ads = sorted({s for s in sites if on_list(s, TRACKERS)})
    home = sorted({s for s in sites if on_list(s, REPORTS_HOME)})
    if ads:
        why.append((min(30, 10 + 4 * len(ads)), f"Talks to {len(ads)} ad / tracking service{'s' * (len(ads) > 1)}: "
                                                + ", ".join(ads[:3]) + ("…" if len(ads) > 3 else "")))
    if home:
        why.append((min(25, 15 + 5 * len(home)), "Reports usage to its maker: " + ", ".join(home[:3])))
    if d.get("dns"):
        why.append((15, "Its site lookups (DNS) aren't encrypted, so the network can read every site name"))
    who = next((n for n in d.get("names", []) if re.search(r"['’]s\b|^[A-Z][a-z]+s?-(iphone|ipad|macbook|pc|laptop|phone|"
                                                         r"galaxy|pixel|air|pro)", n, re.I)), None)
    if who:
        why.append((15, f"Tells the whole network its owner's name (\"{who}\")"))
    elif d.get("names") and kind in ("phone", "watch", "computer"):
        why.append((5, f"Announces itself by name (\"{d['names'][0]}\")"))
    if kind in ("phone", "watch") and not private:
        why.append((10, "Uses its real hardware address, so the same phone can be recognised on any network"))
    why.sort(key=lambda w: -w[0])
    return min(100, sum(p for p, _t in why)), [t for _p, t in why]


SITE_KINDS = {"ads": "Ads & tracking", "home": "Reports home", "plain": "Not encrypted", "nameless": "No name seen",
              "normal": "Ordinary"}


def site_info(s):
    """(kind, score, reason) for one site."""
    name = s.get("name", "")
    extra = 25 if s.get("plain") else 0
    clear = f" And it isn't encrypted ({s.get('plain')})." if extra else ""
    if on_list(name, TRACKERS):
        return "ads", 55 + extra, "An ad or tracking company: it builds a picture of what you do across sites and apps." + clear
    if on_list(name, REPORTS_HOME):
        return "home", 40 + extra, "A device or app telling its maker how it's used." + clear
    if s.get("plain"):
        return "plain", 50 if s["plain"] == "web" else 70, \
            f"Not encrypted ({s['plain']}): anyone on the way can read what's sent."
    if not name:
        return "nameless", 15, "Only an address, no name. Often a VPN, a call, a game or an app with its name encrypted."
    return "normal", 5, "Encrypted. The network can still see that you went there, not what you did."
