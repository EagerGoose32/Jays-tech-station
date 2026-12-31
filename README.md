# Jay's Tech Station

A single desktop app for managing a Linux PC, checking your network and hardware, running local media, and handling repair jobs without living in the terminal.

- **System**: health logs, drives, backups, power, displays, and GPU switching
- **Wireless**: Wi-Fi hotspot, channel scanner, Bluetooth, wardriving, and signal scanning
- **Hardware**: audio/headphones, mouse, keyboard, PS4 controller, capture cards, Android phone, Wear OS watch, VR headset, Flipper Zero
- **Media**: local music, Kodi movies and shows, and [a 2003-style TV simulator](#the-tv) with controller support
- **Repair kit**: customer check-in to invoice, Ventoy toolkit syncing, and verified data transfers

Everything is labeled with what it actually does, destructive actions ask for confirmation first, and once it's installed you don't need the terminal for day-to-day use.

![Home: what's playing, what's connected, your pins, and a door to each category](docs/screenshots/home.png)

> Built and tested daily on **Linux Mint 22 (Cinnamon)**. Should work on Ubuntu, Zorin, Pop!_OS, and other Debian/Ubuntu-based distros. On other distros the app still runs, but the installer relies on `apt` for packages.

---

## The TV

The TV tab simulates a cable box and CRT set from around 2003, turning your local movies and shows into live-scheduled channels. Turn it on and you drop straight into whatever is currently airing.

![The TV tab: a cartoon on channel 4, with subtitles and the channel's logo in the corner](docs/screenshots/tv.png)

- **Auto-generated channels**: Cartoons, Comedy, Drama, The Mob, Movies, Late Night (horror), plus dedicated channels for your biggest shows. In **TV setup** you can toggle channels, limit shows to specific seasons, add channels by show or network, and reorder the lineup.
- **Weather channel**: local conditions, hourly forecast, nearby towns, and a 7-day outlook modeled after mid-2000s cable weather, backed by smooth jazz or your own music. Other channels chime with a brief overlay when rain or snow is approaching. Enable weather at the top of Home to activate both.
- **Optional live news (channel 3)**: News 12, FOX 5, or CBS New York with live captions, Al Jazeera (English/Arabic), or any free stream URL you paste in. You can also switch it to headline text paired with NPR or WNYC live radio, which serves as a fallback if a station blocks your VPN.
- **Weather & breaking alerts**: off by default. When enabled, severe weather warnings for your area interrupt the current show with live news; pressing ○ returns you to the exact timestamp. Not a replacement for phone emergency alerts.
- **Custom channels**: filter by genre, year, runtime, network, and more, or create custom tags (like a mood) and check off matching titles.
- **Persistent schedule**: blocks air at consistent times each day and advance sequentially through episodes, even when the app is closed. The guide shows what's on now and next; jump to an upcoming slot or set a reminder.
- **Calendar & news tie-ins**: airs holiday episodes around Christmas and Halloween. If enabled, it can also match library entries to headlines from the past 30 days (for example, AI news pulling up rogue-machine episodes) or trigger episodes based on rules you define. The guide marks those slots with `TODAY` and the reason.
- **Retro presentation**: static between channels, green cable-box digits, corner logos (customizable), VCR tracking stripes during fast-forward, power-on click/hum audio, and ambient glow.
- **Modern playback controls**: pause, rewind, skip shows, or restart from the beginning.
- **On-screen menu**: collapsible lists for subtitles, sleep timer, picture presets (from clean Movie mode down to worn-out CRT sliders), audio processing (voice clarity, late-night compression, bass, lip sync), and channel toggles.
- **Subtitles**: reads embedded tracks or external files with customizable size and color. Includes automatic audio-based sync correction when captions drift, plus optional lookup to download missing subtitles locally or mux them into the file.
- **Couch support**: full-screen layout mapped to a game controller, with a sleep timer that gradually fades audio before shutting off.

<p>
  <img src="docs/screenshots/tv-weather.png" width="49%" alt="The weather channel: the next 7 days, on a TV from 2003">
  <img src="docs/screenshots/tv-guide.png" width="49%" alt="The TV guide: what is playing, and what is on now and next on every channel">
  <img src="docs/screenshots/tv-menu.png" width="49%" alt="The TV's own menu, over a cartoon: lists that fold for subtitles, picture, sound and channels, with the buttons at the bottom">
  <img src="docs/screenshots/tv-forward.png" width="49%" alt="Fast forward, with stripes over the picture like a VCR">
  <img src="docs/screenshots/tv-channel.png" width="49%" alt="Making a channel: horror or mystery, from 1989 or before, with the mood weird">
</p>

<details>
<summary><b>The remote</b>: controller and keyboard</summary>

| | Controller | Keyboard |
|---|---|---|
| Switch it on | ✕ | Enter |
| Change the channel | ▲ ▼ | ▲ ▼, or type its number |
| Volume | ◀ ▶ | ◀ ▶, M for mute |
| Guide | △ | Enter or G |
| In the guide: play it now / remind me | ✕ / □ | Enter / R |
| Menu | □ | O |
| Pause | ✕ | Space |
| Next show / back to the beginning | R1 / L1 | N / P |
| Fast forward / rewind | right stick ▶ / ◀ (a flick is 10 seconds), or hold R1 / L1 | L / J (10 seconds) |
| What's on | □ (at the top of the menu) | I |
| Start it over | hold □ | R |
| Last channel | hold △ | Tab |
| Subtitles | □, first line | S |
| Full screen | OPTIONS | F11 |
| See the buttons on the screen | □, then Show the controls | O, then Show the controls |
| Off | hold ○, or ○ twice | Q, or Esc twice |

Mouse controls work directly on the TV bezel, cable box, guide, and menu.

</details>

**Requirements:** Your local movies and shows need to be indexed in [Kodi](https://kodi.tv) so the TV can pull metadata, genres, and descriptions. The installer grabs Kodi if it isn't installed. Open Kodi once, go to **Videos → Files → Add videos…**, pick your folder, and set the content type. After that, new files sync automatically into Kodi, Home, and the TV guide. The built-in TV plays files directly without Kodi open, and channel playback never alters your actual watch progress. No media is included.

---

## What's inside

Pages follow the layout on **Home**, where you can reorder categories, rename them, pin favorites, or hide unused sections.

Clicking a category expands its pages below it. The top strip shows **now playing** (album art, controls, heart/star ratings for shuffling later) pulled from Spotify, browsers, or most desktop players. When nothing is playing, it displays albums from your local music folder. Below that are connected Bluetooth and USB audio devices with battery levels, quick connect toggles, and ANC/transparency controls for [supported headphones](docs/headphone-drivers.md), including multipoint device switching.

Scrolling down shows your [Kodi](https://kodi.tv) library: **Keep watching**, **on TV now**, shows, and movies with posters and descriptions. Selecting one opens it in [the TV](#the-tv) at your last timestamp and returns you to Home when finished. A toggle in Settings lets you launch videos in Kodi instead.

![Further down on Home: what's on TV now, your shows and your movies](docs/screenshots/home-watch.png)

Home also includes quick PC controls for volume, brightness, night light, display presets (Movie, Night, Gaming, Quiet), custom app/folder shortcuts (**＋ Add**), and eject buttons for plugged-in USB drives. Every widget can be toggled in Settings, and launch history isn't logged.

Title bar tabs:

- **Media**: large now-playing cover art, local album shelf, Kodi movie/show posters, and quick access to installed players and media drives. **Dim the lights** expands the cover, track info, and clock full-screen.
- **TV**: your local library scheduled as 2003-style cable channels. [Details above](#the-tv).
- **Lab**: nearby Wi-Fi signal strength, an inventory of your hardware (Flipper Zero, USB Wi-Fi adapters, VR headsets, phones, controllers, ESP32/Arduino boards, SDR sticks, or custom entries), quick links to scanning/tinkering pages, last drive check results, and copyable PC specs for troubleshooting.
- **Ask** (optional): connects to [Claude Code](https://code.claude.com/docs/en/setup) using your own Anthropic login. Answers questions and searches the web using only what you type or attach, with no file or command access. Tech Station isn't affiliated with or endorsed by Anthropic.

<p align="center">
  <img src="docs/screenshots/media.png" width="49%" alt="Media: the song with a big cover, and six albums to pick from">
  <img src="docs/screenshots/lab.png" width="49%" alt="Lab: all your gear in one place, what your last drive found, and pages for tinkering">
</p>

Home's header includes a rotating daily note (click to toggle Sun Tzu quotes) and optional weather data from [MET Norway](https://api.met.no/) ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)), with town search via [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors and weather-channel town data from [GeoNames](https://www.geonames.org/) (CC BY 4.0).

Press **F11** (or OPTIONS on a controller) for full-screen couch mode. Any controller button while the window is focused activates ring navigation and hides the mouse cursor until you move it (D-pad to navigate, ✕ to select, ○ to go back). Text inputs point to **Phone Keys** so you can type from your phone. Input is ignored whenever another app is in front.

Accessibility toggles in Settings cover larger text, high contrast, and reduced motion/flicker, alongside proper screen-reader labels for controls.

### System

| Page | What it does |
|---|---|
| **Health** | Parses system logs to summarize recent issues (OOM kills, drive errors, overheating, crashes, failed services, unclean shutdowns) with suggested fixes. Shows live CPU/GPU/drive temperatures with a **1-hour graph** (click any timestamp to see active processes), flags throttling (thermal, power, or manual), and warns before RAM fills up. **Over time** tracks cooling degradation and drive wear; **Checkup** runs a 3-minute stability and thermal test. Includes toggles for **zram** and **earlyoom**. |
| **Drives** | Free space and SMART status for all drives. Warns before the root partition fills up and identifies the largest directories (Timeshift snapshots, Steam, AI models, Trash, etc.), plus auto-mount options for internal drives. USB tools include speed testing, **fake-capacity checks**, ISO writing, **Ventoy** multi-boot creation, formatting, **certified wiping**, and **ddrescue** imaging with a live map. |
| **Backups** | Timeshift system snapshots and automated versioned file backups triggered when a designated USB drive is plugged in. |
| **Power & restart** | Power profiles, CPU turbo/frequency limits, sleep/lid behavior, and battery health. **Restart into…** handles one-time reboots into Windows (normal or Safe Mode) or BIOS/UEFI, reverting to Linux on the next boot. |
| **Display & graphics** | Resolution, refresh rate, rotation, brightness, night light, color profiles, and presets with a 15-second auto-revert safety timer. **Graphics** tab supports NVIDIA + Intel/AMD laptops with GPU mode switching, per-app offload launching, live GPU stats, and tearing fixes. |

<p>
  <img src="docs/screenshots/health.png" width="49%" alt="Health: what went wrong, and what to do about it">
  <img src="docs/screenshots/health-details.png" width="49%" alt="Health: which apps were behind a moment on the graph, sensors, and an app that keeps growing">
</p>
<p>
  <img src="docs/screenshots/health-time.png" width="49%" alt="Health over time: cooling and drive wear, month to month">
  <img src="docs/screenshots/health-checkup.png" width="49%" alt="The 3-minute checkup, compared with last month's">
</p>
<p>
  <img src="docs/screenshots/drives.png" width="49%" alt="Drives page">
  <img src="docs/screenshots/display.png" width="49%" alt="Display and graphics: presets, screens and brightness">
</p>

More details: **[docs/health.md](docs/health.md)**.

### Wireless

| Page | What it does |
|---|---|
| **Wi-Fi** | **Hotspot** tab shares your PC's connection with a join QR code. **Connection** tab (via the Wi-Fi Hub add-on) swaps between built-in and USB adapters with live signal meters. **Channels** tab maps nearby congestion with a signal-walk view. |
| **Bluetooth** | Manage connections, status, batteries, pairing, renaming, forgetting, and switching between built-in and USB adapters, with clear error reasons when connections fail. |
| **Wardriving** | Passive Wi-Fi and Bluetooth mapping using phone GPS, WiGLE export/upload, and a Gadgets view showing nearby earbud/phone battery broadcasts. |
| **Scan Lab** (add-on) | Scores and labels nearby broadcasts matching body cameras, license plate readers, drones, trackers, and police gear. Includes a live overhead aircraft list/map highlighting police aircraft. **Monitor mode** (with a supported adapter) listens for quiet cameras, Wi-Fi drones, and deauth frames. |

<p>
  <img src="docs/screenshots/wifi-hotspot.png" width="49%" alt="Wi-Fi: your own hotspot, with a code to join">
  <img src="docs/screenshots/bluetooth.png" width="49%" alt="Bluetooth page: devices, battery, connect and disconnect">
  <img src="docs/screenshots/scan-lab.png" width="49%" alt="Scan Lab: flagged signals nearby (test signals)">
</p>

More details: **[addons/scan-lab](addons/scan-lab/README.md)**.

### Security

| Page | What it does |
|---|---|
| **Network watch** | Lists devices on your Wi-Fi (IP, MAC, vendor, hostname) with live bandwidth usage. On networks you confirm you own, lets you throttle or pause bandwidth hogs; refuses on public/guest Wi-Fi. |
| **Packet sniffer** | Lists visible devices and domains sorted by privacy risk, type, signal, traffic, or name (works alongside VPNs). On your own network, the **Packets** tab decodes individual packets into readable explanations (off by default). Read-only, with `.pcap` import/export for Wireshark. |
| **Security scan** | Passive/read-only checks behind an ownership confirmation box: open port scanning with risky/unencrypted service flags, TLS certificate inspection, and Wi-Fi security review. Does not log in or send exploits. |
| **Network safety** | Quick audit for café, hotel, and dorm Wi-Fi checking VPN status, captive portals, DNS tampering, evil-twin networks, firewall state, and open local ports, with one-click fixes. |
| **Encryption (PGP)** | GUI frontend for GnuPG: encrypt, decrypt, sign, verify, and manage keys (create, import, export, delete). Passphrases go directly to `gpg`. |
| **Wallet** | Generates or imports cryptocurrency recovery phrases and displays watch-only keys/addresses (Bitcoin, Ethereum, Litecoin, Dogecoin) using `bip_utils`. Strictly offline with no send/spend functions; saved wallets are GPG-encrypted on disk. |
| **Privacy** | Privacy score with prioritized fixes and toggles for Linux settings (firewall, MAC randomization, screen lock, recent files). **Going online** controls outbound access per feature with global **VPN only** or **never** switches. Uses nearby Wi-Fi for local positioning without remote lookups unless enabled, with a one-click clear button. |

<p>
  <img src="docs/screenshots/network-watch.png" width="49%" alt="Network watch: per-device bandwidth, pause and slow">
  <img src="docs/screenshots/sniffer.png" width="49%" alt="Packet sniffer: devices sorted by privacy risk">
</p>
<p>
  <img src="docs/screenshots/packets.png" width="49%" alt="Packet sniffer: one packet explained in plain English">
  <img src="docs/screenshots/pentest.png" width="49%" alt="Security scan: open ports and what's worth a look">
</p>
<p>
  <img src="docs/screenshots/safety.png" width="49%" alt="Network safety on a café's Wi-Fi">
  <img src="docs/screenshots/toolbox.png" width="49%" alt="Settings, Tools: what's installed, and updates">
</p>
<p>
  <img src="docs/screenshots/crypto.png" width="49%" alt="Encryption: an encrypted PGP message">
  <img src="docs/screenshots/wallet.png" width="49%" alt="Wallet: addresses from a well-known test phrase">
</p>

More details: **[docs/network-tools.md](docs/network-tools.md)** (Network watch, Packet sniffer, Security scan) and **[docs/crypto-and-tools.md](docs/crypto-and-tools.md)** (Encryption, Tools, Wallet).

### Devices

| Page | What it does |
|---|---|
| **Audio** | Output/input devices, per-app volume, JamesDSP/Easy Effects equalizer presets (or custom app launcher), and a **Codecs** view showing hardware chips, formats, and active Bluetooth codecs (SBC/AAC/aptX/LDAC). The **Headphones** tab controls ANC, transparency, EQ, multipoint, touch/call settings, and find-my-headphones (Sennheiser ACCENTUM/MOMENTUM supported; [add yours](docs/headphone-drivers.md)). Handles USB DACs/dongles with auto-switching and per-track sample rate matching. |
| **Mouse** | Pointer speed and acceleration for any mouse, plus DPI, buttons, and lighting for [supported drivers](#add-your-own-mouse-or-keyboard). |
| **Keyboard** | OpenRGB lighting setup, effects, and per-key painting, custom shortcuts (apps, text snippets, commands), system-wide key remapping/disabling (including in games), Caps Lock tweaks, and typing speed checks. |
| **Controller** (add-on) | PlayStation 4 controller customization via DS4 Hub (speaker, lightbar, keybinds, mouse mode). |
| **Capture card** | Low-latency preview, recording, and instant replay for HDMI capture cards. |
| **Phone** | USB Android management: screen mirroring, file/photo transfers, and a debloat list for disabling unused packages. |
| **Phone Keys** (add-on) | Turns an Android phone into a wireless keyboard and touchpad for the PC. |
| **Watch** | Wear OS management over Wi-Fi (Galaxy Watch, Pixel Watch, etc.): files, display/battery settings, apps, watch faces, and tiles. |
| **VR Headset** | Sideloading, mirroring, and clip grabbing for Meta Quest, Pico, and similar standalone headsets. |
| **Flipper Zero** | Battery, firmware, and microSD status, setup basics, and udev permission fixes for qFlipper. |
| **Android dev** | Gradle builds, logcat, app inspection, and device toggles. [Details below](#android-dev). |

<p>
  <img src="docs/screenshots/audio.png" width="49%" alt="Audio page: which codec your headphones are using">
  <img src="docs/screenshots/mouse.png" width="49%" alt="Mouse page: clickable mouse diagram">
</p>
<p>
  <img src="docs/screenshots/keyboard.png" width="49%" alt="Keyboard page: paint your keys">
  <img src="docs/screenshots/keyboard-keys.png" width="49%" alt="Keyboard page: shortcuts and key changes">
</p>
<p>
  <img src="docs/screenshots/headphones.png" width="49%" alt="Headphones: noise control and multipoint">
  <img src="docs/screenshots/watch.png" width="49%" alt="Watch page">
</p>

### Android dev

| Tab | What it does |
|---|---|
| **Build & install** | One-click build, install, and launch for Gradle projects with highlighted errors and copy-error output; standalone APK installs; wireless debugging pairing by code. |
| **Logs & crashes** | Live logcat filtered by app or system-wide, highlighted crashes with one-click copy, historical crash/ANR logs from the device, and full bug reports. |
| **App inspector** | Version, SDKs, install dates, RAM usage, runtime permission toggles, deep links/broadcasts, and pulling debug app databases/prefs to the PC. |
| **Device tools** | Toggles for taps, layout bounds, overdraw, animation scale, dark mode, font/display sizing, demo status bar, mock battery, Doze, port forwarding, screenshots, screen recording, and mirroring. |

<p>
  <img src="docs/screenshots/android-dev.png" width="49%" alt="App inspector">
  <img src="docs/screenshots/android-tools.png" width="49%" alt="Device tools">
</p>

### Repair kit

| Page | What it does |
|---|---|
| **Jobs** | Local-only repair tracker from check-in to pickup: intake sheet and claim ticket (phone condition photos, drop-off terms, QR code), BitLocker check, quotes/invoices with built-in house-call rules (free under X minutes / over $Y, minimum charge if declined), payment tracking, warranty countdown flagging comebacks, and a **Customers** database. |
| **Toolkit stick** | Syncs your ISO library to a Ventoy stick with SHA-256 verified update checks (Linux Mint, Ubuntu, SystemRescue). Runs read-only client diagnostics (drives, battery, BitLocker, boot time, startup items, Defender/malware, activation, driver errors, BSODs) for before/after reports, plus the 3-minute checkup from live Linux. |
| **Data transfer** | Copies a customer's user folder from an old PC to a new one, verifies every file against the source, and attaches a transferred-file summary to the job report. |

<p>
  <img src="docs/screenshots/jobs.png" width="49%" alt="A job with before/after and house-call rules">
  <img src="docs/screenshots/job-report.png" width="49%" alt="Printed job report with before &amp; after">
</p>

More details: **[docs/repair-kit.md](docs/repair-kit.md)**.

### Tech Station

| Page | What it does |
|---|---|
| **Settings** (gear icon, bottom of sidebar, or Ctrl+,) | Ten sections: **Look**, **Home**, **Tabs & page list** (drag-and-drop **Edit home**), **Media & TV**, **Startup & passwords**, **Notifications**, **Controller**, **Your data** (settings backup/restore), **Tools & add-ons** (manage external dependencies, security tools like Nmap/Wireshark, and browse Kali tools by category), and **Updates & about**. |

Press `Ctrl+K` to search settings across all pages.

<sub>Screenshots show the real app running on demo data.</sub>

---

## Install (about 5 minutes)

Requires Linux Mint, Ubuntu, or a similar Debian-based distro with internet access.

1. Open a terminal (`Ctrl` + `Alt` + `T`, or search *Terminal* in the app menu).
2. Clone the repo:
   ```bash
   git clone [https://github.com/EagerGoose32/Jays-tech-station.git](https://github.com/EagerGoose32/Jays-tech-station.git) ~/jays-tech-station
If git isn't installed, run sudo apt install git first, or use Code → Download ZIP and extract it to ~/jays-tech-station.
3. Run the installer:
cd ~/jays-tech-station && bash install.sh
Enter your password when prompted so it can install system packages and the privileged helper script. Optional add-ons are prompted during setup and can also be installed later.
4.Launch Jay's Tech Station from your app menu or system tray.

Update

​In Settings → Updates & about, click Check now or enable daily Check GitHub automatically. Available updates display their changelog and install via Update now while preserving settings. The last 3 changelogs remain cached offline.
​From the terminal:
cd ~/jays-tech-station && git pull && bash install.sh

Add-ons

​Install anytime from Settings → Tools & add-ons, or via flags:
bash install.sh --with wifi-hub      # swap between built-in Wi-Fi and a USB Wi-Fi adapter, live signal meters
bash install.sh --with ds4-hub       # PlayStation 4 controller: speaker, lights, keybinds, mouse mode
bash install.sh --with scan-lab      # flag police / surveillance / drone signals nearby, and see the planes overhead
bash install.sh --with phone-keys    # use your Android phone as a keyboard + touchpad

Phone Keys also requires the Android APK from the Releases page, or built locally from addons/phone-keys/android in Android Studio.
Add your own mouse or keyboard
​Keyboards: most RGB boards work via OpenRGB (managed from the Keyboard page). For custom hardware, see docs/keyboards.md and docs/examples/keyboard_driver_template.py, then place your file in ~/.config/jays-tech-station/keyboards/.

​Mice: drivers are standalone Python files placed in ~/.config/jays-tech-station/mice/ (click Look again on the Mouse page to load):
​Simple drivers: declare supported capabilities (DPI steps, polling rate, lighting, buttons) and implement read() and apply(). Tech Station generates the UI.
​Custom drivers: supply your own page widget (see app/mice/venus/ for a clickable diagram example).

​Check docs/mouse-drivers.md and docs/examples/mouse_driver_template.py. PRs for tested drivers are welcome.

Contributing

​The codebase is small, readable Python + GTK 3 with no build step. See CONTRIBUTING.md. Useful first PRs include mouse drivers, clearer UI strings, or fixes for other distributions.

​License

​MIT — see LICENSE. The DS4 Hub (addons/ds4-hub/) and Scan Lab (addons/scan-lab/) add-ons are GPL-3.0 (see their respective LICENSE files). Weather channel music is by Kevin MacLeod (CC BY 4.0); see app/music/CREDITS.md.

​Credits

​UtechSmart Venus protocol: based on Es00bac's MIT-licensed Venus Pro utility.
​Scan Lab detection rules and police aircraft list: RF Sentinel (GPL-3.0). Aircraft positions: adsb.fi and adsb.lol.
​Home icons: Lucide (ISC, parts MIT; see app/icons/LICENSE).
​Map tiles © OpenStreetMap contributors. Wi-Fi positions: beaconDB and WiGLE.