"""Checks that need no controller. Run with: python3 -m pytest"""
import json, os, socket, struct, sys, threading, time, types, wave, zlib

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "ds4hub"))
import desk
import hubcore as core
import hubd


def bt_report(buttons=(8, 0, 0), sticks=(128, 128, 128, 128), power=7, finger=False):
    """A report like the pad sends over Bluetooth."""
    r = bytearray(78)
    r[0], r[1] = 0x11, 0xC0
    r[3:7], r[7:10] = bytes(sticks), bytes(buttons)
    struct.pack_into("<h", r, 25, 8192)                 # lying flat: 1 g on one axis
    r[32] = power
    r[35], r[37], r[41] = 1, 0x05 if finger else 0x85, 0x80
    r[74:] = zlib.crc32(b"\xa1" + bytes(r[:74])).to_bytes(4, "little")
    return bytes(r)


@pytest.fixture
def home(tmp_path, monkeypatch):
    for name, value in (("SETTINGS", tmp_path), ("CONFIG", tmp_path / "config.json"),
                        ("LINES", tmp_path / "lines.txt"), ("STATE", tmp_path / "state.json")):
        monkeypatch.setattr(core, name, str(value))
    return tmp_path


# ---------- talking to the pad ----------
def test_reads_a_bluetooth_report():
    p = hubd.parse(bt_report(buttons=(0x20 | 0, 0x01, 0x01), power=7, finger=True))
    assert p["held"] == {"cross", "up", "l1", "ps"}
    assert p["power"] == 7 and p["finger"] and p["g2"] == pytest.approx(1)


def test_ignores_damaged_and_odd_reports():
    broken = bytearray(bt_report())
    broken[10] ^= 1
    assert hubd.parse(bytes(broken)) is None
    assert hubd.parse(b"") is None
    assert hubd.parse(bytes(64)) is None


def test_light_message_is_sealed_and_only_touches_the_light():
    r = hubd.out_report(True, 2, rgb=(1, 2, 3))
    assert len(r) == 78 and r[3] == 2 and tuple(r[8:11]) == (1, 2, 3)
    assert r[74:] == zlib.crc32(b"\xa2" + r[:74]).to_bytes(4, "little")
    # Linux's driver: 0x80 = there are buttons in this, 0x40 = checksum, the rest = ms between reports. 0 would mean 1 ms:
    # four times the Bluetooth traffic, for as long as it's on
    assert r[1] == 0x80 | 0x40 | 4


# ---------- settings ----------
def test_first_start_makes_settings_and_changes_nothing_on_the_desktop(home):
    cfg = core.load_config()
    assert (home / "config.json").exists() and core.read_lines()
    assert not cfg["desk"]["on"] and not cfg["saver"]["on"] and cfg["light"]["mode"] == "default"


def test_default_rules_are_all_understood(home):
    cfg = core.load_config()
    for r in cfg["rules"]:
        assert "?" not in core.trigger_text(r["trigger"]) + core.rule_text(r, cfg)


def test_old_settings_get_the_new_options(home):
    (home / "config.json").write_text(json.dumps({"light": {"mode": "solid"}, "desk": {"mouse": 80}}))
    cfg = core.load_config()
    assert cfg["light"] == {**core.EMPTY["light"], "mode": "solid"}
    assert cfg["desk"]["mouse"] == 80 and cfg["desk"]["map"]["r2"] == "mouse:1"


def test_loading_never_changes_the_built_in_defaults(home):
    core.load_config()["desk"]["map"]["r2"] = ""
    assert core.DESK["map"]["r2"] == "mouse:1"


# ---------- plug sounds ----------
def test_plug_sound_picker_leaves_the_rest_of_the_event_alone():
    flash = {"type": "light", "color": "#00ff40"}
    cfg = {"rules": [{"id": "a", "enabled": True, "trigger": {"type": "plugged"}, "actions": [flash]}]}
    assert core.event_sound(cfg, "plugged") == ""
    core.set_event_sound(cfg, "plugged", "boing")
    core.set_event_sound(cfg, "unplugged", "sad")
    assert (core.event_sound(cfg, "plugged"), core.event_sound(cfg, "unplugged")) == ("boing", "sad")
    core.set_event_sound(cfg, "plugged", "other")
    assert core.event_sound(cfg, "plugged") == "other" and len(cfg["rules"]) == 3
    core.set_event_sound(cfg, "plugged", "")
    core.set_event_sound(cfg, "unplugged", "")
    assert cfg["rules"] == [{"id": "a", "enabled": True, "trigger": {"type": "plugged"}, "actions": [flash]}]


def test_plug_sound_picker_ignores_events_you_switched_off():
    off = {"id": "a", "enabled": False, "trigger": {"type": "plugged"}, "actions": [{"type": "sound", "sound": "x"}]}
    cfg = {"rules": [off]}
    assert core.event_sound(cfg, "plugged") == ""
    core.set_event_sound(cfg, "plugged", "")
    assert cfg["rules"] == [off]


# ---------- mouse ----------
def test_cursor_speed():
    assert desk.cursor(*desk.stick(128, 128), 45) == (0, 0)
    assert desk.cursor(*desk.stick(140, 120), 45) == (0, 0)             # worn stick, resting off center
    assert desk.cursor(*desk.stick(255, 128), 45) == (pytest.approx(900), 0)
    assert desk.cursor(*desk.stick(128, 0), 45)[1] < -850
    slow, fast = (desk.cursor(*desk.stick(v, 128), 45)[0] for v in (190, 250))
    assert 0 < slow < fast / 4                                          # gentle in the middle


def test_scroll_direction():
    assert [desk.scroll(*desk.stick(*xy)) for xy in ((128, 0), (128, 255), (0, 128), (255, 128), (128, 128))] == [4, 5, 6, 7, None]


# ---------- light ----------
@pytest.mark.parametrize("idle, battery, charging, want", [
    (0, 80, False, 1), (90, 80, False, 0), (90, 80, True, 1), (0, 20, False, 0.2), (0, 20, True, 1), (0, None, False, 1)])
def test_battery_saver(idle, battery, charging, want):
    saver = {"on": True, "sleep": 60, "below": 30, "dim": 20, "off": 0}
    now = time.monotonic()
    eng = types.SimpleNamespace(cfg={"light": {"bright": 100}, "saver": saver}, charging=charging, battery=battery, touched=now - idle)
    assert hubd.Light(eng).level(now) == want


def test_battery_color_goes_green_yellow_red():
    assert [core.battery_rgb(p) for p in (100, 50, 0)] == [(0, 255, 0), (255, 255, 0), (255, 0, 0)]


# ---------- README ----------
def test_readme_lists_every_ghost_line():
    here = os.path.join(os.path.dirname(__file__), "..")
    with open(os.path.join(here, "README.md"), encoding="utf-8") as f:
        readme = f.read()
    with open(core.DEFAULT_LINES, encoding="utf-8") as f:
        lines = [x.strip() for x in f if x.strip() and not x.startswith("#")]
    assert [x for x in lines if f"- {x}\n" not in readme] == []
    assert f"All {len(lines)} lines" in readme


# ---------- standing aside ----------
def test_mouse_mode_waits_for_programs_that_read_the_pad(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "RUNTIME", str(tmp_path))
    ours, note = ["techstation.py", "techstation.py"], tmp_path / "jays-tech-station-pad"
    assert desk.reads_pad(["kodi", "kodi"]) == "Kodi"
    assert desk.reads_pad(["kodi", "kodi"], kodi=False) == ""
    assert desk.reads_pad(ours) == ""                   # controller support is off there, so the mouse stays
    note.write_text(str(os.getpid()))
    assert desk.reads_pad(ours) == "Tech Station"
    assert desk.reads_pad(["firefox", "firefox"]) == ""
    note.write_text("999999999")                        # left behind by a crash
    assert desk.reads_pad(ours) == ""


def test_mouse_mode_waits_when_the_pad_comes_back(tmp_path, monkeypatch):
    """It drops out for a moment, and Tech Station needs a second to notice it's back."""
    monkeypatch.setattr(core, "RUNTIME", str(tmp_path))
    monkeypatch.setattr(desk.amx, "pids", lambda: [])
    front, did = ["techstation.py"], []
    screen = types.SimpleNamespace(front=lambda: front, codes=lambda w: [w], flush=lambda: None,
                                   key=lambda c, down: did.append(c), button=lambda *_: None, move=lambda *_: None)
    eng = types.SimpleNamespace(cfg={"desk": dict(core.DESK, on=True), "paused": False}, pad={"n": 1}, recording=None,
                                rules=lambda _k: [], note=lambda _m: None)
    d, note = desk.Desk(eng, dict), tmp_path / "jays-tech-station-pad"
    d.screen = screen

    def cross(now):
        did.clear()
        d.look_around(now)
        d.feed(frozenset({"cross"}))
        d.feed(frozenset())
        d.step(now, 0.01)
        return list(did)
    note.write_text(str(os.getpid()))
    assert cross(10) == []
    note.unlink()
    eng.pad = {"n": 2}                                  # gone and back before we looked
    assert cross(20) == [] and cross(22) == []
    note.write_text(str(os.getpid()))
    assert cross(24) == []
    note.unlink()                                       # controller support switched off in Tech Station
    assert cross(30) == ["Return", "Return"]
    eng.pad = {"n": 3}
    front[:] = ["firefox"]                              # anywhere else there's nothing to wait for
    assert cross(40) == ["Return", "Return"]


# ---------- charging ----------
@pytest.fixture
def pad(home, monkeypatch):
    """The real engine with a pretend controller on the other end of a socket. charge(…) sends what the pad would."""
    ours, theirs = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
    ours.setblocking(False)
    monkeypatch.setattr(hubd, "find_pads", lambda: [(True, "/dev/pretend", "aa:bb")])
    monkeypatch.setattr(hubd, "open_pad", lambda _p: os.dup(ours.fileno()))
    core.save_json(core.CONFIG, {"rules": [{"id": k, "enabled": True, "trigger": {"type": k}, "actions": []}
                                           for k in ("plugged", "wall", "unplugged", "wall_off", "full")]})
    eng, clock = hubd.Engine(), [100.0]
    fired, eng.fire = [], lambda r, why=None: fired.append(r["id"])
    eng.hello = lambda: None
    eng.scan(clock[0])

    def charge(power, usb=False, secs=1.5):
        monkeypatch.setattr(core, "on_usb", lambda: usb)
        fired.clear()
        theirs.send(bt_report(power=power))
        eng.read(clock[0])
        for _ in range(int(secs * 10)):
            clock[0] += 0.1
            eng.tick(clock[0])
        return list(fired)
    yield types.SimpleNamespace(eng=eng, charge=charge)
    ours.close()
    theirs.close()


CABLE = 0x10


def test_knows_a_charger_from_the_pc(pad):
    assert pad.charge(4) == []
    assert pad.charge(CABLE | 4) == ["plugged", "wall"]                  # a USB brick: this PC doesn't see it on a port
    st = pad.eng.answer({"cmd": "status"})
    assert (st["battery"], st["charging"], st["wall"], st["full"]) == (45, True, True, False)
    assert pad.charge(CABLE | 5) == []                                   # still on it, a bit fuller
    assert pad.charge(CABLE | 11) == ["full"]
    assert pad.charge(10) == ["unplugged", "wall_off"]
    assert pad.charge(CABLE | 9, usb=True) == ["plugged"]                # this PC's own port
    assert not pad.eng.wall
    assert pad.charge(9, usb=True) == ["unplugged"]


def test_a_loose_plug_doesnt_set_it_off(pad):
    pad.charge(4)
    assert pad.charge(CABLE | 4, secs=0.5) == [] and pad.charge(4) == []


def test_switched_on_while_it_charges_isnt_news(pad):
    assert pad.charge(CABLE | 3) == [] and pad.eng.wall                  # but a light "until unplugged" does show


def test_light_until_unplugged(pad):
    light = hubd.Light(pad.eng)
    pad.charge(4)
    core.set_ready(pad.eng.cfg, "ready-breathe", True)
    assert light.pick(time.monotonic()) is None
    pad.charge(CABLE | 4)
    r, g, b = light.pick(time.monotonic())
    assert g > max(r, b)
    pad.charge(4)
    assert light.pick(time.monotonic()) is None


def test_ready_made_ones(home):
    cfg = core.load_config()
    for rid, (_name, _about, trigger, action) in core.READY.items():
        assert trigger["type"] in core.EVENTS and action["type"] in core.ACTIONS
        assert not core.is_ready(cfg, rid)
        before = json.dumps(cfg["rules"])
        core.set_ready(cfg, rid, False)
        assert json.dumps(cfg["rules"]) == before                        # nothing to switch off
        core.set_ready(cfg, rid, True)
        assert core.is_ready(cfg, rid)
        assert "?" not in core.rule_text(cfg["rules"][-1], cfg)
    cfg["rules"][-1]["actions"][0]["strength"] = 100
    core.set_ready(cfg, "ready-buzz", False)
    core.set_ready(cfg, "ready-buzz", True)
    assert cfg["rules"][-1]["actions"][0]["strength"] == 100             # yours, not the ready-made one again
    assert "strength" in core.READY["ready-buzz"][3] and core.READY["ready-buzz"][3]["strength"] == 60


@pytest.fixture
def off(pad, monkeypatch):
    """Turning the pad off: which commands ran, without the short waits."""
    ran = []
    monkeypatch.setattr(pad.eng, "call", lambda cmd: (ran.append(cmd), setattr(pad.eng, "pad", None)))
    monkeypatch.setattr(hubd.time, "sleep", lambda _s: None)
    return ran


def test_a_stuck_sound_cant_keep_the_pad_on(pad, off):
    pad.eng.audio.busy = True                                            # nothing will ever clear this
    t = threading.Thread(target=pad.eng.turn_off, daemon=True)
    t.start()
    t.join(2)
    assert off == [["bluetoothctl", "disconnect", "aa:bb"]]


def test_a_goodbye_sound_gets_to_finish(pad, off, monkeypatch):
    waited = []
    monkeypatch.setattr(pad.eng.audio, "wait_quiet", lambda limit: waited.append(limit))
    pad.eng.turn_off(goodbye=True)
    assert waited == [hubd.BYE] and len(off) == 1


def test_tries_again_if_the_pad_stays_on(pad, monkeypatch):
    ran = []
    monkeypatch.setattr(pad.eng, "call", ran.append)
    monkeypatch.setattr(hubd.time, "sleep", lambda _s: None)
    pad.eng.turn_off()
    assert len(ran) == 2


def test_turns_off_the_pad_on_the_other_bluetooth_adapter(monkeypatch):
    here, there = "/org/bluez/hci0/dev_AA_BB", "/org/bluez/hci2/dev_AA_BB"
    on = {there}

    def run(cmd, **_kw):
        out = f"/org/bluez\n{here}\n{here}/sep1\n{there}\n/org/bluez/hci2/dev_CC_DD\n" if "tree" in cmd else "b " + str(cmd[3] in on).lower()
        return types.SimpleNamespace(stdout=out + "\n", returncode=0)
    monkeypatch.setattr(hubd.subprocess, "run", run)
    assert hubd.off_commands("aa:bb") == [["busctl", "call", "org.bluez", there, "org.bluez.Device1", "Disconnect"]]
    on.clear()
    assert hubd.off_commands("aa:bb") == [["bluetoothctl", "disconnect", "aa:bb"]]


def test_holding_ps_turns_it_off(pad, monkeypatch):
    core.save_json(core.CONFIG, {"rules": [{"id": "x", "enabled": True, "actions": [{"type": "off"}],
                                           "trigger": {"type": "button", "buttons": ["ps"], "mode": "hold", "hold": 3}}]})
    pad.eng.cfg, went = core.load_config(), threading.Event()
    monkeypatch.setattr(pad.eng, "turn_off", lambda goodbye: went.set())
    del pad.eng.fire                                                     # the real one again
    pad.eng.on_buttons(frozenset({"ps"}), 100.0)
    pad.eng.tick(102.9)
    assert not went.wait(0.1)
    pad.eng.tick(103.0)
    assert went.wait(1)


def test_a_player_that_hangs_gets_stopped(pad, tmp_path, monkeypatch):
    wav = str(tmp_path / "a.wav")
    with wave.open(wav, "wb") as w:
        w.setparams((1, 2, 8000, 800, "NONE", None))
        w.writeframes(bytes(1600))
    assert hubd.wav_secs(wav) == 0.1 and hubd.wav_secs("/nope") is None
    monkeypatch.setattr(hubd, "wav_secs", lambda _p: -9.8)               # so it gives up after 0.2 s, not 10
    monkeypatch.setattr(core, "sound_path", lambda _s, _k="sbc": wav)
    monkeypatch.setattr(core, "bt_headphones", lambda: None)
    real = hubd.subprocess.Popen
    monkeypatch.setattr(hubd.subprocess, "Popen", lambda _cmd, **kw: real(["sleep", "30"], **kw))
    pad.eng.cfg["sounds"] = {"a": "A"}
    began = time.monotonic()
    pad.eng.audio.play({"type": "sound", "sound": "a", "where": "pc"}, pad.eng.audio.gen)
    assert time.monotonic() - began < 5 and "stuck" in pad.eng.notes[-1][1]


@pytest.mark.parametrize("cmd", [["true"], ["sleep", "30"]])
def test_asks_for_buttons_again_after_a_sound(pad, tmp_path, monkeypatch, cmd):
    """Sound messages don't ask for buttons, and one of those was the last thing the pad heard. Also when it got cut off."""
    wav, sbc = str(tmp_path / "a.wav"), str(tmp_path / "a.sbc")
    with wave.open(wav, "wb") as w:
        w.setparams((1, 2, 8000, 800, "NONE", None))
        w.writeframes(bytes(1600))
    open(sbc, "wb").close()
    monkeypatch.setattr(core, "sound_path", lambda _s, kind="sbc": wav if kind == "wav" else sbc)
    monkeypatch.setattr(core, "silence", lambda _s: b"")
    real, sent = hubd.subprocess.Popen, []
    monkeypatch.setattr(hubd.subprocess, "Popen", lambda c, **kw: (sent.append("sound"), real(cmd, **kw))[1] if "ds4speak" in c[0] else real(c, **kw))
    monkeypatch.setattr(pad.eng, "write", lambda flags, **kw: sent.append((flags, kw)))
    pad.eng.cfg["sounds"], audio = {"a": "A"}, pad.eng.audio
    if cmd[0] == "sleep":
        threading.Timer(0.3, audio.stop).start()
    audio.play({"type": "sound", "sound": "a", "where": "pad"}, audio.gen)
    assert sent == ["sound", (0, {})]                                    # 0: and leaves the light and rumble alone


# ---------- sharing the radio with headphones ----------
@pytest.mark.parametrize("sink, radios, calm", [
    (None, {}, False),
    ("bluez_output.80_C3_BA_00_11_22.1", {"80:C3:BA:00:11:22": "hci0", "aa:bb": "hci0"}, True),
    ("bluez_output.80_C3_BA_00_11_22.1", {"80:C3:BA:00:11:22": "hci1", "aa:bb": "hci0"}, False),
    ("bluez_output.80:C3:BA:00:11:22", {"80:C3:BA:00:11:22": "hci0", "aa:bb": "hci0"}, True),
    ("bluez_output.odd", {}, True)])
def test_makes_room_for_headphones_on_the_same_radio(pad, monkeypatch, sink, radios, calm):
    sent = []
    monkeypatch.setattr(core, "bt_headphones", lambda: sink and (sink, "Phones"))
    monkeypatch.setattr(hubd, "radios_of", lambda mac: {radios[mac]} if mac in radios else set())
    monkeypatch.setattr(hubd.os, "write", lambda _fd, r: sent.append(r))
    pad.eng.pace()
    assert [r[1] & 0x3F for r in sent] == ([12] if calm else [])
    assert all(r[1] & 0xC0 == 0xC0 and r[3] == 0 for r in sent)          # still buttons and a checksum, and hands off the light
    monkeypatch.setattr(core, "bt_headphones", lambda: None)
    sent.clear()
    pad.eng.pace()
    pad.eng.pace()
    assert [r[1] & 0x3F for r in sent] == ([4] if calm else [])          # back to normal, said once


def test_which_radio(monkeypatch):
    monkeypatch.setattr(hubd, "bt_paths", lambda _m: ["/org/bluez/hci0/dev_A", "/org/bluez/hci1/dev_A"])
    monkeypatch.setattr(hubd, "bt_connected", lambda p: "hci1" in p)
    assert hubd.radios_of("A") == {"hci1"}
