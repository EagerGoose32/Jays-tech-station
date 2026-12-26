"""python3 -m unittest discover tests   (the Ask tab, with a pretend Claude Code: no internet, no account, nothing spent)"""
import json
import os
import sys
import tempfile
import threading
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "app"), HERE]
import claudecode as cc  # noqa: E402
import privacy  # noqa: E402
import sysutil as su  # noqa: E402
import test_home_window as T  # noqa: E402

if T.SCREEN:
    from gi.repository import Gdk, Gtk

    import ui
    from pages import ask


class Pretend(unittest.TestCase):
    """The real code, with fake_claude.py as the program and settings that aren't yours."""

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.log, self.store = os.path.join(d.name, "log"), {}
        for p in (mock.patch.dict(os.environ, {"FAKE_CLAUDE_LOG": self.log, "FAKE_CLAUDE": ""}), mock.patch.object(cc, "ROOM", os.path.join(d.name, "room")),
                  mock.patch.object(cc, "find", lambda: os.path.join(HERE, "fake_claude.py")), mock.patch.object(privacy, "LOG", privacy.deque(maxlen=9)),
                  mock.patch.object(su, "conf_get", lambda k, d=None: self.store.get(k, d)), mock.patch.object(su, "conf_set", self.store.__setitem__)):
            p.start()
            self.addCleanup(p.stop)

    def be(self, how):
        os.environ["FAKE_CLAUDE"] = how

    def asked(self):
        with open(self.log) as f:
            return [json.loads(line) for line in f]


class Asking(Pretend):
    def ask(self, question="Hi", facts=(), chat=None, meanwhile=None):
        heard, over = [], threading.Event()
        chat = chat or cc.Chat(None)
        chat.say = lambda k, w: (heard.append((k, w)), k == "text" and meanwhile and meanwhile(chat), k == "done" and over.set())
        chat.ask(question, facts)
        self.assertTrue(over.wait(15))
        self.assertFalse(chat.busy)
        return chat, "".join(w for k, w in heard if k == "text"), heard[-1][1], heard

    def test_an_answer(self):
        chat, text, end, _ = self.ask()
        self.assertEqual((text, end["ok"], end["text"], chat.session), ("Hi **Jay**, all good.", True, "", "abc"))
        self.ask("And then?", chat=chat)
        first, second = self.asked()
        self.assertNotIn("--resume", first["args"])
        self.assertEqual(second["args"][-2:], ["--resume", "abc"])  # the same conversation

    def test_it_can_only_talk_and_search(self):
        self.ask("my secret question")
        got = self.asked()[0]
        a = got["args"]
        self.assertEqual([a[a.index(x) + 1] for x in ("--tools", "--allowedTools", "--disallowedTools", "--permission-prompts")],
                         ["WebSearch", "WebSearch", "mcp__*", "none"])
        self.assertIn("--strict-mcp-config", a)
        self.assertFalse([x for x in a if "dangerously" in x or "bypass" in x])
        self.assertNotIn("secret", " ".join(a))  # everyone on this PC can read how a program was started
        self.assertEqual(got["asked"], "my secret question")
        self.assertEqual(os.path.basename(got["cwd"]), "room")

    def test_the_privacy_page_has_a_say(self):
        self.store["net_mode"] = "off"
        _c, _t, end, _ = self.ask()
        self.assertTrue(end["blocked"])
        self.assertFalse(os.path.exists(self.log))  # not even started
        self.store["net_mode"] = "vpn"
        with mock.patch.object(privacy, "vpn_on", lambda: False):
            self.assertTrue(self.ask()[2]["blocked"])
        with mock.patch.object(privacy, "vpn_on", lambda: True):
            self.assertTrue(self.ask()[2]["ok"])
        self.assertEqual([(e["service"], e["times"]) for e in privacy.LOG], [("ask", 1)])
        self.assertNotIn("Hi", repr(privacy.LOG))

    def test_when_it_goes_wrong(self):
        for how, kind in (("signed out", "signed out"), ("crash", "other")):
            self.be(how)
            end = self.ask()[2]
            self.assertFalse(end["ok"])
            self.assertEqual(cc.explain(end["text"])[0], kind)
        self.assertIn("something broke", end["text"])
        self.be("forgot")
        chat = cc.Chat(None)
        chat.session = "abc"
        end = self.ask(chat=chat)[2]
        self.assertEqual((cc.explain(end["text"])[0], chat.session), ("forgotten", None))
        self.assertTrue(self.ask(chat=chat)[2]["ok"])  # and the next one works

    def test_stop(self):
        self.be("slow")
        _c, _text, end, _ = self.ask(meanwhile=lambda chat: chat.stop())
        self.assertTrue(end["stopped"])
        self.be("stubborn")
        _c, _text, end, _ = self.ask(meanwhile=lambda chat: chat.stop())  # it gets 4 seconds
        self.assertTrue(end["stopped"])

    def test_searching_and_limits(self):
        self.be("search")
        _c, text, _e, heard = self.ask()
        self.assertIn(("search", "mint bluetooth"), heard)
        self.assertEqual(text, "Let me look.\n\nHi **Jay**, all good.")
        self.be("over")
        info = next(w for k, w in self.ask()[3] if k == "limit")
        self.assertIn("weekly limit is used up, so answers now cost extra usage", cc.limit_line(info))
        self.assertEqual(cc.limit_line({"status": "allowed", "rateLimitType": "five_hour"}), "")
        self.assertEqual(cc.limit_line({}), "")

    def test_what_you_attach_goes_along(self):
        with mock.patch.dict(cc.FACTS, {"pc": ("This PC", "", lambda: "a fast one")}):
            self.ask("Is it fast?", ["pc"])
        self.assertEqual(self.asked()[0]["asked"], '<attached what="This PC">\na fast one\n</attached>\n\nIs it fast?')

    def test_is_it_there(self):
        self.assertEqual(cc.state(), "ready")
        self.be("signed out")
        self.assertEqual(cc.state(), "signed out")
        with mock.patch.object(cc, "find", lambda: None):
            self.assertEqual((cc.state(), cc.tab_on()), ("missing", False))
            self.store["tab_ask"] = True
            self.assertTrue(cc.tab_on())
        self.store["tab_ask"] = False
        self.assertFalse(cc.tab_on())


class Text(unittest.TestCase):
    def test_who_you_are_stays_here(self):
        log = "jay@the-pc: /home/jay/x AA:BB:CC:00:11:22 dev_AA_BB_CC_00_11_22 11:22:33:44:55:66 from 192.168.1.7 fe80::1c2:3ff at 12:34:56 v5.72.1 Jaybird"
        self.assertEqual(cc.tidy(log, "jay", "the-pc"), "me@this-pc: /home/me/x device-1 dev_device-1 device-2 from [address] [address] at 12:34:56 v5.72.1 Jaybird")
        self.assertEqual(cc.tidy("2001:db8:0:1:2:3:4:5 ok", "x", "y"), "[address] ok")

    def test_a_fact_never_breaks_the_question(self):
        with mock.patch.dict(cc.FACTS, {"pc": ("This PC", "", lambda: 1 / 0), "wrong": ("", "", lambda: "x" * 99999)}):
            self.assertIn("couldn't be read", cc.fact("pc"))
            self.assertLess(len(cc.fact("wrong")), cc.MOST + 50)

    def test_markdown(self):
        got = cc.blocks("## Two *things*\n- **bold** & `a<b>`\n\n```bash\nsudo apt update\n# hi\n```\nSee [the docs](https://x.org/a_(b)?c=1&d=2).\n```\nhalf")
        self.assertEqual(got, [("text", "<b>Two <i>things</i></b>\n•  <b>bold</b> &amp; <tt>a&lt;b&gt;</tt>"), ("code", "sudo apt update\n# hi"),
                               ("text", 'See <a href="https://x.org/a_(b)?c=1&amp;d=2">the docs</a>.'), ("code", "half")])
        self.assertEqual(cc.inline("2 * 3 * 4 and a*b*c"), "2 * 3 * 4 and a*b*c")
        self.assertNotIn("href", cc.inline("[x](file:///etc/passwd) [y](javascript:alert(1))"))
        self.assertEqual(cc.blocks(""), [])


@unittest.skipUnless(T.SCREEN, "needs a screen")
class Page(Pretend):
    def setUp(self):
        super().setUp()
        self.said = []
        win = types.SimpleNamespace(show_rooms=lambda: None, is_active=lambda: False)
        ui.install_css()
        self.page = ask.AskPage(types.SimpleNamespace(say=self.said.append, win=win, tell=lambda t, x: self.said.append(x)))
        self.win = Gtk.Window(default_width=900, default_height=600)
        self.win.add(self.page.widget)
        self.win.show_all()
        self.addCleanup(self.win.destroy)

    def ready(self):
        self.page.shown()
        self.assertTrue(T.until(lambda: self.page._state is not None))

    def write(self, text):
        self.page.box.get_buffer().set_text(text)

    def parts(self):
        return [b.what.get_text() for b in self.page.talk.get_children()[-1].parts.get_children()]

    def note(self):
        d = self.page.talk.get_children()[-1].doing
        return d.get_text() if d.get_visible() else ""

    def answered(self):
        return T.until(lambda: self.page.answer is None, 10)

    def test_a_whole_chat(self):
        self.ready()
        self.assertTrue(self.page.start.get_visible())
        self.assertFalse(self.page.go.get_sensitive())  # nothing typed
        os.environ["FAKE_CLAUDE_SAYS"] = "Run **this**:\n```bash\nuptime\n```\nDone."
        self.write("How long is it on?")
        self.assertTrue(self.page.go.get_sensitive())
        self.page._key(None, types.SimpleNamespace(keyval=Gdk.KEY_Return, state=Gdk.ModifierType(0)))
        self.assertEqual((self.page.go.get_label(), self.page._text()), ("Stop", ""))
        self.assertTrue(self.page.doing())
        self.assertTrue(self.answered())
        self.assertEqual((self.parts(), self.note(), self.page.go.get_label()), (["Run this:", "uptime", "Done."], "", "Send"))
        self.assertIn("Your answer is ready.", self.said)
        self.assertFalse(self.page.start.get_visible())
        self.page.new_chat()
        self.assertEqual((self.page.talk.get_children(), self.page.chat, self.page.start.get_visible()), ([], None, True))

    def test_not_installed_and_signed_out(self):
        with mock.patch.object(cc, "find", lambda: None):
            self.ready()
        self.assertTrue(self.page.setup.get_visible())
        self.write("Hi")
        self.assertFalse(self.page.go.get_sensitive())
        self.page.check()  # you installed it meanwhile
        self.assertTrue(T.until(lambda: self.page._state == "ready"))
        self.assertFalse(self.page.setup.get_visible())
        os.environ["FAKE_CLAUDE"] = "signed out"  # and it signed you out later
        self.page.send()
        self.assertTrue(self.answered())
        self.assertIn("isn't signed in", self.note())
        self.assertTrue(self.page.setup.get_visible())

    def test_stop_and_a_new_chat_halfway(self):
        self.ready()
        os.environ["FAKE_CLAUDE"] = "slow"
        self.write("Hi")
        self.page.send()
        self.assertTrue(T.until(lambda: self.parts() == ["One moment"]))
        self.page.send()  # the button says Stop now
        self.assertTrue(self.answered())
        self.assertEqual(self.note(), "Stopped.")
        self.write("Hi")
        self.page.send()
        self.assertTrue(T.until(lambda: self.parts()))
        self.page.new_chat()
        self.assertIsNone(self.page.doing())
        os.environ["FAKE_CLAUDE"] = ""
        self.write("Again")
        self.page.send()
        self.assertTrue(self.answered())
        self.assertEqual(self.parts(), ["Hi Jay, all good."])  # nothing of the old one in it
        self.assertNotIn("--resume", self.asked()[-1]["args"])

    def test_money(self):
        self.ready()
        os.environ["FAKE_CLAUDE"] = "over"
        self.write("Hi")
        self.page.send()
        self.assertTrue(self.answered())
        self.assertTrue(self.page.note.get_visible())
        self.assertEqual(self.note(), "")  # on a plan, no amounts
        self.page.new_chat()
        os.environ["FAKE_CLAUDE"] = "paid"
        self.write("Hi")
        self.page.send()
        self.assertTrue(self.answered())
        self.assertIn("$0.01", self.note())

    def test_stars_in_a_strange_order(self):
        a = ask.Answer(self.page)
        a.text = "**a *b** c* & <d>"
        a.draw()
        self.assertEqual(a.parts.get_children()[0].what.get_text(), "a b c & <d>")

    def test_a_suggestion_sends_nothing(self):
        self.ready()
        self.page.suggest(*ask.STARTERS[0])
        self.assertEqual(self.page._picked(), ["pc", "wrong"])
        self.assertFalse(os.path.exists(self.log))
        for _t, facts in ask.STARTERS:
            self.assertLessEqual(set(facts), set(cc.FACTS))


if __name__ == "__main__":
    unittest.main()
