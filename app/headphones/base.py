"""What a headphone driver looks like. Copy docs/examples/headphone_driver_template.py to get started, or read
sennheiser.py for a complete one.

A driver is a Python file that defines DRIVER = YourDriverClass. Built-in drivers live in app/headphones/, your own in
~/.config/jays-tech-station/headphones/. Tech Station finds them by themselves, opens the Bluetooth channel for you, and
builds the settings page from `controls`. A driver never touches GTK.
"""
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Control:
    key: str                # the name used in the state your read() returns
    kind: str               # "switch", "choice", "buttons" (a choice shown side by side), "level" or "eq"
    section: str            # the card it goes in
    label: str
    hint: str = ""
    options: tuple = ()     # choice/buttons: ((value, text), …)
    lo: int = 0             # level: lowest and highest
    hi: int = 100
    only: Any = None        # ("noise", "anc") = show this one only while the state's "noise" is "anc"


class Trouble(Exception):
    """Something went wrong, said in plain English. The page shows the text as it is."""


class HeadphoneDriver:
    name = "Unnamed headphones"
    uuid = ""           # the Bluetooth service that takes settings (bluetoothctl info <address> lists them)
    controls = ()       # what the page can show. Only the ones in your state are, so list everything the family can do
    eq_presets = {}     # {"Flat": (0, 0, 0, 0, 0)}, in dB
    eq_bands = ()       # names for the sliders, low to high
    notes = ""          # shown under the name
    firmware_help = ""  # how to update them (Tech Station never installs firmware itself)
    firmware_links = ()  # ((text, address), …)
    pc_name = ""        # what this PC calls itself over Bluetooth (the page fills it in)

    @classmethod
    def matches(cls, d):
        """Is this BlueZ device one of ours? d has Name, Alias, UUIDs, Icon…"""
        return bool(cls.uuid) and cls.uuid in [str(u).lower() for u in d.get("UUIDs") or []]

    def __init__(self, link):
        self.link = link            # .write(bytes), and it calls on_data(bytes) with whatever comes back
        self.changed = None         # the page sets this: call it with the new state when the headphones report a change
        link.on_data = self.on_data

    # --- what a driver has to write. read() and set() run in the background, so they may wait for an answer
    def on_data(self, data):
        """Bytes from the headphones, in whatever pieces they arrive."""

    def read(self):
        """Ask for everything and return the state: {"battery": 80, "noise": "anc", "eq": {…}, …}. Leave out what
        they don't answer. Besides your controls' keys, the page knows: battery (0-100), charging (True/False),
        worn (True/False), codec, model, firmware (text). An eq is {"gains": […], "min": -6, "max": 6}, in dB."""
        return {}

    def glance(self):
        """Just what Home shows: the noise mode and what goes with it, battery, worn. Optional, but asking for less keeps
        the radio free for the music. Returns a state like read() does."""
        return self.read()

    def who(self):
        """The devices they know, for Home (see multipoint below). Asked after glance(), so the buttons don't wait for it.
        Returns a state with "devices" in it, or None. Only needed if your glance() leaves them out."""
        return None

    def set(self, key, value):
        """Change one thing, check that it took, and return the new state. Raise Trouble("why") if it didn't."""
        raise NotImplementedError

    # --- optional: multipoint. If your state has "devices": [{"place": 0, "name": "Phone", "on": True, "here": False}, …]
    # and "devices_max": 2, the page lists them with buttons that call these. "here" marks this PC.
    def connect_device(self, d):
        """Connect one they already know. Returns the new state."""
        raise NotImplementedError

    def disconnect_device(self, d):
        """Returns (new state, kept). kept = False if that made the headphones forget the device, None if you can't tell."""
        raise NotImplementedError
