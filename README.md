# Jay's Tech Station

**One friendly home for your Linux PC.** Look after it, plug things into it, and lean back with it, all in one window and in plain English instead of terminal commands.

- **Your PC**: health, drives, backups, power, screens and graphics
- **What's around it**: Wi-Fi and your own hotspot, Bluetooth, privacy and security checks
- **What you plug in**: headphones, mouse, keyboard, controller, Android phone, watch, VR headset, Flipper Zero
- **Your evenings**: your music, movies and shows, and [a TV from 2003](#the-tv) with channels made of them. You can run all of it with a game controller
- **Other people's PCs**: a repair kit, from check-in to invoice

It's made for people who are **new to Linux**: everything a button does is explained right next to it, anything risky asks first, and nothing needs a terminal after the install.

![Home: what's playing, what's connected, your pins, and a door to each category](docs/screenshots/home.png)

> Built and used daily on **Linux Mint 22 (Cinnamon)**. It should work on Ubuntu, Zorin, Pop!_OS and other Debian/Ubuntu-based systems. Other distros: the app runs, but the installer can only install packages with `apt`.

---

## The TV

**Remember when something was just *on*?** The TV tab is a set from around 2003, and its channels are made of the shows and movies you already have. No picking, no scrolling: switch it on and you land in the middle of something.

![The TV tab: a cartoon on channel 4, with subtitles and the channel's logo in the corner](docs/screenshots/tv.png)

- **Channels that make themselves**: Cartoons, Comedy, Drama, The Mob, Movies, Late Night for the scary ones, and one for each of your biggest shows. In **TV setup** you can switch them off, say what's on each of them down to the seasons, add one for any show or network, and put them in your own order.
- **A weather channel** with jazz, the way local weather looked on TV around 2005: right now, the next hours, the towns around you and the next 7 days, all day long. Or with your own music. And on any channel, a little chime and a note when rain or snow is on the way, and from when to when. Both are there once you turn on the weather at the top of Home.
- **Live news** on channel 3, if you switch it on: News 12, FOX 5 or CBS from New York with their live captions, Al Jazeera in English or Arabic, or the address of any free live stream near you. Or flip it to headlines with live news radio (NPR or WNYC), which is also what you get when the stations refuse your VPN.
- **We interrupt this program:** a dangerous weather warning for your town stops your show and goes to the live news, and ○ brings you back to the second it stopped. Off until you switch it on. It's no replacement for the alerts on your phone.
- **Channels you make**: old horror, short cartoons, whatever you haven't watched yet. Pick from genre, year, length, network and more, or make up variables of your own, like a mood, and tick which shows and movies are what.
- **A real schedule.** Everything has its time: the same kind of thing at the same hour every day, and shows go on with the next episode. It goes on while you're not watching, too. The guide shows what's on now and what's next. Go to something later and play it right away, or get a reminder when it starts.
- **It knows what day it is**: Christmas episodes at Christmas, Halloween ones in October. And if you switch it on, something of yours that goes with the last 30 days of news: AI gets machines that turn on people. Or say it yourself: play this episode when that happens. The guide says TODAY, and why.
- **It feels like one**: static between channels, a cable box with green digits, a logo in the corner (or your own), stripes over the picture when you fast forward, a click and a hum when it goes on, and a picture that lights the room.
- **But you can do what you couldn't in 2003**: pause, rewind, skip a show, or start it from the beginning.
- **Its own menu**, on its own screen, while the show goes on behind it. It's a few lists that fold, with every button along the bottom: subtitles, sleep timer, how the picture looks (from Movie to a worn-out tube, with sliders), how it sounds (clear voices, late night, bass, lip sync), and which channels there are.
- **Subtitles** from the video or your own files, in the size and color you like, and too early or late? It listens when people talk and lines them up by itself. An episode has none? It can look them up on the internet and keep them next to the video, or put them inside it (off until you switch it on).
- **Made for the couch**: your game controller is the remote, it fills the whole screen, and a sleep timer turns the sound down bit by bit and switches it off.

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

With the mouse, press the buttons on the set and the cable box, or click right on the guide and the menu.

</details>

**What you need:** your shows and movies in [Kodi](https://kodi.tv)'s library, as files on this PC or a drive plugged into it. That's where the TV gets their names, genres and descriptions. The installer gets Kodi if you don't have it. In there, once: Videos → Files → Add videos…, pick the folder, and say if it's movies or TV shows. After that, what's new on your drive gets into Kodi, Home and the TV guide by itself. The TV plays them itself, so Kodi doesn't have to be open, and what a channel plays never changes how far you are in a show. It doesn't come with anything to watch.

---

## What's inside

The pages are grouped the way they are on **Home**, the first thing you see. (You can drag them into your own order, rename the categories, pin what you use most, or hide what you don't.)

Click a category and its pages open below it. At the top is **what's playing**, with the cover, album and buttons, from Spotify, your browser or almost any other player. Give the song a heart or stars, and shuffle by them later. When nothing's on, a few albums from your own music folder wait there instead: click one to put it on. Below that is what's connected over Bluetooth or a USB sound cable, with battery levels, one-click connecting, and noise cancelling / transparency for [headphones that have a driver](docs/headphone-drivers.md). If those can be on two devices at once, you pick which ones right there too.

Your [Kodi](https://kodi.tv) library is there too. Keep going down: **Keep watching**, what's **on TV now**, your shows and your movies, with their posters and what they're about. Press one and [the TV](#the-tv) plays it from where you left off, with its guide and channels a button away, and you're back here when it's over. Would you rather have Kodi play them? That's a switch in Settings.

![Further down on Home: what's on TV now, your shows and your movies](docs/screenshots/home-watch.png)

Home is also a small hub for the rest of your PC: volume and brightness, night light and screen moods (Movie, Night, Gaming, Quiet), your own folders and apps (**＋ Add**), and USB drives with an Eject button while they're plugged in. Everything has its own switch in Settings, and nothing you open is written down.

A few tabs sit next to it in the title bar:

- **Media**: what's playing with a big cover, albums from your own shelf, the posters of your movies and shows (from Kodi), and the players and drives you have to watch with. **Dim the lights** turns the whole screen into the cover, the song and a clock.
- **TV**: your own shows and movies as TV channels, on a set from around 2003. [More above](#the-tv).
- **Lab**: the Wi-Fi around you with how strong each network is, and all your gear in one place, plugged in or not (Flipper Zero, USB Wi-Fi adapters, VR headsets, phones, controllers, ESP32 and Arduino boards, radio sticks, or anything else you add), next to your scanning and tinkering pages, what your last drive found, and your PC's specs to copy when you ask for help.
- **Ask** (only if you want it): ask Claude about your PC or an error. It runs [Claude Code](https://code.claude.com/docs/en/setup), Anthropic's program, which you install and sign in to yourself. It can answer and search the web, but not open your files or run anything. It only gets what you type and attach, and you can look at that first. Tech Station isn't made or endorsed by Anthropic.

<p align="center">
  <img src="docs/screenshots/media.png" width="49%" alt="Media: the song with a big cover, and six albums to pick from">
  <img src="docs/screenshots/lab.png" width="49%" alt="Lab: all your gear in one place, what your last drive found, and pages for tinkering">
</p>

The top of Home also has a kind word for the day (click it for Sun Tzu and friends on standing your ground instead) and, if you turn it on, your weather (from [MET Norway](https://api.met.no/), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/); town search by [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors, and the towns on the weather channel from [GeoNames](https://www.geonames.org/), CC BY 4.0).

**On the couch?** **F11** (or OPTIONS on a controller) makes it full screen, with everything as big as your screen allows. And it works with a **game controller**: press any button while its window is in front and a ring shows where you are, gliding from button to button. The mouse pointer hides until you touch the mouse. D-pad to move, ✕ to open, ○ to go back, and the bar at the bottom shows the rest. For text boxes it points you to **Phone Keys**, so you can type on your phone. It never listens while another program is in front.

**Easier to see and use**: bigger text, strong contrast, and less movement and flicker, each with a switch in Settings. Screen readers know what every button, switch and list is called.

### System

| Page | What it does |
|---|---|
| **Health** | **What went wrong** lately, in plain English, from your PC's own logs: apps closed because memory ran out, drive errors, overheating, crashes, services that didn't start, times it went off without shutting down, and what to do about each. Live CPU / GPU / drive temperatures with a **graph of the last hour**: click any moment to see which apps were behind it. Says when the processor or graphics card is **being held back** (heat, power, or your own setting), and **warns you before memory runs out**. **Over time**: is cooling getting worse, and how fast are the drives wearing out. **Checkup**: a 3-minute diagnostic that tells you if the PC is stable, cool and up to speed. One switch each for **zram** (compressed RAM so low-memory PCs don't freeze) and **earlyoom** (closes the biggest app instead of locking up). |
| **Drives** | Every drive with free space and health (SMART). **Warns you before your Linux drive is full and names what's filling it** (Timeshift snapshots, Steam, AI models, the Trash…), with what to do about each. A drive inside the PC can **open by itself when you log in**. For USB sticks: speed test, **fake-capacity check**, write an ISO, make a **Ventoy** multi-boot stick, format, **wipe with a certificate**, and **rescue a dying drive** (ddrescue, with a live map). |
| **Backups** | Timeshift system snapshots, plus versioned file backups to any USB drive that run by themselves when you plug it in. |
| **Power & restart** | Power profile, CPU turbo and speed limits, screen-off / sleep / lid, battery health. **Restart into…** tab: boot Windows **just once** (normal or Safe Mode), or go straight to BIOS/UEFI setup. Next start is Linux again. |
| **Display & graphics** | Resolution, refresh rate, rotation, brightness, night light, color, and presets. Changes undo themselves after 15 s unless you keep them. **Graphics** tab, for laptops with NVIDIA + Intel/AMD: switch GPU mode, run an app on the NVIDIA card, live GPU stats, tearing fixes. |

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

More on Health: **[docs/health.md](docs/health.md)**.

### Wireless

| Page | What it does |
|---|---|
| **Wi-Fi** | A **Hotspot** tab: share your PC's internet with your phone, watch or console, with a QR code to join. The **Connection** tab (switch between built-in Wi-Fi and a USB adapter, live signal) comes with the Wi-Fi Hub add-on. The **Channels** tab shows which Wi-Fi channels are crowded around you, with a "signal walk" to find the best spot. |
| **Bluetooth** | Connect and disconnect your devices, see their status and battery, find and pair new ones, rename or forget them, and pick the built-in or USB adapter. If something won't connect, it says why. |
| **Wardriving** | Map the Wi-Fi and Bluetooth around you (listening only), with GPS from your phone, WiGLE export/upload, and a "Gadgets" view with earbud/phone battery levels. |
| **Scan Lab** (add-on) | Flags body cameras, plate readers, police gear, drones, stray trackers and more in the signals around you, with a score and a reason for each. Plus a live list and map of the **planes overhead**, with police aircraft picked out. **Monitor mode** (with a card that can) hears quiet cameras, Wi-Fi drones and deauth attacks. |

<p>
  <img src="docs/screenshots/wifi-hotspot.png" width="49%" alt="Wi-Fi: your own hotspot, with a code to join">
  <img src="docs/screenshots/bluetooth.png" width="49%" alt="Bluetooth page: devices, battery, connect and disconnect">
  <img src="docs/screenshots/scan-lab.png" width="49%" alt="Scan Lab: flagged signals nearby (test signals)">
</p>

More on Scan Lab: **[addons/scan-lab](addons/scan-lab/README.md)**.

### Security

| Page | What it does |
|---|---|
| **Network watch** | Who's on your Wi‑Fi (IP, MAC, maker, name), how much data each device is using live, and — on a network you own — **pause or slow a device that's hogging the connection**. Locked behind a "this is my network" confirmation; refuses on public/guest Wi‑Fi. |
| **Packet sniffer** | Every device and site this PC can see, **sorted by privacy risk**, device type, signal, traffic or name, with the reasons spelled out. Works on VPN connections too. On your own network, a **Packets** tab reads the packets themselves and explains each one in plain English (off until you switch it on). Plus **save a .pcap for Wireshark**, or **open one** you saved. Read‑only. |
| **Security scan** | Look‑only security tools for a network you own or may test, behind a "This is mine / I'm allowed" checkbox: **scan for open ports** and flag risky or unencrypted services, **check a site's TLS** certificate and encryption, and **read your Wi‑Fi's security**. It connects and reads — never logs in or attacks. |
| **Network safety** | "Is this Wi-Fi safe?" for cafés, hotels and dorms: VPN, fake login pages, DNS tricks, copycat networks, firewall, what your PC has open. Fix buttons included. |
| **Encryption (PGP)** | A friendly face on GnuPG: **encrypt, decrypt, sign and verify** text, and **manage keys** — make, import, export, delete. Your passphrase stays between you and gpg. |
| **Wallet** | Make or import a cryptocurrency **recovery phrase** and see its addresses and watch‑only key (Bitcoin, Ethereum, Litecoin, Dogecoin). Built on the vetted `bip_utils` library; **offline, and it never sends or spends** — it only makes and reads keys. Saved wallets are encrypted on disk with GnuPG. |
| **Privacy** | A **score for how private this PC is**, what to fix first, and Linux's own privacy settings as switches: firewall, made-up Wi-Fi address, screen lock, recent files and more. **Going online** shows what Tech Station itself may send and what it did, with **only while my VPN is on** or **never** for the whole app. It knows where you are from the Wi-Fi around you **without asking anyone**, and one button forgets where you've been. |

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

More on these: **[docs/network-tools.md](docs/network-tools.md)** (Network watch, Packet sniffer, Security scan) and **[docs/crypto-and-tools.md](docs/crypto-and-tools.md)** (Encryption, Tools, Wallet).

### Devices

| Page | What it does |
|---|---|
| **Audio** | Output/input devices, per-app volume, your **equalizer app** (presets and on/off for JamesDSP or Easy Effects, or pick any other app to open from here), and a **Codecs** view — the sound chip, each output's format, and which Bluetooth codec (SBC/AAC/aptX/LDAC) your headphones are using. The **Headphones** tab does what the phone app does: noise cancelling, transparency, equalizer, **multipoint**, touch and call settings, plus **finding them** when they're lost (Sennheiser ACCENTUM / MOMENTUM so far; [add yours](docs/headphone-drivers.md)). **USB headphones, dongles and DACs** of any make: what they can do, what's playing on them, sound going there by itself when you plug them in, and playing each song at its own sample rate. |
| **Mouse** | Pointer speed/acceleration for **any** mouse, plus DPI, buttons and lighting for mice that have a **driver** (anyone can add one, see below). |
| **Keyboard** | RGB lighting for hundreds of keyboards (through OpenRGB, set up for you) with effects and a **paint-your-keys** editor, **shortcuts that run stuff** (open an app, type text, run a command), **change or switch off any key** (works everywhere, even in games), Caps Lock fixes, typing speed. |
| **Controller** (add-on) | PlayStation 4 controller: speaker, lights, keybinds, mouse mode (DS4 Hub). |
| **Capture card** | HDMI capture cards: watch with low lag, record, instant replay. |
| **Phone** | Your Android phone over USB: mirror it, send files, grab photos, and a "debloat list" that keeps apps you never use switched off. |
| **Phone Keys** (add-on) | Your phone as a keyboard + touchpad for the PC. |
| **Watch** | Wear OS watch (Galaxy Watch, Pixel Watch…) over Wi-Fi: file manager, screen & battery settings, apps, faces & tiles. |
| **VR Headset** | Meta Quest, Pico and other standalone headsets: sideload apps, mirror, grab clips. |
| **Flipper Zero** | Battery, firmware and microSD card at a glance, first steps with a new one, and what it's good for. Fixes the Linux permissions that qFlipper needs too. |
| **Android dev** | For people who make Android apps: build, logs, app inspector and device tools. [More below](#android-dev). |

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

One page under Devices, with four tabs.

| Tab | What it does |
|---|---|
| **Build & install** | One button to **build, install and open** your Android Studio (Gradle) projects, with errors in red and a "copy the errors" button; install any APK you built; wireless debugging (pair with a code). |
| **Logs & crashes** | Live logcat for one app or the whole phone, crashes highlighted with one-click copy, **crashes and freezes the phone remembers** even when you weren't watching, full bug reports. |
| **App inspector** | Version, SDKs, install dates, RAM; **runtime permissions with on/off switches**; deep links and broadcasts; copy a debug app's databases and settings to the PC. |
| **Device tools** | Developer options in one place: show taps, layout bounds, overdraw, animation speed, dark mode, text and screen size, clean status bar for screenshots, fake battery levels, Doze, port forwarding, screenshots, recording, mirroring. |

<p>
  <img src="docs/screenshots/android-dev.png" width="49%" alt="App inspector">
  <img src="docs/screenshots/android-tools.png" width="49%" alt="Device tools">
</p>

### Repair kit

| Page | What it does |
|---|---|
| **Jobs** | For people who fix computers: a **jobs board** from check-in to pickup, **check-in sheet + claim ticket** (condition photos straight from your phone, drop-off terms, QR code), a **BitLocker check** before you touch anything, quotes and invoices with your **house-call rules** built in (free under X minutes / over $Y, still charged if declined), paid/unpaid, and a **guarantee countdown** that flags comebacks. **Customers** tab: everyone you've worked for, their devices and jobs. Stored only on your PC. |
| **Toolkit stick** | Your ISO library synced to a Ventoy stick, **checked for newer versions** (Linux Mint, Ubuntu, SystemRescue: downloaded from the official site and SHA-256 verified), and read-only **client diagnostics** (drives, battery, BitLocker, start-up time, startup apps, Defender/malware, activation, driver errors, blue screens) that give your report a **before & after**. From a live Linux it can run the 3-minute checkup too (heat, speed, memory and processor errors). |
| **Data transfer** | Old PC → new PC: pick the customer's user folder, copy, and **check every file** against the original. Leaves a file list and a "Data moved" section on the job report. |

<p>
  <img src="docs/screenshots/jobs.png" width="49%" alt="A job with before/after and house-call rules">
  <img src="docs/screenshots/job-report.png" width="49%" alt="Printed job report with before &amp; after">
</p>

More on the repair kit: **[docs/repair-kit.md](docs/repair-kit.md)**.

### Tech Station

| Page | What it does |
|---|---|
| **Settings** (the gear, the bottom of the page list, or Ctrl+,) | Ten sections in a list on the left: **Look** (accent color, text size, strong contrast, less movement, full screen), **Home**, **Tabs & page list** (with **Edit home**: drag pages around, rename categories, pin and hide), **Media & TV**, **Startup & passwords**, **Notifications**, **Controller**, **Your data** (back up / restore settings), **Tools & add-ons** (every outside program Tech Station uses and the security tools, like Nmap and Wireshark, to **install, update, reinstall or remove**, and a **browse Kali Linux tools by category**), and **Updates & about** (check by hand or once a day, see what changed, one button to install). |

Search (Ctrl+K) finds any setting on any page.

<sub>Screenshots are the real app running on made-up demo data.</sub>

---

## Install (about 5 minutes)

You need: a PC running Linux Mint, Ubuntu or similar, and an internet connection.

1. **Open a terminal.** On Mint: click the menu and type *Terminal*. (Or press `Ctrl` + `Alt` + `T`.)
2. **Download Tech Station** by copying this line into the terminal and pressing Enter:
   ```bash
   git clone https://github.com/EagerGoose32/Jays-tech-station.git ~/jays-tech-station
   ```
   No `git`? Run `sudo apt install git` first, or click the green **Code → Download ZIP** button on this page and unzip it into your home folder as `jays-tech-station`.
3. **Run the installer:**
   ```bash
   cd ~/jays-tech-station && bash install.sh
   ```
   It asks for **your password** once (that's normal: it installs a few system packages and a small helper for things like formatting USB sticks). It also asks whether you want the add-ons; you can say no and add them later.
4. That's it. **Jay's Tech Station** is now in your app menu, and its icon sits in the system tray.

### Update
**Settings → Updates & about**: press **Check now**, or switch on **Check GitHub automatically** (once a day). When there's a new version it shows what changed, and **Update now** installs it. Your settings are kept. What your last 3 updates changed is there too, also without internet.

Or in a terminal, from the folder you cloned:
```bash
cd ~/jays-tech-station && git pull && bash install.sh
```

### Remove
```bash
cd ~/jays-tech-station && bash uninstall.sh
```
Add `--all` to also delete your settings. Your own files (reports, captures, backups) and saved wallets are never touched.

### Add-ons
These are separate little apps that plug into Tech Station's pages. Install any time from **Settings → Tools & add-ons**, or:

```bash
bash install.sh --with wifi-hub      # swap between built-in Wi-Fi and a USB Wi-Fi adapter, live signal meters
bash install.sh --with ds4-hub       # PlayStation 4 controller: speaker, lights, keybinds, mouse mode
bash install.sh --with scan-lab      # flag police / surveillance / drone signals nearby, and see the planes overhead
bash install.sh --with phone-keys    # use your Android phone as a keyboard + touchpad
```

**Phone Keys** also needs the phone app: grab the APK from the [Releases page](https://github.com/EagerGoose32/Jays-tech-station/releases), or build it yourself from `addons/phone-keys/android` with Android Studio.

---

## Is it safe?

- **Anything that erases** (write ISO, format, wipe, fake-stick test) only works on **USB drives**. Your internal drives, and whatever Linux is running from, are refused, twice (in the app and again in the helper). USB drives over 512 GB are locked unless you tick "unlock". You type `ERASE` to confirm. Rescue only ever *reads* the drive it's rescuing.
- **The root helper** (`/usr/local/libexec/jays-tech-station-helper`) only accepts a fixed list of actions, checks every argument and never runs a shell. You approve each use with your password (remembered for a few minutes). **Don't ask for everyday settings** (off until you switch it on) skips that for a short, harmless-by-design list, for your account only, while you're logged in at the PC. Any program you run could then use that list too. Erasing drives, reading network traffic or keys, installing, starting Windows and turning protection off always ask.
- **Restart into Windows** backs up Windows' boot settings before changing them, checks the change, and puts the original back if anything looks wrong. With BitLocker, the Safe Mode options refuse.
- **Network watch** pausing/measuring is locked to networks you confirm you own (remembered by the router's MAC) and refuses on public/guest Wi‑Fi. It redirects traffic through this PC (ARP) only for the devices you pick, only on the local subnet, never the router or this PC, and puts everyone's ARP back when you stop. The **sniffer** only watches; it sends nothing. It only looks inside packets while "This is my own network" is switched on in its Packets tab; that switch is the only check, it stays how you left it, and what it reads is never saved. Doing either to a network you don't control is snooping and usually illegal.
- **Security scan is look‑only** and stays locked behind a checkbox where you confirm you own the systems or are allowed to test them — that box is the only gate and it stays how you left it. It scans ports, reads TLS certificates and reads Wi‑Fi security; it never logs in, guesses passwords or sends an exploit. Scanning "My public address" asks api.ipify.org what your address is; the other scans don't contact any outside service. Pointing a port scan at systems you don't own or have permission to test is illegal in most places, checkbox or not.
- **Health reads, it doesn't change things.** It looks at this PC's own logs and sensors, and keeps each day's average temperatures on this PC. The **drive wear note** is a background job that runs as administrator (drives only answer to one), so it's off until you switch it on, can only read, and has no network. The **Checkup** works the PC hard for 3 minutes, writes and deletes one 256 MB file, and stops by itself if it gets too hot. Don't run it on a drive that's failing.
- **OpenRGB** (keyboard lighting) only runs for this PC. If your OpenRGB can't be limited to this PC, Tech Station won't start it unless the firewall is on.
- **Wardriving only listens.** It never joins, probes or attacks anything. Without GPS it recognises places you've marked by the Wi-Fi around them, all on this PC. For somewhere new you can let it ask: that sends the addresses of nearby routers (never names) to beaconDB, and to WiGLE if you've added your token, which tells them where you are. That's **off by default**, and answers are remembered so each place is asked about once.
- **Scan Lab only listens** too. In monitor mode it reads Wi-Fi announcements only; the kernel drops people's actual traffic before the app sees it, and the card goes back to normal when you stop. Its plane list is off until you switch it on, because it asks adsb.fi / adsb.lol over the internet (they see your IP address and a box about 15 miles wide that you're somewhere inside).
- **Encryption (PGP)** never asks for or stores your passphrase — when gpg needs it, gpg's own pin dialog does the asking. Exporting a private key warns you first.
- **The Wallet** never goes online and never sends or spends — it only creates and reads keys. The key math is the well‑tested `bip_utils` library, not anything hand‑rolled. Saved wallets are gpg‑encrypted on disk and the passphrase is gpg's to ask for, never Tech Station's. A recovery phrase is irrecoverable if lost, so the tab says so loudly.
- **Settings → Tools** can only install what's listed there (the root helper has a fixed list of its own). It uses your normal package manager with a password prompt, never adds a software source, and never removes another program to make room.
- **Scan Lab names things, not people.** It reads what a gadget broadcasts to tell what it is and who made it. Phones and trackers change their address so they can't be followed, and Tech Station doesn't try to link one address to the next.
- **One door to the internet.** Everything Tech Station requests itself goes through `app/privacy.py` (or asks it first, for name lookups and port scans), and a test fails if any other file opens its own connection. A VPN that leaks name lookups or IPv6 doesn't count as on. The **Privacy** page shows each thing that may go out, what went out since you opened the app, and lets you allow it always, only while your VPN is on, or never. It isn't a firewall: links open in your browser, updates and add-on installs run in a terminal, and other programs make their own connections.
- **No tracking, no accounts.** Your Wardriving logs are only uploaded if you press the WiGLE upload button yourself. The parts that go online are the ones you'd expect: the position lookup and plane list above, map tiles from OpenStreetMap, album covers for players that stream (from wherever the player says, like Spotify), the weather on Home and on the TV, missing subtitles for the TV (Gestdown gets the show, season and episode), the news for what's on TV (Wikipedia, the same pages for everyone), live news on the TV (straight from the stations, the radio and the sites whose headlines it shows), weather warnings and big stories that interrupt it (the National Weather Service hears which county, the news sites nothing about you), what you type on the Ask tab, ISO updates you ask for, and the update check below. **Privacy → Going online** lists every one of them, and most are off until you switch them on.
- **The update check is off until you switch it on.** It reads one public file from GitHub once a day (GitHub sees your IP address, like any website you open) and never installs anything by itself.

---

## Add your own mouse or keyboard

**Keyboards:** most RGB keyboards just work through OpenRGB (the Keyboard page installs and runs it for you). For the rest there's a keyboard driver system just like the mouse one: see **[docs/keyboards.md](docs/keyboards.md)** and [docs/examples/keyboard_driver_template.py](docs/examples/keyboard_driver_template.py); drop your file into `~/.config/jays-tech-station/keyboards/`.

**Mice:** Tech Station has a tiny driver system for gaming mice. A driver is one Python file. If yours isn't supported yet:

* **Simple drivers**: list what the mouse can do (DPI steps, polling rate, lighting, buttons) and write two functions, `read()` and `apply()`. Tech Station builds the settings page for you.
* **Custom drivers**: bring your own page (see `app/mice/venus/` for a full example with a clickable mouse diagram).

Start here: **[docs/mouse-drivers.md](docs/mouse-drivers.md)**, and the template in [docs/examples/mouse_driver_template.py](docs/examples/mouse_driver_template.py). Drop your file into `~/.config/jays-tech-station/mice/`, press *Look again* on the Mouse page, done. Working driver? Please open a pull request so everyone with that mouse gets it!

Supported so far: **UtechSmart Venus (wired)**.

---

## What's new

Every version is in **[CHANGELOG.md](CHANGELOG.md)**. When there's a newer one than yours, **Settings → Updates & about** shows what's in it.

---

## Trouble?

| Problem | Try this |
|---|---|
| No tray icon | Cinnamon/MATE/Xfce show it out of the box. On GNOME, install the "AppIndicator" extension. The app still opens from the menu. |
| "The Tech Station helper isn't installed" | Run `bash install.sh` again and type your password when asked. |
| RGB keyboard not showing up | Keyboard page: **Allow lighting access** next to it, unplug/replug, **Start it in the background**, **Look again**. Cheap rainbow board stays dark? Flip the **Scroll Lock** trick. More in [docs/keyboards.md](docs/keyboards.md). |
| Mouse page says no permission | Press **Allow access**, then unplug the mouse and plug it back in. |
| Hotspot won't start | You need two Wi-Fi cards (built-in + USB) or a cable for internet: one card can't be on Wi-Fi and host a hotspot at once. For 5 GHz, press **Set my region** once. |
| Watch / phone over Wi-Fi can't connect | Public Wi-Fi blocks devices from seeing each other. Put them on your own hotspot (Wi-Fi → Hotspot). |
| Something else | [Open an issue](https://github.com/EagerGoose32/Jays-tech-station/issues) with what you clicked and what happened. Screenshots help! |

---

## Contributing

This is a learning-friendly project: small, readable Python + GTK 3, no build step. See **[CONTRIBUTING.md](CONTRIBUTING.md)**. Good first contributions: a mouse driver, a translation of a confusing sentence into plainer English, or a fix for your distro.

## License

MIT, see [LICENSE](LICENSE). The DS4 Hub (`addons/ds4-hub/`) and Scan Lab (`addons/scan-lab/`) add-ons are GPL-3.0, see their own LICENSE files. The music of the weather channel is by [Kevin MacLeod](https://incompetech.com/), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), see [app/music/CREDITS.md](app/music/CREDITS.md).

## Credits

* UtechSmart Venus protocol: based on [Es00bac's MIT-licensed Venus Pro utility](https://github.com/Es00bac/UtechSmart-Venus-Pro-Linux-MMO-Mouse-Utility).
* Scan Lab's detection rules and police aircraft list: [RF Sentinel](https://github.com/CIS-C0/RFSentinel) (GPL-3.0). Plane positions: [adsb.fi](https://adsb.fi/) and [adsb.lol](https://adsb.lol/).
* Home's icons: [Lucide](https://lucide.dev) (ISC, parts MIT; see [app/icons/LICENSE](app/icons/LICENSE)).
* Map tiles © [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors. Wi-Fi positions: [beaconDB](https://beacondb.net) and [WiGLE](https://wigle.net).
* [Ventoy](https://www.ventoy.net), [scrcpy](https://github.com/Genymobile/scrcpy), [GNU ddrescue](https://www.gnu.org/software/ddrescue/), [f3](https://github.com/AltraMayor/f3) and the many Linux tools this app puts a friendly face on.
