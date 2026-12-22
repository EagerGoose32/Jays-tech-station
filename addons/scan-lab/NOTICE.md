# Where this comes from

Scan Lab is GPL-3.0 (see LICENSE), unlike the rest of Tech Station (MIT), because it's partly a Python port of
**[RF Sentinel](https://github.com/CIS-C0/RFSentinel)** by CIS-C0 and contributors (GPL-3.0). Ported in December 2026 and changed:

| Here | From RF Sentinel |
|---|---|
| `scanlab/signatures.py` | the matching rules and scores (`SignatureEngine.kt`, `HackerWatch.kt`), evidence fusion, Remote ID decoder. Trimmed to what BlueZ and `iw` can hear, reworded |
| `scanlab/frames.py` | the deauth flood thresholds (`DeauthWatch.kt`) and the Flock probe rules. The frame parsing is written from the 802.11 format |
| `scanlab/planes.py` | the circling check and the police / government owner patterns (`PoliceAircraft.kt`). Owner patterns tightened |
| `scanlab/data/makers.tsv` | its MAC-prefix watchlist presets (global + US) and signature tables |
| `scanlab/data/law_enforcement.tsv` | its list of law-enforcement aircraft, unmodified. Built from the FAA Aircraft Registry (public domain) and Transport Canada's CCARCS (open data) |

RF Sentinel credits many of the rules to other projects, above all
[all-cameras-are-beacons](https://github.com/soyboi1312/all-cameras-are-beacons) (Apache-2.0), plus flock-you, SquachWatch,
SignalSweep, DeFlock, AirGuard and Fieldwatch. Its `docs/SIGNATURES.md` has the source of every rule.

Live plane positions come from [adsb.fi](https://adsb.fi/) (personal, non-commercial use) and [adsb.lol](https://adsb.lol/).
