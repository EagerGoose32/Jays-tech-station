"""Template for a headphone driver. Copy it to ~/.config/jays-tech-station/headphones/my_headphones.py, fill in the parts
marked TODO, then press "Look again" on Audio → Headphones. See docs/headphone-drivers.md for how to find the numbers.

This one is for headphones that speak GAIA (messages starting with FF 03). For anything else, drop Gaia and use
self.link.write(bytes) and on_data() directly.
"""
from headphones.base import Control, HeadphoneDriver, Trouble
from headphones.gaia import Gaia, Refused

MAKER = 0x0000              # TODO: your maker's number, e.g. 0x0495 for Sennheiser
GET_BATTERY = 0x0000        # TODO: the commands you've confirmed. Never guess these
GET_NOISE, SET_NOISE = 0x0000, 0x0000
ORDERS = {SET_NOISE}        # everything this driver may change


class MyHeadphones(HeadphoneDriver):
    name = "Example headphones"                       # TODO
    uuid = "00000000-0000-0000-0000-000000000000"     # TODO: from `bluetoothctl info <address>`, in lower case
    notes = "Noise cancelling only so far."
    controls = (
        Control("noise", "buttons", "Noise control", "Mode",
                options=((1, "Noise cancelling"), (2, "Transparency"), (0, "Off"))),
    )

    def __init__(self, link):
        super().__init__(link)
        self.gaia = Gaia(link, MAKER)

    def on_data(self, data):
        self.gaia.feed(data)

    def read(self):
        state = {}
        for key, question in (("battery", GET_BATTERY), ("noise", GET_NOISE)):
            try:
                state[key] = self.gaia.ask(question)[0]
            except Refused:
                pass        # these headphones don't have it, so the page won't show it
        return state

    def set(self, key, value):
        order = {"noise": SET_NOISE}[key]
        assert order in ORDERS
        self.gaia.ask(order, bytes([value]))
        state = self.read()
        if state.get(key) != value:
            raise Trouble("The headphones didn't keep that setting.")
        return state


DRIVER = MyHeadphones
