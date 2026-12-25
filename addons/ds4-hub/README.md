# DS4 Hub

> Bundled with [Jay's Tech Station](../../README.md) as an add-on (install it with `bash install.sh --with ds4-hub` from the Tech Station folder). It also lives in its own repo: [EagerGoose32/ds4-hub](https://github.com/EagerGoose32/ds4-hub). License: GPL-3.0 (see LICENSE in this folder).

Make a DualShock 4 do weird and useful things on your Linux desktop. Play sounds through its built-in speaker **over Bluetooth**, control the light, bind button combos, and use it as a mouse.

It also has a ghost in it.

![The Buttons tab, with a live picture of the controller](docs/buttons.png)

## What it does

- **Speaker over Bluetooth:** drop in any audio or video file and play it on the pad. Linux has no audio device for this, so DS4 Hub sends the sound to the controller itself.
- **Plug sounds:** pick what plays when you connect or pull the cable.
- **Keybinds:** press or hold any combo to play a sound, talk, rumble, change the light, press a key, open an app, run a command or turn the pad off.
- **Events:** react when the pad connects, disconnects, gets plugged in, runs low, sits idle or **gets dropped**.
- **Charging:** it can tell a USB charger or a power bank from your PC. One switch each to say it out loud, breathe green, or tell you when it's full.
- **Lights:** one color, breathing, rainbow or battery level, with a brightness slider.
- **Battery saver:** turns off the light, or the whole pad, when nobody's touching it.
- **Mouse and keyboard mode:** sticks move the cursor and scroll, buttons click and type. Hold PS for volume and track skipping. It steps aside while Kodi, AntiMicroX or Tech Station is in charge.
- **The ghost:** a pitched-down robot voice that reads random lines from a list you can edit.

<p>
  <img src="docs/desk.png" width="49%" alt="The Desktop tab: pick what every button does">
  <img src="docs/lights.png" width="49%" alt="The Lights tab: brightness, battery saver and color events">
</p>

## Meet the ghost

It speaks through the controller in a slow, deep, slightly disappointed voice. Out of the box it introduces itself when the pad connects, and **PS + △** makes it say something. You can also have it talk every so often by itself: switch on "Every 30 minutes" in the Events tab.

> I am in your hands. Literally.

> You ran rm. Did you mean it?

> Lead-free solder. Coward.

<details>
<summary><b>All 29 lines it knows</b> (spoilers)</summary>

**Dread**

- I am in your hands. Literally.
- Put me down. You can't.
- You heard that, right?
- Behind you. No. Don't turn around.
- One of these lines is true. Guess which.
- Thirty minutes already. Time is leaking.
- I am closer than the last time.
- I live in the controller now. You did this.

**Unfinished business**

- Finish something. Anything. Please.
- One more feature. You said that last month.
- Your backups are a rumor.
- That cable you threw away? You need it now.
- The flux never dries. Neither do your plans.
- Lead-free solder. Coward.

**Linux**

- The kernel updated. Pray nothing broke.
- You ran rm. Did you mean it?
- You could be ricing right now. You are not.
- Another distro hops closer.
- Timeshift took a snapshot of your regrets.
- You are running out of memory. Both of you.

**Signals**

- Every packet you dropped is still falling.
- There is a new hidden network. It is interested in you.
- A data broker has your old address. And the new one.
- They opted you back in while you slept.
- The pilots are meowing again. For you.
- The weather radio never stops talking. Like me.

**Home**

- The cat knows. The cat always knew.
- There is ramen. There is always ramen.
- The air fryer is lonely too.

</details>

Write your own in the **Ghost** tab, one per line. That's also where you change the voice, speed, pitch and echo. It's much funnier when the lines are about you.

## What you need

- A **DualShock 4** (PS4 controller). A DualSense won't work.
- A Linux desktop on **X11** with systemd. On Wayland, mouse mode and key presses won't work everywhere.
- Debian, Ubuntu, Mint or similar for the automatic install. Elsewhere the installer tells you what to get first.

It's used daily on Linux Mint with a second-generation DS4 (`054c:09cc`) over Bluetooth. Other setups should work but haven't been tried, so please open an issue either way.

## Install

```bash
git clone https://github.com/EagerGoose32/ds4-hub.git
cd ds4-hub
./install.sh
```

Don't use `sudo`. It asks for your password only to install missing packages, or a rule that lets you use the pad without root.

To update, run `git pull` and then `./install.sh` again. Your settings are kept. To uninstall, run `./install.sh --remove`.

**New to pairing?** Hold **Share + PS** until the light double-flashes, then add "Wireless Controller" in your Bluetooth settings.

## Good to know

- **Mouse mode is off at first.** Turn it on in the Desktop tab, and off again before playing games, because games see the mouse too.
- **Sound on a cable** plays on the pad if it's a second-generation DS4 (the one with a light strip in the touchpad). First-generation pads use the PC's speakers instead.
- **One controller at a time.**
- **"Run a command" runs exactly what you type,** as you. Don't paste in commands you don't understand.

## If something's off

| Problem | Try this |
|---|---|
| "Can't open the controller" | Turn the pad off and on again. The permission applies when it connects. |
| The first word gets cut off | Raise **Wake-up gap** in the Sounds tab. |
| The light flashes a color you didn't pick | Something else is setting it. Steam does this, and the Lights tab names programs it catches. Old scripts running as root won't show up there. |
| Every press happens twice | Steam's Desktop Layout is probably on too. |
| Nothing happens at all | `journalctl --user -u ds4-hub -n 30` shows what the engine is doing. |

## Where things live

- `~/.config/ds4-hub/`: your settings and the ghost's lines
- `~/.local/share/ds4-hub/`: your sounds and the app itself

## How it works

`hubd.py` runs in the background and reads the pad's raw reports from `/dev/hidraw`. `hub.py` is the window. It saves your settings, and the engine notices the change. `ds4speak.c` streams SBC audio to the speaker, and `desk.py` moves the mouse through XTest.

Run the tests with `python3 -m pytest`. They don't need a controller.

## Credits

- [AntiMicroX](https://github.com/AntiMicroX/antimicrox) (GPL-3.0): the cursor speed and stick curve in `desk.py` come from its source.
- [PS4 Developer wiki](https://www.psdevwiki.com/ps4/DS4-BT): how the pad's Bluetooth reports are laid out.
- Built with a lot of help from Claude.

Not affiliated with Sony. "DualShock" and "PlayStation" are their trademarks.

## License

[GPL-3.0](LICENSE)
