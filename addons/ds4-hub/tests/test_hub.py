"""Checks that need no controller. Run with: python3 -m pytest"""
import json, os, struct, sys, time, types, zlib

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
