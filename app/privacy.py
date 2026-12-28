"""The one door to the internet. Every request Tech Station makes itself goes through urlopen() here, so one setting can
shut it, and the Privacy page can show what went out. The few that can't use it (name lookups, port scans) ask why_not() or
check_host() first. tests/test_privacy.py fails if any other file opens its own.

It's a promise about this app, not a firewall: links open in your browser, "Update now" and add-on installs run in a
terminal, and other programs do what they like. No windows in here."""
import ipaddress
import threading
import time
import urllib.parse
import urllib.request
from collections import deque

import sysutil as su

MODES = [("normal", "When I use something that needs it"), ("vpn", "Only while my VPN is on"), ("off", "Never")]
SERVICES = {  # id: (name, who answers, what they get, the setting that switches it, its default). No setting = only on request
    "place": ("Look up where I am", "beaconDB, then WiGLE if you added a token",
              "The addresses of routers near you, which is enough for them to work out where you are. Only when this PC doesn't "
              "recognise the place, and it remembers the answer so it doesn't ask again.", "wd_online", False),
    "planes": ("Planes overhead", "adsb.fi, or adsb.lol if it's down",
               "A box about 15 miles wide that you're somewhere inside, every 10 seconds while Scan Lab is open.",
               "scanlab_planes", False),
    "maps": ("Map pictures", "OpenStreetMap", "Which parts of the map you look at, and how closely. Each picture is kept, so "
             "it's only asked for once.", "net_maps", True),
    "covers": ("Album covers on Home", "Wherever your music player says the cover is, like Spotify",
               "Which cover, while Home is open and a player that streams is playing. Most players keep the cover on this PC, "
               "and then nothing goes out. Covers aren't saved.", "net_covers", False),
    "weather": ("Weather on Home and on the TV", "MET Norway", "Where you are to within about 5 miles, about twice an hour while Home is open or the TV is on (for its weather "
                "channel, and to tell you about rain and snow). The channel also asks for a few bigger towns around you.",
                "home_weather", False),
    "subs": ("Missing subtitles for the TV", "Gestdown, which passes on what's on Addic7ed and SuperSubtitles",
             "The name, season and number of an episode that has no subtitles, and your subtitle language. Once for each: they're kept next to the video.",
             "tv_sub_get", False),
    "news": ("The news, for what's on TV", "Wikipedia", "Nothing about you: the news of the last 30 days and who's in it, the same questions for everyone, every 2 hours. Which of your shows and movies go with it is worked out on this PC.",
             "tv_news", False),
    "livenews": ("Live news on the TV", "The station you pick, and whoever sends its video and ads. For the headlines and the radio: NPR, WNYC, PBS, FOX 5, Gothamist and NJ Spotlight News",
                 "Your IP address and that you're watching, like on their own site. Only while the news channel is on. It asks the ones from New York if they answer too, not just yours.",
                 "tv_live", False),
    "nws": ("Weather warnings that interrupt the TV", "The National Weather Service (US)", "Roughly where your town is, once after you open the app, to know which county that is. Then that "
            "county, every 2 minutes while the TV is on.", "tv_break_weather", False),
    "bignews": ("Big stories that interrupt the TV", "NPR, PBS, CBS, ABC, NBC, BBC, FOX 5, Gothamist and NJ Spotlight News", "Nothing about you: their headlines, the same question for "
                "everyone, every 10 minutes while the TV is on. Whether a story is big is worked out on this PC.", "tv_break_news", False),
    "library": ("New movies and shows for Kodi", "The site your Kodi library uses, like TMDB or TVmaze",
                "The names of new videos on your drive, so Kodi can get their description and poster. Kodi asks, not Tech Station: what's counted here is that "
                "it was sent looking.", "lib_fresh", True),
    "updates": ("Look for updates every day", "GitHub", "Nothing about you or this PC.", "update_check", False),
    "tools": ("Updates for your tools", "Your software sources, Flathub, GitHub (Ventoy), PyPI (the wallet's library) and kali.org (tools you got from their maker)",
              "Which of them you have, when you press Check for updates on Settings → Tools, or install something there.", None, None),
    "town": ("Finding a town you type", "OpenStreetMap", "The town or ZIP you type for the weather or a map, once.", None, None),
    "wigle": ("WiGLE account", "WiGLE", "Your runs and token, when you press Upload or Load my stats.", None, None),
    "downloads": ("Rescue disk downloads", "Linux Mint, Ubuntu, SystemRescue", "Which file you want.", None, None),
    "scan": ("Security scan", "The site you type, or ipify for your public address", "A normal connection.", None, None),
    "ask": ("Ask", "Anthropic, through the Claude Code you installed", "What you type on the Ask tab, and what you attach to it. Claude "
            "Code keeps the chat on this PC too.", None, None),
    "dns": ("Name lookups", "Your DNS server", "One made-up name while Network safety is open, and the local addresses of devices "
            "around you when Network watch asks what they're called.", None, None),
}
LOG = deque(maxlen=100)  # in memory only: a record of your lookups on disk would be one more thing to leak
_lock = threading.Lock()
_vpn = (0.0, False)


class Blocked(OSError):
    """Stopped on purpose. It's an OSError so anything that copes with being offline copes with this."""


def mode():
    m = su.conf_get("net_mode", "normal")
    return m if m in dict(MODES) else "off"  # a setting it can't read must not mean "open"


def vpn_on():
    """Does this PC's traffic go through a VPN right now? (Asked at most every 3 s.)"""
    global _vpn
    if time.time() - _vpn[0] > 3:
        import netcheck
        try:
            ok = netcheck.check_vpn()["level"] == "ok"  # connected but leaking doesn't count
        except Exception as e:  # noqa: BLE001
            print("vpn check:", e)
            ok = False
        _vpn = (time.time(), ok)
    return _vpn[1]


def switched_on(service):
    key, default = SERVICES[service][3:]
    return bool(su.conf_get(key, default)) if key else True


def why_not(service=None):
    """The reason nothing may go out right now, or ""."""
    m = mode()
    if m == "off":
        return "Tech Station is set to never go online (Privacy page)"
    if service in ("maps", "covers") and not switched_on(service):
        return f"{SERVICES[service][0]}: switched off (Privacy page)"
    if m == "vpn" and not vpn_on():
        return "Waiting for your VPN (Privacy page)"
    return ""


def check(service):
    why = why_not(service)
    if why:
        raise Blocked(why)


def check_host(host, service="scan"):
    """The same for a host you typed. Things on your own network never leave it, so those are fine."""
    try:
        if ipaddress.ip_address(host.strip("[]")).is_private:
            return
    except ValueError:
        if host == "localhost" or host.endswith((".local", ".lan", ".home.arpa")):
            return
    check(service)
    note(service, host)


def note(service, host):
    with _lock:
        for e in LOG:
            if e["service"] == service and e["host"] == host:
                e["times"] += 1
                e["last"] = time.time()
                return
        LOG.append({"service": service, "host": host, "times": 1, "first": time.time(), "last": time.time()})


class _Redirects(urllib.request.HTTPRedirectHandler):
    """A redirect can lead to another site, so that one is written down too."""

    def __init__(self, service):
        self.service = service

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check(self.service)
        note(self.service, urllib.parse.urlsplit(newurl).hostname or "?")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def urlopen(req, service, timeout=15):
    """urllib's urlopen, if you allow it. Raises Blocked if not."""
    assert service in SERVICES, service
    check(service)
    url = req if isinstance(req, str) else req.full_url
    note(service, urllib.parse.urlsplit(url).hostname or "?")
    return urllib.request.build_opener(_Redirects(service)).open(req, timeout=timeout)
