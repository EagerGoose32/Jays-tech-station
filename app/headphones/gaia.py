"""GAIA v3: the settings language of headphones built on Qualcomm chips (Sennheiser and several other makers).

A message is  FF 03 flags length | maker (2 bytes) | command (2 bytes) | data [| checksum, if flags says so].
In the command, two bits say what kind of message it is: a question/order, news, an answer, or a refusal.
Any driver for a GAIA headset can use Gaia below; only the command numbers differ per maker."""
import struct
import threading

from headphones.base import Trouble

NEWS, ANSWER, REFUSAL, KIND = 0x0080, 0x0100, 0x0180, 0x0180


class Refused(Trouble):
    def __init__(self, cmd, code):
        super().__init__(f"The headphones said no to that (command {cmd:04X}, reason {code:02X}).")
        self.cmd, self.code = cmd, code


class Silent(Trouble):
    pass


def pack(maker, cmd, data=b""):
    return struct.pack(">BBBBHH", 0xFF, 3, 0, len(data), maker, cmd) + bytes(data)


def unpack(buf):
    """Takes whole messages off the front of buf (a bytearray): [(maker, command, data)]. Skips over rubbish."""
    out = []
    while True:
        start = buf.find(b"\xff\x03")
        if start < 0:
            del buf[:-1 if buf.endswith(b"\xff") else len(buf)]  # half a start might be the next message
            return out
        del buf[:start]
        if len(buf) < 8:
            return out
        flags, n = buf[2], buf[3]
        if flags > 1:
            del buf[0]
            continue
        size = 8 + n + flags
        if len(buf) < size:
            return out
        msg = bytes(buf[:size])
        del buf[:size]
        if flags:
            check = 0
            for b in msg:
                check ^= b
            if check:
                continue
        maker, cmd = struct.unpack(">HH", msg[4:8])
        out.append((maker, cmd, msg[8:8 + n]))


class Gaia:
    """One question at a time over a link. news(maker, command, data) is called for things nobody asked about."""

    def __init__(self, link, maker, news=None):
        self.link, self.maker, self.news = link, maker, news
        self._buf, self._turn, self._answered = bytearray(), threading.Lock(), threading.Condition()
        self._asked = self._reply = None

    def feed(self, data):
        self._buf += data
        for maker, cmd, body in unpack(self._buf):
            kind, plain = cmd & KIND, cmd & ~KIND
            if kind in (ANSWER, REFUSAL):
                with self._answered:
                    if self._asked == (maker, plain):
                        self._reply, self._asked = (kind, body), None
                        self._answered.notify()
            elif kind == NEWS and self.news:
                self.news(maker, plain, body)

    def ask(self, cmd, data=b"", maker=None, wait=2.5):
        maker = maker or self.maker
        with self._turn:
            with self._answered:
                self._asked, self._reply = (maker, cmd), None
            self.link.write(pack(maker, cmd, data))
            with self._answered:
                self._answered.wait_for(lambda: self._reply is not None, wait)
                reply, self._asked, self._reply = self._reply, None, None
        if reply is None:
            raise Silent("The headphones didn't answer. Are they still on and nearby?")
        kind, body = reply
        if kind == REFUSAL:
            raise Refused(cmd, body[0] if body else 0xFF)
        return body
