# Scan Lab

An add-on page for [Jay's Tech Station](../../README.md) that points out the interesting signals around you, and the planes overhead.

<p>
  <img src="docs/flagged.png" width="49%" alt="The controls: pick the adapters, monitor mode, planes">
  <img src="docs/monitor.png" width="49%" alt="Flagged signals in monitor mode (test signals)">
</p>
<p>
  <img src="docs/planes.png" width="49%" alt="The Planes tab, with made-up planes">
</p>

## Install

```bash
cd ~/jays-tech-station && git pull && bash install.sh --with scan-lab
```

It shows up under **Wireless → Scan Lab**. Remove it with `bash addons/scan-lab/uninstall.sh`.

## What it does

- **Around you:** every Wi-Fi network and Bluetooth device it hears, sorted live by type (phones, cars, TVs, smart home, open Wi-Fi…) with anything flagged at the top. Types go by names and makers, so they're good guesses. A full list with every address is one click away.
- **Flagged:** checks every Wi-Fi network and Bluetooth device the Wardriving scanner hears for body cameras, plate readers, gunshot sensors, police and EMS gear, drones (with their Remote ID), camera glasses, trackers away from their owner, skimmer-style modules and hacking tools. Each flag has a score and a plain reason. Ordinary gear isn't flagged, so an empty list is normal: the page shows how many networks and devices it's hearing, and says so if a radio has gone quiet.
- **Planes:** what's flying near you, who owns it, how high and how fast. Police aircraft are matched against about 1,400 known ones, and planes going in circles are marked.
- **Adapters:** pick which Wi-Fi card and Bluetooth adapter to listen with. Switches right away, even mid-scan.
- **Monitor mode:** see below.
- **Map:** both on one map.
- **Sorting:** surest first, strongest signal, type, newest or name.
- **Alerts:** a notification for probable and strong flags, and for police or government planes within 5 miles.

It uses the same scanner as the Wardriving page, so it also works *during* a drive.

## What it can't do

- Hear gear that's silent, or that only uses the cell network.
- Catch most newer Flock cameras *without* monitor mode. They hid their Wi-Fi network in late 2025.
- Prove anything. A flag is a guess.

## Monitor mode

Flip **Monitor mode** on and the Wi-Fi card stops being a network card and becomes an ear. It hops across the channels and hears what a normal scan can't:

- the "any networks here?" calls that quiet **Flock cameras** still make
- **drones** that send their Remote ID over Wi-Fi
- **deauth attacks**: somebody kicking devices off a network

You need a card whose driver supports it (the switch is greyed out if yours doesn't). Developed with MediaTek MT7921 USB adapters like the ALFA AWUS036AXM / AXML in mind.

**Staying online:** a card can't be online in monitor mode. If it's the one you're online with, Scan Lab asks, moves your internet to your other Wi-Fi card, and moves it back when you stop. With only one card it asks before taking you offline.

**What it reads:** only *management* frames, the messages Wi-Fi gear uses to announce itself. A filter in the kernel drops everyone's actual traffic before Tech Station sees it, and the network names phones ask for are never kept. It doesn't send, capture passwords or join anything.

**If it hears nothing:** some kernels have been reported to break monitor mode on the MT7921 ([one report](https://bbs.archlinux.org/viewtopic.php?id=311012)). Scan Lab says so after 25 seconds of silence; switch monitor mode off to scan normally. Using the *other* Bluetooth adapter can help too, since an adapter's Wi-Fi and Bluetooth share one USB plug.

**One quirk:** the MT7921 driver gives off [a faint blip](https://ratatoskr.run/linux-mediatek/2026/05/15794641) when it changes channel in monitor mode, so it isn't perfectly silent.

**Card stuck?** If the PC crashes mid-scan, a "Put it back to normal" button shows up on the page.

## Privacy

Scanning only listens. **Planes are off until you switch them on**, because that asks adsb.fi (or adsb.lol) over the internet, which shows them your IP address and a box about 15 miles wide that you're somewhere inside. Nothing you scan is uploaded. Mark your spot once and it recognises the place by its Wi-Fi from then on, all on this PC. Asking online about a place it doesn't know is off by default.

## Tests

```bash
cd addons/scan-lab && python3 -m unittest discover tests      # rules, planes, frame reading
cd ../.. && python3 -m unittest discover tests                # the monitor mode engine
```

## License

GPL-3.0 (see [LICENSE](LICENSE)). Built on [RF Sentinel](https://github.com/CIS-C0/RFSentinel)'s research: see [NOTICE.md](NOTICE.md).
