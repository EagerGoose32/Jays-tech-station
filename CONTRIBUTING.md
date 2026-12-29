# Contributing

Thanks for helping! This project is meant to be friendly for people learning Linux and Python, so small pull requests are very welcome.

## Getting set up

```bash
git clone https://github.com/EagerGoose32/Jays-tech-station.git
cd Jays-tech-station
bash install.sh            # installs the app from your copy
```

After changing code, run `bash install.sh --yes` again (it's quick) or start it straight from the folder:

```bash
python3 app/techstation.py
```

## How the code is laid out

| Where | What |
|---|---|
| `app/techstation.py` | The window, page list, search bar, tray icon and startup |
| `app/pages/` | One file per page. Each is a `ui.Page` with `refresh()` (and optionally `poll_ms`) |
| `app/pages/home.py`, `app/homeinfo.py` | Home. A new page needs a line in `homeinfo.ABOUT` and a drawing in `homeinfo.ICONS` (tests check both) and, ideally, how people would ask for it in `plainwords.ASKS` |
| `app/players.py`, `app/pages/playerbox.py` | What's playing, at the top of Home and on Media (any MPRIS player) |
| `app/fooyin.py` | The play modes Fooyin doesn't tell other programs about |
| `app/ratings.py` | The hearts and stars you give songs, in a list of their own (never in the music files) |
| `app/mix.py`, `app/pages/shufflebox.py` | Shuffling your own way: which songs and in what order, and the window with the options |
| `app/kodi.py`, `app/pages/watchbox.py` | The movies and shows on Home and Media: reading Kodi's library (never writing to it), and asking Kodi to play |
| `app/fresh.py` | Keeps that library in step with the drive: hears changes, and gets Kodi to update (in one you don't see, `kodi.Hidden`). Read the note at the top before you use Kodi's own "refresh" |
| `app/tv.py` | The TV channels: which there are, what's on when (worked out from the date, nothing runs for it), and flipping while Kodi plays |
| `app/pages/tvset.py`, `app/pages/tvmenu.py`, `app/pages/tvsetup.py`, `app/tube.py`, `app/mpvlib.py` | The TV tab, its own menu and its setup: the page and its remote, drawing the set and what's on its screen (640 by 480, or as wide as yours), and mpv handing us the pictures. A channel's logo comes from `tv.logo()`. No real networks' logos in here, please: people can add their own |
| `app/tvlook.py`, `app/pages/tvlight.py` | How the TV's picture looks and its shows sound: every look, slider and sound, and the filters mpv gets for them. A new look is a line in `LOOKS`, a new sound one in `VOICES`, and the menu and TV setup show it by themselves. A test plays all of them in a real mpv: one filter it doesn't understand, and nothing plays any more. And the light behind a laptop's own screen, which is always put back |
| `app/pages/tvweather.py`, `app/tubeweather.py`, `app/forecast.py`, `app/tunes.py` | The weather channel: which page is on and the music, drawing the pages, what the weather is, and which songs there are. Nothing of a real network in here, please: no names, logos, graphics or music. A new song has to be CC0 or CC BY, see `app/music/CREDITS.md` |
| `app/pages/tvrain.py` | "Rain around 3 PM" over any channel: when to say it, and the chime. Nothing that sounds like a real emergency alarm, please |
| `app/livenews.py`, `app/pages/tvlive.py`, `app/tubenews.py` | The live news channel: which stations, news radio and headline feeds there are, playing them (the next one if one is off the air, and headlines with radio if none of them answers), and how the headlines look. From a feed we only show the title, the first lines and whose it is. Only streams that open for everyone, please: no account, no key, no copy protection to get around. mpv goes online by itself for this, so nothing gets played before `privacy.check()` said yes |
| `app/breaking.py`, `app/pages/tvbreak.py` | "We interrupt this program": which warnings and stories are worth it, and stopping your show, going to the news and coming back. It has to stay rare. The rules were tried on a real week, so replay one before you change them (`breaking.read()` takes the weather service's own answers). Never use the tones of the real emergency system, or anything like them |
| `app/tvtoday.py` | What goes with today: the holidays, the news (Wikipedia, through `privacy.py`), and which titles fit. A new holiday is a line in `HOLIDAYS`, a subject in the news one in `TOPICS`, and what people can pick themselves is in `EVENTS` (with on how many days of a year it was in the news). What makes a story count is a `Says`: words that say it, words it needs too, and words that make it about something else. Try a new one on a whole year of Wikipedia's `Portal:Current events` pages first. `tv.today()` puts them on |
| `app/pages/tvwhen.py` | "Play this when…": the windows for that |
| `app/tvmine.py`, `app/pages/tvchannel.py` | Channels people make themselves: the rules, their own variables, and the windows for both. Something new to make rules about is a line in `BASIC` and one in `fact()` |
| `app/pages/tvinside.py` | What's on the channels that make themselves. Only what you changed is kept (`tvmine.altered()`), so new titles still find their way |
| `app/subhunt.py` | Subtitles from the internet for episodes without any, next to the video, and putting them inside it without changing anything else |
| `app/subsync.py` | Lining subtitles up with the voices: a loudness curve from ffmpeg, and where the lines fit on it. The numbers at the top were measured, so try real episodes and wrong subtitles before you change one |
| `app/gamepad.py`, `app/padnav.py` | Game controllers: reading them, and moving the ring. Normal GTK buttons, switches, sliders and lists work by themselves; something you draw yourself needs to be focusable |
| `app/pages/padfix.py` | A DualShock 4 that's only half paired: the notice and the repair (`half_paired()` and `pair_again()` in `app/btdev.py`) |
| `app/pages/devicebox.py`, `app/headphones/quick.py` | What's connected, at the top of Home, and the headphones' noise control there |
| `app/headphones/multi.py`, `app/pages/multibox.py` | Headphones that are on two devices at once: connecting, disconnecting and swapping the others (Home and the Headphones page both use it), and the line for it on Home |
| `app/icons/` | Home's drawings, from [Lucide](https://lucide.dev). To add one, copy its SVG in as it is; `ui.Icon` colors it |
| `app/pages/settings.py` | Settings, one section at a time (`SECTIONS`). A new setting is a line in its section's `_make_…`. `ui.group()` makes a card of them. Link to a section with `app.open_page("settings:look")` |
| `app/layout.py` | What Home and the page list show: categories, page order, and which pages share a spot as tabs (`TABS`) |
| `app/*.py` | Logic that pages share (drives, Wi-Fi, hotspot, wardriving, adb…) |
| `app/ui.py` | Colors (CSS) and little widget helpers (`ui.card`, `ui.button`, `ui.switch`…) |
| `app/sysutil.py` | Running commands (`su.run`), settings (`su.conf_get/conf_set`), the root helper (`su.helper`) |
| `app/mice/` | Mouse drivers (see docs/mouse-drivers.md) |
| `app/keyboards/` | Keyboard lighting (OpenRGB client, drivers), key changes, shortcuts (see docs/keyboards.md) |
| `app/headphones/` | Headphone drivers, the Bluetooth line to them, and finding lost ones (see docs/headphone-drivers.md) |
| `app/usbaudio.py`, `app/pages/cablebox.py` | Headphones, dongles and DACs on a USB cable: finding them, what they can do, and their card on the Audio page |
| `app/airwaves.py`, `app/pages/airbox.py` | The Wi-Fi around you, in the Lab: what you're on, who else is there and how strong |
| `app/claudecode.py`, `app/pages/ask.py` | The Ask tab: starting your own Claude Code and reading its answers. It gets no tools that touch the PC, and the app never handles a sign-in or key. Tests use `tests/fake_claude.py`, so they cost nothing |
| `app/tools.py`, `app/kali.json`, `app/pages/toolbox.py` | Settings → Tools: every outside program we use, and Kali's to search in. Use a new program somewhere? Add a line, and its package in the root helper's list (a test compares them) |
| `app/space.py` | When a drive counts as low, and what's filling it. To teach it a new app, add a line to `KNOWN` |
| `app/isosync.py` | Copying the ISO library to the toolkit stick, and when it may delete from it |
| `app/eqapps.py` | The equalizer apps the Audio page can work with. Adding one is a small class |
| `app/hiddev.py` | Shared /dev/hidraw helpers for mouse and keyboard drivers |
| `root/jays-tech-station-helper` | The only thing that runs as root. Every action is whitelisted and argument-checked |
| `addons/` | Separate apps the installer can add: Wi-Fi Hub, DS4 Hub (GPL-3.0), Phone Keys, Scan Lab (GPL-3.0; a page that plugs into the app) |

## Ground rules

* **Plain English in the UI.** Write for someone who's used Linux for a week. Say what a button does and what happens if it goes wrong.
* **Never risk data without asking.** Destructive actions need a clear confirmation, and must re-check what they're about to touch.
* **Root stays tiny.** New root actions go in the helper as a fixed verb with validated arguments, never a shell string.
* **No phoning home.** Nothing gets uploaded unless the user presses a button that says so.
* **For everyone.** A control needs a name a screen reader can say: `ui.setting_row()` gives it one, `ui.describe()` does it by hand. Letters need a contrast of 4.5 to 1. If it moves or flickers, ask `ui.calm()` first.
* **New version?** Change `VERSION` in `app/techstation.py` and add what's new at the top of `CHANGELOG.md`. The update check reads that file, and a test makes sure they match.
* **What you press comes first.** Nothing slow on the GTK thread, and big soft backgrounds go through `ui.Light`, which works them out once.
* Run `python3 -m pyflakes app root/jays-tech-station-helper` before sending a PR.

## Testing without the hardware

Set `TECHSTATION_FAKE=/path/to/fixtures` and the app reads canned command output from `commands.json` in that folder instead of running real commands (see `sysutil.run`). Handy for screenshots and for pages about hardware you don't own.
