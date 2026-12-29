"""A pretend ACCENTUM Plus for the tests: answers settings questions the way recorded headphones do. It keeps a list of
everything it was told, so tests can check nothing dangerous was sent."""
import os
import struct
import threading
import time

MAKER = 0x0495


def frame(cmd, data=b""):
    return struct.pack(">BBBBHH", 0xFF, 3, 0, len(data), MAKER, cmd) + bytes(data)


class Accentum:
    def __init__(self, fd, model="ACPAEBT Black", forgets=False, asleep=(), refuses=()):
        self.fd, self.forgets, self.asleep, self.refuses, self.told = fd, forgets, set(asleep), set(refuses), []
        self.v = {0x0603: b"\x50", 0x0602: b"\0\0", 0x0402: b"\x03", 0x0401: b"\1", 0x0406: b"\1", 0x0800: b"\x08",
                  0x0802: b"\2", 0x0804: b"\0\0", 0x0806: b"\0", 0x080B: b"\0", 0x080D: b"\1", 0x0815: b"\1",
                  0x1000: b"\5\xc4\x3c", 0x1009: b"\0", 0x1201: struct.pack(">3H", 3, 12, 0), 0x1206: model.encode() + b"\0",
                  0x1607: b"\0", 0x1801: b"\1", 0x1803: b"\x64", 0x1805: b"\0", 0x1A01: bytes((1, 0, 2, 0, 3, 0)),
                  0x1A03: b"\0", 0x1A05: b"\1", 0x1407: b"\0", 0x1409: b"\2"}
        self.timer, self.eq = b"\x03\x84", bytearray(5)
        self.known = {0: ["the-pc", 1], 1: ["My phone", 1], 2: ["Tablet", 0]}
        threading.Thread(target=self._run, daemon=True).start()

    def say(self, cmd, data=b""):
        os.write(self.fd, frame(cmd, data))

    def _run(self):
        buf = b""
        while True:
            try:
                got = os.read(self.fd, 4096)
            except OSError:
                return
            if not got:
                return
            buf += got
            while len(buf) >= 8 and len(buf) >= 8 + buf[3]:
                n = buf[3]
                _m, cmd = struct.unpack(">HH", buf[4:8])
                data, buf = buf[8:8 + n], buf[8 + n:]
                try:
                    self._answer(cmd, data)
                except OSError:  # they hung up before we were done
                    return

    def _answer(self, cmd, p):
        self.told.append((cmd, bytes(p)))
        ok, no = (lambda d=b"": self.say(cmd | 0x100, d)), (lambda why=5: self.say(cmd | 0x180, bytes([why])))
        if cmd in self.refuses:
            return no(1)
        if cmd in self.v:
            return ok(self.v[cmd])
        if cmd == 0x0007:
            return ok()
        if cmd == 0x0601:
            return ok(b"\0" + self.timer) if p == b"\0" else no()
        if cmd == 0x0600:
            self.timer = p[1:]
            return ok()
        if cmd == 0x1003:
            return ok(bytes(self.eq))
        if cmd == 0x1002:
            return ok(bytes((p[0], self.eq[p[0]])))
        if cmd == 0x1001:
            self.eq[p[0]] = p[1]
            return ok()
        if cmd == 0x0803 and p[1] == 2 and self.v[0x0406] == b"\0":
            return no(0x83)
        if cmd == 0x1400:
            return ok(len(self.known).to_bytes(2, "big"))
        if cmd == 0x1401:
            d = self.known.get(p[0])
            return ok(bytes((p[0], p[0], d[1])) + d[0].encode() + b"\0") if d else ok(b"\xff\xff\xff\0") if p[0] < 8 else no()
        if cmd == 0x1404:
            d = self.known.get(p[0])
            return ok(bytes((p[0], d[1]))) if d else no()
        if cmd == 0x1402:
            ok()
            time.sleep(0.3)
            if self.known[p[0]][0] not in self.asleep:
                self.known[p[0]][1] = 1
            return self.say(0x1484, bytes((p[0], self.known[p[0]][1])))
        if cmd == 0x1403:
            ok()
            if self.forgets:
                del self.known[p[0]]
            else:
                self.known[p[0]][1] = 0
            return self.say(0x1484, bytes((p[0], 0)))
        if cmd + 1 in self.v:  # a setting: keep it
            self.v[cmd + 1] = bytes(p)
            return ok()
        return no(2)
