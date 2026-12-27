"""python3 -m unittest discover tests   (BitLocker: "couldn't tell" is never shown as "off". The Windows script's tests
need PowerShell (pwsh) and the window tests a screen; both are skipped without)"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
KIT = os.path.join(HERE, "..", "app", "kit")
sys.path.insert(0, os.path.join(HERE, "..", "app"))
import gi  # noqa: E402

try:
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk, Gtk
    SCREEN = Gtk.init_check(None)[0] and Gdk.Screen.get_default() is not None
except (ValueError, ImportError):
    SCREEN = False
import importlib.util  # noqa: E402

import diag  # noqa: E402
import jobs  # noqa: E402
import sysutil as su  # noqa: E402

spec = importlib.util.spec_from_file_location("station_diag", os.path.join(KIT, "station-diag.py"))
station = importlib.util.module_from_spec(spec)
spec.loader.exec_module(station)


def win(*vols):
    return {"tool": "station-diag", "source": "windows", "machine": {}, "findings": [], "bitlocker": list(vols)}


def vol(protection, status="", drive="C:", **more):
    return dict({"drive": drive, "protection": protection, "status": status}, **more)


class Reading(unittest.TestCase):
    def test_off_only_when_windows_says_so(self):
        for r, want in ((win(vol("Off", "FullyDecrypted")), ([], [], [])),
                        (win(vol("On", "FullyEncrypted")), (["C:"], [], [])),
                        (win(vol("Unknown", locked=True)), (["C:"], [], [])),
                        (win(vol("Off", "FullyEncrypted")), ([], ["C:"], [])),
                        (win(vol("Off", "EncryptionInProgress")), ([], ["C:"], [])),
                        (win(vol("Unknown")), ([], [], ["C:"])),
                        (win(vol("")), ([], [], ["C:"])),
                        (win(vol("Off", "")), ([], [], ["C:"])),  # how the old kit wrote a locked drive down
                        (win(), ([], [], ["this PC"])),
                        ({"source": "windows"}, ([], [], ["this PC"]))):
            with self.subTest(r.get("bitlocker")):
                self.assertEqual(diag.bitlocker(r), want)

    def test_one_clear_drive_does_not_hide_an_unclear_one(self):
        r = win(vol("Off", "FullyDecrypted"), vol("Unknown", drive="D:"))
        self.assertEqual(diag.bitlocker_text(r), "couldn't tell for D: (check by hand)")

    def test_the_printed_report(self):
        self.assertIn("couldn&#x27;t tell", diag.section_html(win()))
        self.assertIn("<td class=r>off</td>", diag.section_html(win(vol("Off", "FullyDecrypted"))))

    def test_older_linux_reports(self):
        r = {"source": "linux-live", "bitlocker": [], "disks": [{"bus": "usb"}, {"bus": "nvme"}]}
        self.assertEqual(diag.bitlocker_text(r), "off")
        r["disks"].pop()
        self.assertIn("couldn't tell", diag.bitlocker_text(r))


def disk(name, *parts, tran="nvme", **more):
    return dict({"name": name, "type": "disk", "size": 512e9, "tran": tran, "children":
                 [{"name": f"{name}p{i}", "size": size, "fstype": fs} for i, (fs, size) in enumerate(parts, 1)]}, **more)


STICK = disk("sda", ("exfat", 60e9), ("vfat", 32e6), tran="usb")


class LiveLinux(unittest.TestCase):
    def test_a_normal_windows_drive_is_clear(self):
        self.assertEqual(station.bitlocker([STICK, disk("nvme0n1", ("vfat", 1e8), (None, 16e6), ("ntfs", 5e11))]), [])

    def test_bitlocker_is_found(self):
        (v,) = station.bitlocker([disk("nvme0n1", ("vfat", 1e8), ("BitLocker", 5e11))])
        self.assertEqual((v["drive"], v["protection"]), ("/dev/nvme0n1p2", "On"))

    def test_a_partition_it_cannot_read(self):
        (v,) = station.bitlocker([disk("nvme0n1", ("vfat", 1e8), (None, 5e11))])
        self.assertEqual((v["drive"], v["protection"]), ("/dev/nvme0n1p2", "Unknown"))

    def test_a_drive_it_cannot_read(self):
        self.assertEqual([v["protection"] for v in station.bitlocker([disk("sdb", tran="sata")])], ["Unknown"])

    def test_the_pcs_drive_is_not_there(self):
        for devices in ([], [STICK]):
            self.assertEqual([v["protection"] for v in station.bitlocker(devices)], ["Unknown"])

    def test_the_whole_report(self):
        with tempfile.TemporaryDirectory() as out, mock.patch("builtins.print"), \
                mock.patch.object(station, "sh", lambda *c, **k: json.dumps({"blockdevices": [STICK]}) if c[0] == "lsblk" else ""):
            station.main(["--out", out])
            (path,) = [os.path.join(out, f) for f in os.listdir(out) if f.endswith(".json")]
            r = diag.load(path)
            with open(path[:-4] + "txt") as f:
                self.assertIn("BitLocker: couldn't tell", f.read())
        self.assertIn("Couldn't tell if BitLocker is on", r["findings"][0])
        self.assertIn("couldn't tell", diag.bitlocker_text(r))


@unittest.skipUnless(shutil.which("pwsh"), "needs PowerShell (pwsh)")
class WindowsScript(unittest.TestCase):
    """The real script, with Windows' answers faked."""
    def run_script(self, volumes="", wmi="", drives="C:"):
        out = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, out)
        shutil.copy(os.path.join(KIT, "station-diag.ps1"), out)
        found = " ".join(f"[pscustomobject]@{{DeviceID='{d}'}};" for d in drives.split())
        with open(os.path.join(out, "go.ps1"), "w") as f:
            f.write("function Get-BitLockerVolume { %s }\n"
                    "function Get-CimInstance { param($ClassName, $Namespace, $Filter)\n"
                    "  if ($ClassName -eq 'Win32_EncryptableVolume') { %s }\n"
                    "  if ($ClassName -eq 'Win32_LogicalDisk') { %s } }\n"
                    "& (Join-Path $PSScriptRoot 'station-diag.ps1')\n"
                    % (volumes or "Write-Error 'Access denied'", wmi or "Write-Error 'Access denied'", found))
        for d in ("Temp", "Minidump", "SoftwareDistribution/Download"):  # or it looks for them on the whole disk
            os.makedirs(os.path.join(out, "Windows", d))
        env = dict(os.environ, TEMP=out, SystemRoot=os.path.join(out, "Windows"), POWERSHELL_TELEMETRY_OPTOUT="1",
                   DOTNET_SYSTEM_GLOBALIZATION_INVARIANT="1")
        p = subprocess.run(["pwsh", "-NoProfile", "-File", os.path.join(out, "go.ps1")], capture_output=True, text=True,
                           timeout=60, env=env)
        reports = os.path.join(out, "reports")
        (name,) = [f for f in os.listdir(reports) if f.endswith(".json")]
        return diag.load(os.path.join(reports, name)), p.stdout

    @staticmethod
    def ps(drive, protection, status, lock="Unlocked"):
        return (f"[pscustomobject]@{{MountPoint='{drive}'; ProtectionStatus='{protection}'; VolumeStatus='{status}'; "
                f"LockStatus='{lock}'; EncryptionPercentage=0}};")

    def test_clear_answers(self):
        r, said = self.run_script(self.ps("C:", "Off", "FullyDecrypted"))
        self.assertEqual(diag.bitlocker(r), ([], [], []))
        self.assertIn("BitLocker: off", said)
        self.assertFalse([f for f in r["findings"] if "BitLocker" in f])
        r, said = self.run_script(self.ps("C:", "On", "FullyEncrypted"))
        self.assertEqual(diag.bitlocker(r), (["C:"], [], []))
        self.assertIn("BitLocker: ON for C:", said)

    def test_no_answer_at_all(self):
        for drives in ("C: D:", ""):
            r, said = self.run_script(drives=drives)
            self.assertEqual(diag.bitlocker(r), ([], [], drives.split() or ["C:"]))
            self.assertIn("BitLocker: couldn't tell", said)
            self.assertIn("Couldn't tell if BitLocker is on", r["findings"][0])

    def test_paused_locked_and_a_drive_left_out(self):
        r, said = self.run_script(self.ps("C:", "Off", "FullyEncrypted") + self.ps("D:", "Unknown", "", "Locked"),
                                  drives="C: D: E:")
        self.assertEqual(diag.bitlocker(r), (["D:"], ["C:"], ["E:"]))
        self.assertIn("BitLocker: ON for D:; encrypted but paused on C:", said)

    def test_windows_own_numbers_when_the_command_is_missing(self):
        wmi = "".join(f"[pscustomobject]@{{DriveLetter='{d}'; ProtectionStatus={p}; ConversionStatus={c}}};"
                      for d, p, c in (("C:", 1, 1), ("D:", 0, 0), ("E:", 0, 1), ("F:", 2, "$null")))
        r, _said = self.run_script(wmi=wmi, drives="C: D: E: F:")
        self.assertEqual(diag.bitlocker(r), (["C:"], ["E:"], ["F:"]))


@unittest.skipUnless(SCREEN, "needs a screen (xvfb-run)")
class Pages(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        conf = {"repair_docs": self.dir}
        for name, fake in (("conf_get", lambda k, d=None: conf.get(k, d)), ("conf_set", conf.__setitem__)):
            p = mock.patch.object(su, name, fake)
            p.start()
            self.addCleanup(p.stop)
        self.said = []
        self.app = types.SimpleNamespace(say=self.said.append, win=None)

    def attach(self, report, **job):
        from pages.jobs import JobsPage
        from pages.repairkit import RepairKitPage
        path = os.path.join(self.dir, "report.json")
        with open(path, "w") as f:
            json.dump(report, f)
        jid = jobs.save_job(dict({"customer_id": jobs.save_customer({"name": "Alex"}), "device": "Laptop",
                                  "status": "checked_in", "items": []}, **job))
        with mock.patch.object(Gtk.Dialog, "run", lambda _d: Gtk.ResponseType.OK):
            RepairKitPage.attach(types.SimpleNamespace(app=self.app, status=self.said.append), path)
        page = JobsPage(self.app)
        self.addCleanup(page.widget.destroy)
        page.open_job(jid)
        return page

    def test_the_job_says_check_by_hand(self):
        page = self.attach(win())
        self.assertIn("Check by hand", self.said[0])
        self.assertIn("couldn't tell", page.banner.get_text())
        page.e["encryption"].set_active_id("none")  # you looked yourself
        self.assertEqual(page.banner.get_text(), "")

    def test_what_you_checked_yourself_stays(self):
        page = self.attach(win(), encryption="none")
        self.assertEqual(page.e["encryption"].get_active_id(), "none")
        self.assertEqual(page.banner.get_text(), "")

    def test_on_still_marks_the_job(self):
        page = self.attach(win(vol("On", "FullyEncrypted")))
        self.assertEqual(page.e["encryption"].get_active_id(), "no_key")


if __name__ == "__main__":
    unittest.main()
