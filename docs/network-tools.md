# Network tools

Two pages under **Wireless**, for your own home or office network.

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

Pick a network, optionally filter (DNS / TCP / UDP / ping / ARP, or one IP), and **Watch live** for a
running summary: packet and byte counts, top talkers, protocol mix, and the DNS names going by. It only
sees what reaches this computer — your own traffic and broadcasts — plus any device you're routing
through this PC on Network watch.

**Save a .pcap for Wireshark** records to `~/Documents/Captures/` (uses `tcpdump` if it's installed,
otherwise Tech Station writes the pcap itself). Open it in Wireshark for the full packet detail.

Both are read‑only and send nothing.
