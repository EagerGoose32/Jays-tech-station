"""Takes one packet apart for the sniffer's Packets tab: who sent it to whom, what kind it is, a plain-English
line about it, its layers, and the message inside if it wasn't encrypted. No GTK and no root in here, so it's
easy to test. It never raises: a damaged or cut-off packet just shows as much as could be read."""
import ipaddress
import re
import struct

PORTS = {
    20: "FTP", 21: "FTP", 22: "SSH", 23: "Telnet", 25: "Mail", 53: "DNS", 67: "DHCP", 68: "DHCP", 80: "HTTP", 110: "Mail",
    123: "Clock (NTP)", 137: "NetBIOS", 138: "NetBIOS", 143: "Mail", 443: "HTTPS", 445: "File sharing",
    554: "Video (RTSP)", 587: "Mail", 853: "Encrypted DNS", 993: "Mail (encrypted)", 995: "Mail (encrypted)",
    1883: "MQTT", 1900: "SSDP", 3478: "Call setup (STUN)", 5353: "mDNS", 5355: "LLMNR", 8080: "HTTP", 51820: "WireGuard"}
SCRAMBLED = {"HTTPS", "TLS", "QUIC", "SSH", "WireGuard", "Encrypted DNS", "Mail (encrypted)"}
DNS_TYPES = {1: "A", 2: "NS", 5: "CNAME", 6: "SOA", 12: "PTR", 15: "MX", 16: "TXT", 28: "AAAA", 33: "SRV", 41: "OPT",
             47: "NSEC", 64: "SVCB", 65: "HTTPS"}
DNS_ERRORS = {1: "bad question", 2: "server failed", 3: "no such name", 5: "refused"}
TLS_RECORDS = {20: "change cipher", 21: "alert", 22: "handshake", 23: "encrypted data"}
TLS_HELLOS = {1: "Client Hello", 2: "Server Hello", 4: "session ticket", 11: "certificate"}
ICMP = {0: "Ping reply", 3: "Can't be reached", 5: "Redirect", 8: "Ping", 11: "Ran out of hops"}
ICMP6 = {
    1: "Can't be reached", 2: "Packet too big", 3: "Ran out of hops", 128: "Ping", 129: "Ping reply",
    133: "Looking for a router", 134: "Router announcing itself", 135: "Who has this address?",
    136: "I have this address", 143: "Joining a group"}
DHCP = {1: "Discover: looking for a network", 2: "Offer", 3: "Request", 4: "Decline", 5: "Acknowledged", 6: "Refused",
        7: "Release", 8: "Inform"}
FLAGS = ((2, "SYN"), (16, "ACK"), (8, "PSH"), (1, "FIN"), (4, "RST"), (32, "URG"))
HTTP = re.compile(rb"(GET|POST|PUT|HEAD|DELETE|OPTIONS|PATCH|CONNECT|NOTIFY|M-SEARCH) \S+ HTTP/1|HTTP/1\.[01] \d{3}")


def mac(b):
    return ":".join(f"{x:02x}" for x in b)


def clean(b, most=300):
    """Bytes from the network, safe to put on one line."""
    text = b if isinstance(b, str) else b[:most * 4].decode("utf-8", "replace")
    return "".join(c if c.isprintable() else "·" for c in text)[:most]


def u16(b, i):
    return struct.unpack_from(">H", b, i)[0]


class Packet:
    """src, dst, sport, dport, kind, info, layers [(title, [(name, value)])], body (the message part), cut."""

    def __init__(self, frame, length=None):
        self.frame, self.length = frame, length or len(frame)
        self.cut = self.length > len(frame)
        self.src = self.dst = self.kind = self.info = ""
        self.proto, self.sport, self.dport = "", None, None
        self.body, self.layers = b"", []
        try:
            self._ethernet(frame)
        except (IndexError, struct.error, ValueError, RecursionError):
            self.info = (self.info + " (damaged or cut short)").strip()
        self.kind = self.kind or "Unknown"

    @property
    def talk(self):
        """The same for both directions of one conversation."""
        return self.layers and (self.proto, frozenset(((self.src, self.sport), (self.dst, self.dport))))

    @property
    def encrypted(self):
        return bool(self.body) and self.kind in SCRAMBLED

    def text(self):
        """The message as readable text, or '' if it's encrypted or isn't text."""
        if not self.body or self.encrypted:
            return ""
        t = self.body.decode("utf-8", "replace")
        good = sum(c.isprintable() and c != "\ufffd" or c in "\r\n\t" for c in t)
        if good < len(t) * 0.85:
            return ""
        return "".join(c if c.isprintable() or c in "\n\t" else "" if c == "\r" else "·" for c in t)

    def _add(self, title, *facts):
        self.layers.append((title, [(k, str(v)) for k, v in facts if v not in ("", None)]))

    # ------------------------------------------------------------ the outside layers
    def _ethernet(self, f):
        self.src, self.dst = mac(f[6:12]), mac(f[0:6])
        et, i, vlan = u16(f, 12), 14, None
        if et == 0x8100:
            vlan, et, i = u16(f, 14) & 0xFFF, u16(f, 16), 18
        if any(f[0:12]):  # a VPN's packets have no Ethernet part (the engine fills in zeros)
            to = f"{self.dst} (everyone)" if f[0:6] == b"\xff" * 6 else self.dst + (" (a group)" if f[0] & 1 else "")
            self._add("Ethernet: the hop on your network", ("From", self.src), ("To", to), ("VLAN", vlan))
        if et == 0x0800:
            self._ipv4(f, i)
        elif et == 0x86DD:
            self._ipv6(f, i)
        elif et == 0x0806:
            self._arp(f[i:])
        else:
            self.kind = {0x888E: "Wi-Fi login (EAPOL)", 0x88CC: "LLDP"}.get(et, 
                                                                                   f"Type 0x{et:04x}" if et > 1500 else "LLC")
            self.body = f[i:]

    def _arp(self, b):
        op, smac = u16(b, 6), mac(b[8:14])
        sip, tip = (str(ipaddress.IPv4Address(b[k:k + 4])) for k in (14, 24))
        self.kind, self.src, self.dst = "ARP", sip, tip
        self.info = f"Who has {tip}? Tell {sip}" if op == 1 else f"{sip} is at {smac}"
        self._add("ARP: matching addresses to devices", ("Kind", "question" if op == 1 else "answer"),
                  ("Sender", f"{sip} ({smac})"), ("About", tip))

    def _ipv4(self, f, i):
        size, proto, frag = (f[i] & 15) * 4, f[i + 9], u16(f, i + 6)
        self.src, self.dst = (str(ipaddress.IPv4Address(f[k:k + 4])) for k in (i + 12, i + 16))
        total = u16(f, i + 2)
        self._add("IPv4: the trip across the network", ("From", self.src), ("To", self.dst), ("Hops left (TTL)", f[i + 8]),
                  ("Size", f"{total or len(f) - i} bytes"))
        end = i + total if total else len(f)  # past that is only padding
        if frag & 0x1FFF:
            self.kind, self.info, self.body = "IP", "A later piece of a split-up packet", f[i + size:end]
            return
        self._inside(proto, f[i + size:end])

    def _ipv6(self, f, i):
        size, nxt = u16(f, i + 4), f[i + 6]
        self.src, self.dst = (str(ipaddress.IPv6Address(f[k:k + 16])) for k in (i + 8, i + 24))
        self._add("IPv6: the trip across the network", ("From", self.src), ("To", self.dst), ("Hops left", f[i + 7]),
                  ("Size", f"{size + 40} bytes"))
        end, i = i + 40 + size if size else len(f), i + 40
        while nxt in (0, 43, 44, 60):  # optional extras before the real contents
            later = nxt == 44 and u16(f, i + 2) >> 3
            nxt, i = f[i], i + (8 if nxt == 44 else (f[i + 1] + 1) * 8)
            if later:
                self.kind, self.info, self.body = "IP", "A later piece of a split-up packet", f[i:end]
                return
        self._inside(nxt, f[i:end])

    def _inside(self, proto, b):
        if proto == 6:
            self._tcp(b)
        elif proto == 17:
            self._udp(b)
        elif proto in (1, 58):
            self.kind = "ICMP" if proto == 1 else "ICMPv6"
            self.info = (ICMP if proto == 1 else ICMP6).get(b[0], f"Type {b[0]}")
            self._add(self.kind + ": network housekeeping", ("Kind", self.info), ("Code", b[1]))
            self.body = b[8:]
        else:
            self.kind = {2: "IGMP", 47: "GRE", 50: "IPsec", 89: "OSPF"}.get(proto, f"IP protocol {proto}")
            self.body = b

    def _tcp(self, b):
        self.proto = "TCP"
        self.sport, self.dport = u16(b, 0), u16(b, 2)
        seq, ack = struct.unpack_from(">II", b, 4)
        size, bits = (b[12] >> 4) * 4, b[13]
        flags = " ".join(n for bit, n in FLAGS if bits & bit)
        self.body = b[size:]
        self.kind = "TCP"
        self._add("TCP: the connection", ("From port", self._port(self.sport)), ("To port", self._port(self.dport)),
                  ("Flags", flags), ("Sequence", seq), ("Acknowledges", ack if bits & 16 else ""), ("Window", u16(b, 14)))
        if bits & 4:
            self.info = "Connection refused or cut off (RST)"
        elif bits & 2:
            self.info = "Yes, let's talk (SYN ACK)" if bits & 16 else "Asking to connect (SYN)"
        elif bits & 1:
            self.info = "Saying goodbye (FIN)"
        elif not self.body:
            self.info = "Got it (ACK)"
        else:
            self.info = f"{len(self.body)} bytes"
        if self.body:
            self._message()

    def _udp(self, b):
        self.proto = "UDP"
        self.sport, self.dport, size = u16(b, 0), u16(b, 2), u16(b, 4)
        self.body = b[8:size] if size >= 8 else b[8:]
        self.kind, self.info = "UDP", f"{len(self.body)} bytes"
        self._add("UDP", ("From port", self._port(self.sport)), ("To port", self._port(self.dport)))
        if self.body:
            self._message()

    @staticmethod
    def _port(n):
        return f"{n} ({PORTS[n]})" if n in PORTS else n

    # ------------------------------------------------------------ the message
    def _message(self):
        b, ports, udp = self.body, (self.dport, self.sport), self.proto == "UDP"
        name = next((PORTS[p] for p in ports if p in PORTS), None)
        if udp and name in ("DNS", "mDNS", "LLMNR"):
            self.kind = name
            self._dns(b)
        elif name == "DNS" and len(b) > 14:  # over TCP it starts with its length
            self.kind = name
            self._dns(b[2:])
        elif udp and name == "DHCP":
            self.kind = name
            self._dhcp(b)
        elif HTTP.match(b):
            self.kind = "SSDP" if name == "SSDP" else "HTTP"
            self._http(b)
        elif not udp and len(b) > 5 and b[0] in TLS_RECORDS and b[1] == 3:
            self.kind = "TLS"
            self._tls(b)
        elif udp and 443 in ports:
            self.kind, self.info = "QUIC", f"Encrypted web traffic, {len(b)} bytes"
            self._add("QUIC: encrypted", ("Contents", "scrambled, can't be read"))
        elif b[:4] == b"SSH-":
            self.kind, self.info = "SSH", clean(b.split(b"\n")[0])
        elif name:
            self.kind = name
            line = next((x for x in self.text().splitlines() if x.strip()), "")
            self.info = f"Encrypted, {len(b)} bytes" if self.encrypted else clean(line, 160) or self.info

    def _http(self, b):
        head = b.split(b"\r\n\r\n")[0].split(b"\r\n")
        facts = [clean(x, 500).partition(": ") for x in head[1:40]]
        host = next((v for k, _c, v in facts if k.lower() == "host"), "")
        first = clean(head[0], 200)
        self.info = first + (f"  ({host})" if host and self.kind == "HTTP" else "")
        self._add("HTTP: a web message, not encrypted" if self.kind == "HTTP" else "SSDP: devices finding each other",
                  ("First line", first), *[(k, v) for k, _c, v in facts])

    def _tls(self, b):
        what, name = TLS_RECORDS[b[0]], ""
        if b[0] == 22:
            what = TLS_HELLOS.get(b[5], "handshake (encrypted)")
            if b[5] == 1:
                name = self._server_name(b)
        self.info = (f"{what} for {name}" if name else what[0].upper() + what[1:]) + ("" if name else f", {len(b)} bytes")
        self._add("TLS: encrypted", ("Step", what), ("Site", name),
                  ("Contents", "scrambled, can't be read" if b[0] == 23 else ""))

    @staticmethod
    def _server_name(b):
        """The site's name, which is sent before the encryption starts."""
        try:
            i = 44 + b[43]
            i += 2 + u16(b, i)
            i += 1 + b[i]
            end, i = i + 2 + u16(b, i), i + 2
            while i + 4 <= min(end, len(b)):
                kind, size = u16(b, i), u16(b, i + 2)
                if kind == 0:
                    return clean(b[i + 9:i + 9 + u16(b, i + 7)], 253)
                i += 4 + size
        except (IndexError, struct.error):
            pass
        return ""

    def _dhcp(self, b):
        opts, i = {}, 240
        while i + 1 < len(b) and b[i] != 255:
            if b[i] == 0:
                i += 1
                continue
            opts[b[i]] = b[i + 2:i + 2 + b[i + 1]]
            i += 2 + b[i + 1]
        ip4 = lambda v: ", ".join(str(ipaddress.IPv4Address(v[k:k + 4])) for k in range(0, len(v) // 4 * 4, 4))  # noqa: E731
        kind, host = DHCP.get((opts.get(53) or b"\0")[0], "message"), clean(opts.get(12, b""), 80)
        self.info = kind + (f" ({host})" if host else "")
        self._add("DHCP: joining the network", ("Kind", kind), ("Device name", host), ("System", clean(opts.get(60, b""), 80)),
                  ("Address given", ip4(b[16:20]) if any(b[16:20]) else ""), ("Address wanted", ip4(opts.get(50, b""))),
                  ("Router", ip4(opts.get(3, b""))), ("DNS servers", ip4(opts.get(6, b""))))

    def _dns(self, b):
        def name(i, hops=0):
            labels = []
            while b[i]:
                n = b[i]
                if n & 0xC0:
                    if hops > 8:
                        raise ValueError
                    rest = name((n & 0x3F) << 8 | b[i + 1], hops + 1)[0]
                    return ".".join(labels + [rest]), i + 2
                labels.append(clean(b[i + 1:i + 1 + n], 63))
                i += n + 1
                if len(labels) > 40:
                    raise ValueError
            return ".".join(labels), i + 1

        flags, i, asked, got = u16(b, 2), 12, [], []
        answer = bool(flags & 0x8000)
        try:
            for _ in range(min(u16(b, 4), 10)):
                n, i = name(i)
                asked.append(f"{n} ({DNS_TYPES.get(u16(b, i), u16(b, i))})")
                i += 4
            for _ in range(min(u16(b, 6) + u16(b, 8) + u16(b, 10), 30)):
                n, i = name(i)
                t, size = u16(b, i), u16(b, i + 8)
                i += 10
                v = b[i:i + size]
                if len(v) < size:
                    break
                if t in (1, 28) and size in (4, 16):
                    val = str(ipaddress.ip_address(v))
                elif t in (2, 5, 12):
                    val = name(i)[0]
                elif t == 33:
                    val = f"{name(i + 6)[0]}, port {u16(v, 4)}"
                elif t == 16:
                    val = clean(b" ".join(self._strings(v)), 200)
                else:
                    val = f"{size} bytes"
                if t != 41:
                    got.append((n, DNS_TYPES.get(t, t), val))
                i += size
        except (IndexError, struct.error, ValueError):
            pass
        wrong = DNS_ERRORS.get(flags & 15, "") if answer else ""
        about = ", ".join(asked[:3]) or ", ".join(dict.fromkeys(n for n, _t, _v in got[:3]))
        if answer:
            self.info = f"Answer: {about}" + (f" → {wrong}" if wrong else f" → {got[0][2]}" if got else " → nothing")
        else:
            self.info = f"Looking up {about}"
        self._add(f"{self.kind}: looking up names", ("Kind", "answer" if answer else "question"), ("Problem", wrong),
                  *[("Asked for", a) for a in asked], *[(f"{n} ({t})", v) for n, t, v in got])

    @staticmethod
    def _strings(v):
        i = 0
        while i < len(v):
            yield v[i + 1:i + 1 + v[i]]
            i += v[i] + 1


def hexdump(b, most=2048):
    """Offset, bytes, and the letters they make: the classic view."""
    return "\n".join(f"{i:04x}  {b[i:i + 8].hex(' '):<23}  {b[i + 8:i + 16].hex(' '):<23}  "
                     + "".join(chr(c) if 32 <= c < 127 else "." for c in b[i:min(i + 16, most)])
                     for i in range(0, min(len(b), most), 16))


def read_pcap(path, most=20000):
    """Yield (when, frame, original_length) from a classic .pcap (what this app and tcpdump write). Tolerates a
    cut-off file. Raises ValueError on something that isn't a classic pcap (e.g. the newer pcapng)."""
    with open(path, "rb") as f:
        head = f.read(24)
        if len(head) < 24:
            raise ValueError("That file is too short to be a capture.")
        magic = head[:4]
        if magic in (b"\xa1\xb2\xc3\xd4", b"\xa1\xb2\x3c\x4d"):
            end = ">"
        elif magic in (b"\xd4\xc3\xb2\xa1", b"\x4d\x3c\xb2\xa1"):
            end = "<"
        else:
            raise ValueError("Not a .pcap file (if it's a .pcapng, re-save it as pcap).")
        link = struct.unpack(end + "I", head[20:24])[0]
        n = 0
        while n < most:
            rec = f.read(16)
            if len(rec) < 16:
                break
            sec, usec, incl, orig = struct.unpack(end + "IIII", rec)
            data = f.read(min(incl, 262144))
            if len(data) < incl:  # last record cut short
                if data:
                    yield (sec + usec / 1e6, _as_ethernet(data, link), orig)
                break
            yield (sec + usec / 1e6, _as_ethernet(data, link), orig)
            n += 1


def _as_ethernet(frame, link):
    """pcap link type 1 is already Ethernet; 101/12/14 are bare IP, so give them an empty Ethernet header."""
    if link == 1 or not frame:
        return frame
    if link in (101, 12, 14):
        return bytes(12) + (b"\x86\xdd" if frame[0] >> 4 == 6 else b"\x08\x00") + frame
    return frame
