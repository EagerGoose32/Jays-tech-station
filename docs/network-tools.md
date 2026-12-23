# Network tools

Three pages under **Security**, for your own home or office network.

## Network watch — who's on my Wi‑Fi, and bandwidth

**Scan the network** lists every device: IP, MAC, maker (from the MAC), and a name (hostname, or one
you type). This is read‑only.

**Measure bandwidth** and **Pause / Slow down** need you to confirm *This is my network* first. Tech
Station remembers it by the router's MAC address, and **refuses on anything that looks like public or
guest Wi‑Fi** (captive portal, open network, "guest"/"xfinity"/… names).

How it works: to see or limit another device's traffic, that device has to pass through this PC, so
Tech Station tells the device "I'm the router" and the router "I'm the device" (ARP) — only for the
devices you're managing, only on your subnet, never the router or this PC. **Pause** drops that
device's traffic; **Slow down** caps its speed. When you press **Stop measuring** (or close the app) it
puts everyone's ARP back.

This is a real man‑in‑the‑middle of your own LAN. It's exactly what your router's parental controls and
apps like NetCut do, and it's fine on a network you run. Pointing it at a network you don't control is
snooping and, in most places, illegal — which is why the confirmation and the public‑Wi‑Fi refusal are
there. Nothing is ever uploaded.

## Packet sniffer

Pick a network, optionally filter (DNS / TCP / UDP / ping / ARP, or one IP), and press **Watch live**.

**Devices** lists everything the PC hears on the network. Sort by **privacy risk**, device type, signal strength,
traffic, name, maker, address or newest (the *Sort by* box, or click a column header; **Reverse** flips it), show one
type only, or search. Click a device to see *why* it got its score.

**Sites** lists where the traffic goes: ad and tracking companies, devices reporting home to their maker, and
anything unencrypted come first. Sortable the same way.

**Traffic** has the raw numbers: top talkers, DNS names, protocols.

**Packets** reads the packets themselves, for looking into your own network. It's off until you switch on **This is my
own network** in that tab. The switch is the only check: Tech Station doesn't test which network you're on, and it stays
how you left it, even on a different network or after a restart. So switch it off before you use the sniffer somewhere
that isn't yours. Then:

- Click a packet to see it **Explained** layer by layer, its **Message** if it wasn't encrypted, and its **Raw bytes**.
- **Only this conversation** shows both sides of that packet's connection, with the messages in one piece.
- Search looks at addresses, kinds and the words inside.
- HTTPS, VPNs and other encrypted traffic stay closed. You see who and how much, and often the site's name.
- It lists up to 120 packets a second, the first 2 KB of each, and keeps the newest 3,000 in memory. Past that it tells you
  how many it skipped. Use a filter, or a .pcap, when you need every one.
- Unencrypted traffic can include passwords. Nothing is saved, and switching it off clears the list.

How the scores work: they add up clues, such as "it's a camera", "talks to 4 ad services", "its site lookups aren't
encrypted", "tells the whole network its owner's name". Under 25 is Low, 50 and up is High. They're a judgement to
help you look in the right place, not proof of anything.

What it can't show:

- **Signal** only appears for your router and for devices on this PC's own hotspot. Wi-Fi doesn't reveal how strongly
  other devices come in. (The Scan Lab add-on shows it for everything on the air.)
- Other devices' sites, unless their traffic runs through this PC (Network watch, or your hotspot). Otherwise you
  only see what they announce to everyone.
- What's inside anything, unless you switch on Packets. The other tabs only read names and count bytes.

**On a VPN?** Pick the *VPN* network to see your own sites, and the Wi-Fi card to see the devices around you. On the
card, your own traffic is one encrypted tunnel.

**Save a .pcap for Wireshark** records to `~/Documents/Captures/` (uses `tcpdump` if it's installed, otherwise Tech
Station writes the pcap itself). Unlike the lists, a .pcap holds the packets themselves, so be careful who you send it to.

It sends nothing and uploads nothing.

## Security scan

Look-only security tools for a network you own or are allowed to test. The whole page is locked behind one checkbox —
*I own these systems, or I have written permission to test them.* That box is the only gate: Tech Station doesn't test
which network you're on, and it stays how you left it, even after a restart. It's an authorization check, not a
liability disclaimer — the thing that actually matters is whether you're allowed to test the target, and only you know
that. Everything here connects and reads; nothing logs in, guesses passwords, or sends an exploit.

**Scan ports** finds what's listening — on everything on your network, on your public address (this one asks an outside
server for your address, and a home router usually hides what's behind it), or on a specific address you type. It names
each service from its port and banner, and flags the ones worth a look: plaintext services (Telnet, FTP, plain HTTP)
and things you rarely want reachable (RDP, VNC, exposed databases, SMB). It runs a full **connect** scan — no admin
rights, works everywhere, and the target logs it as a normal connection. The Method box explains the quieter scans
(half-open SYN, stealth FIN) and what they'd cost; those need nmap and admin rights, which this build doesn't drive.

**Encryption (TLS)** opens a secure connection to a site or one of your own https devices and reports the protocol,
cipher and certificate: expired, self-signed, name mismatch, weak protocol, or expiring soon.

**My Wi-Fi** reads the security of the network this PC is on: open, WEP (broken), old WPA, TKIP, or WPA2/WPA3.

Scanning or probing systems you don't own or aren't allowed to test is illegal in most places. A checkbox doesn't
change that — it just records that the choice, and the responsibility, are yours.
