# Scan Lab

An add-on page for [Jay's Tech Station](../../README.md) that points out the interesting signals around you, and the planes overhead.

<p>
  <img src="docs/flagged.png" width="49%" alt="The Flagged tab, with test signals">
  <img src="docs/planes.png" width="49%" alt="The Planes tab, with made-up planes">
</p>

## Install

```bash
cd ~/jays-tech-station && git pull && bash install.sh --with scan-lab
```

It shows up under **Wireless → Scan Lab**. Remove it with `bash addons/scan-lab/uninstall.sh`.

## What it does

- **Flagged:** checks every Wi-Fi network and Bluetooth device the Wardriving scanner hears for body cameras, plate readers, gunshot sensors, police and EMS gear, drones (with their Remote ID), camera glasses, trackers away from their owner, skimmer-style modules and hacking tools. Each flag has a score and a plain reason.
- **Planes:** what's flying near you, who owns it, how high and how fast. Police aircraft are matched against about 1,400 known ones, and planes going in circles are marked.
- **Map:** both on one map.
- **Alerts:** a notification for probable and strong flags, and for police or government planes within 5 miles.

It uses the same scanner as the Wardriving page, so it also works *during* a drive.

## What it can't do

- Hear gear that's silent, or that only uses the cell network.
- Catch most newer Flock cameras. They hid their Wi-Fi network in late 2025; hearing what's left needs monitor mode.
- Read drones that send Remote ID only over Wi-Fi. It reads the Bluetooth kind.
- Prove anything. A flag is a guess.

## Privacy

Scanning only listens. **Planes are off until you switch them on**, because that asks adsb.fi (or adsb.lol) over the internet, which shows them your IP address and a position rounded to about 1 km. Nothing you scan is uploaded. To know where you are without GPS it uses the same Wi-Fi lookup as the Wardriving page, with the same off switch.

## Tests

```bash
cd addons/scan-lab && python3 -m unittest discover tests
```

## License

GPL-3.0 (see [LICENSE](LICENSE)). Built on [RF Sentinel](https://github.com/CIS-C0/RFSentinel)'s research: see [NOTICE.md](NOTICE.md).
