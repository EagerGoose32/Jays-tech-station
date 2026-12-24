"""'Open your VPN app': finds it however it was installed, and doesn't claim it worked when it didn't."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
import netcheck  # noqa: E402
import sysutil as su  # noqa: E402
import vpnapp  # noqa: E402


class Info:
    """A menu entry."""

    def __init__(self, desktop, name, cmd="true"):
        self.get_id, self.get_display_name, self.get_commandline = lambda: desktop, lambda: name, lambda: cmd
        self.should_show = lambda: True


PACKAGE = Info("proton.vpn.app.gtk.desktop", "Proton VPN", "protonvpn-app")
FLATPAK = Info("com.protonvpn.www.desktop", "Proton VPN", "/usr/bin/flatpak run --command=protonvpn-app com.protonvpn.www @@u %U @@")
OTHERS = [Info("firefox.desktop", "Firefox"), Info("proton-pass.desktop", "Proton Pass"), Info("proton-mail.desktop", "Proton Mail")]


class Open(unittest.TestCase):
    def menu(self, *apps):
        p = mock.patch.object(vpnapp.Gio.AppInfo, "get_all", lambda: list(apps))
        p.start()
        self.addCleanup(p.stop)

    def test_found_however_it_was_installed(self):
        for app in (PACKAGE, FLATPAK, Info("mullvad-vpn.desktop", "Mullvad VPN")):
            self.menu(*OTHERS, app)
            self.assertIs(vpnapp.find(), app)

    def test_other_proton_apps_are_not_it(self):
        self.menu(*OTHERS)
        self.assertIsNone(vpnapp.find())

    def test_command_has_no_placeholders(self):
        self.assertEqual(vpnapp.command(FLATPAK), ["/usr/bin/flatpak", "run", "--command=protonvpn-app", "com.protonvpn.www", "@@u", "@@"])

    def test_running_or_already_open_is_fine(self):
        self.assertEqual(vpnapp.start(["sleep", "3"], wait=.2), "")
        self.assertEqual(vpnapp.start(["true"]), "")

    def test_failure_is_told(self):
        self.menu(Info("com.protonvpn.www.desktop", "Proton VPN", "sh -c 'echo error: not installed >&2; exit 1'"))
        ok, text = vpnapp.open_it()
        self.assertFalse(ok)
        self.assertIn("Proton VPN wouldn't open: error: not installed", text)
        self.assertIn("No such file", vpnapp.start(["/no/such/app"]))
        self.assertTrue(vpnapp.start([]))

    def test_no_app_opens_network_settings(self):
        self.menu(*OTHERS)
        ran = []
        with mock.patch.object(su, "have", lambda p: p == "nm-connection-editor"), \
                mock.patch.object(vpnapp, "start", lambda cmd, wait=5: ran.append(cmd) or ""):
            self.assertTrue(vpnapp.open_it()[0])
        self.assertEqual(ran, [["nm-connection-editor"]])

    def test_one_button_not_four(self):
        """Everything wrong at once: only the VPN card offers to open the app."""
        with mock.patch.object(netcheck, "_j", lambda _c: []), mock.patch.object(su, "run", lambda *_a, **_k: (1, "", "")), \
                mock.patch.object(netcheck, "_resolve", lambda _n: {"a": ["1.2.3.4"]}), mock.patch.object(netcheck.privacy, "why_not", lambda *_a: ""):
            checks = [netcheck.check_vpn(), netcheck.check_dns(), netcheck.check_open({"security": ""}, False)]
        self.assertEqual([c["level"] for c in checks], ["bad", "bad", "warn"])
        self.assertEqual([bool(c["fix"]) for c in checks], [True, False, False])


if __name__ == "__main__":
    unittest.main()
