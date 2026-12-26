"""Ask: a chat with Claude about this PC. claudecode.py does the talking, through the Claude Code you installed yourself."""
from gi.repository import Gdk, Gio, GLib, Gtk, Pango

import claudecode as cc
import sysutil as su
import ui
from pages.room import Room

WIDEST = 860       # a line of text you can still read
EVERY = 60         # ms between drawing what came in
LAMPS = (255, 170, 110), (150, 110, 220)
STARTERS = [("Is anything wrong with my PC?", ("pc", "wrong")), ("Why does my Bluetooth stutter?", ("pc", "bluetooth")),
            ("What could I upgrade in this PC?", ("pc",)), ("Teach me five terminal commands I'll really use", ())]


def copy(text):
    Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(text, -1)


def full_app():
    """Claude's own app, if it's installed."""
    return next((a for a in Gio.AppInfo.get_all() if a.should_show() and (a.get_display_name() or "").strip().lower() == "claude"), None)


class Answer(Gtk.Box):
    """What Claude says, drawn again as it grows. Only the parts that changed."""

    def __init__(self, page):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.page, self.text, self._drawn = page, "", []
        self.doing = ui.label("Thinking…", "dim", "small", wrap=True)
        self.parts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.pack_start(self.parts, False, False, 0)
        self.pack_start(self.doing, False, False, 0)

    def draw(self):
        now = cc.blocks(self.text)
        boxes = self.parts.get_children()
        for i, (kind, what) in enumerate(now):
            old = self._drawn[i] if i < len(self._drawn) else None
            if old == (kind, what):
                continue
            if old and old[0] == kind:
                self._fill(boxes[i].what, kind, what)
                continue
            if old:
                for b in boxes[i:]:
                    self.parts.remove(b)
                self._drawn, boxes = self._drawn[:i], boxes[:i]
            box = self._part(kind)
            self._fill(box.what, kind, what)
            box.show_all()
            self.parts.pack_start(box, False, False, 0)
        for b in boxes[len(now):]:
            self.parts.remove(b)
        self._drawn = now

    def _part(self, kind):
        lab = ui.label("", wrap=True, sel=True)
        if kind == "text":
            box = Gtk.Box()
            box.pack_start(lab, True, True, 0)
        else:
            lab.set_line_wrap_mode(Pango.WrapMode.CHAR)
            box = ui.cls(ui.hbox(lab, expand_first=True), "code")
            b = ui.button("Copy", lambda: (copy(lab.get_text()), self.page.status("Copied. Read a command before you run it.")), "quiet")
            b.set_valign(Gtk.Align.START)
            box.pack_end(b, False, False, 0)
        box.what = lab
        return box

    @staticmethod
    def _fill(lab, kind, what):
        if kind == "text":
            try:
                Pango.parse_markup(what, -1, "\0")
                return lab.set_markup(what)
            except GLib.Error:  # stars in a strange order
                what = _plain(what)
        lab.set_text(what)

    def finish(self, note="", bad=False):
        self.draw()
        self.doing.set_text(note)
        ctx = self.doing.get_style_context()
        (ctx.add_class if bad else ctx.remove_class)("bad")
        self.doing.set_visible(bool(note))


def _plain(markup):
    """Pango can't read it, so without the tags."""
    import html
    import re
    return html.unescape(re.sub(r"</?(?:b|i|tt|a)(?: [^>]*)?>", "", markup))


class AskPage(Room):
    id = "ask"
    title = "Ask"
    icon = "user-available"

    def __init__(self, app):
        super().__init__(app)
        self.lit(ui.lamps(*LAMPS))
        self.chat, self.answer, self._new, self._src, self._checking, self._state = None, None, "", 0, False, None
        self._limit = ""
        # the top
        new = ui.button("New chat", self.new_chat, tip="Starts over. Claude forgets this one")
        more = ui.button("Open the full app", self.full, tip="Claude itself, with your own chats and projects. They aren't in here")
        for b in (new, more):
            b.set_valign(Gtk.Align.CENTER)
        self.body.pack_start(ui.hbox(ui.vbox(ui.label("Ask", "hello"), ui.label(
            "Ask Claude about this PC, an error, or anything else. This runs Claude Code, Anthropic's program, on your own account.", "dim", wrap=True),
            gap=3), new, more, expand_first=True), False, False, 0)
        self.setup = ui.hideable(ui.cls(Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10), "card"))
        self.body.pack_start(self.setup, False, False, 0)
        # something to start with
        self.start = ui.Flow(gap=8, row_gap=8)
        for text, facts in STARTERS:
            self.start.put(ui.button(text, lambda t=text, f=facts: self.suggest(t, f), "chip", tip="Puts it in the box below. Nothing is sent yet"))
        ui.hideable(self.start)
        self.body.pack_start(self.start, False, False, 0)
        self.talk = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        self.body.pack_start(self.talk, False, False, 0)
        # at the bottom: what you type
        self.scroll = self.widget
        adj = self.scroll.get_vadjustment()
        self._bottom = True
        adj.connect("value-changed", lambda a: setattr(self, "_bottom", a.get_value() >= a.get_upper() - a.get_page_size() - 40))
        adj.connect("changed", lambda a: self._bottom and a.set_value(a.get_upper() - a.get_page_size()))
        self.widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.widget.pack_start(self.scroll, True, True, 0)
        self.widget.pack_start(self._composer(), False, False, 0)

    def _composer(self):
        self.box = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, accepts_tab=False)
        ui.describe(self.box, "Your question")
        self.box.connect("key-press-event", self._key)
        self.box.get_buffer().connect("changed", lambda *_: self._follow())
        hint = self.hint = ui.label("Ask something. Enter sends it, Shift+Enter starts a new line", "dim")
        hint.set_valign(Gtk.Align.START)
        hint.set_ellipsize(Pango.EllipsizeMode.END)
        over = Gtk.Overlay()
        sc = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True, max_content_height=150)
        sc.add(self.box)
        over.add(sc)
        over.add_overlay(hint)
        over.set_overlay_pass_through(hint, True)
        typing = ui.cls(Gtk.Box(), "typing")  # (an overlay doesn't draw a background)
        typing.pack_start(over, True, True, 0)
        self.go = ui.button("Send", self.send, "go")
        self.go.set_valign(Gtk.Align.END)
        self.attach = {}
        row = ui.Flow(gap=8, row_gap=8)
        row.put(ui.label("Attach:", "dim", "small"))
        for k, (name, what, _get) in cc.FACTS.items():
            b = self.attach[k] = ui.cls(Gtk.ToggleButton(label=name, tooltip_text=what + ". Goes along with your next question"), "chip")
            b.connect("toggled", lambda *_: self._follow())
            row.put(b)
        self.see = ui.button("See what goes along", self.preview, "quiet")
        row.put(self.see)
        self.note = ui.hideable(ui.label("", "warnc", "small", wrap=True))
        self.composer = ui.cls(ui.vbox(self.note, ui.hbox(typing, self.go, expand_first=True), row, gap=9), "composer")
        self._follow()
        return self.composer

    # ------------------------------------------------------------ is Claude Code there?
    def refresh(self):
        self.daylight()
        self._follow()
        if self._state != "ready" and not self._checking:
            self.check()

    def check(self):
        self._checking = True

        def done(r):
            self._checking = False
            self._state = r if isinstance(r, str) else "missing"
            self.app.win and self.app.win.show_rooms()
            self._say_setup()
            self._follow()
        su.background(cc.state, done)

    def _say_setup(self):
        for ch in self.setup.get_children():
            self.setup.remove(ch)
        steps = {"missing": ("Claude Code isn't installed yet",
                             "Three steps, once. Paste this in a terminal. It downloads Claude Code from Anthropic and installs it in your home folder, "
                             "without your password:", cc.INSTALL,
                             "Then open a new terminal, type claude and press Enter. It opens your browser to sign in. You need a paid Claude plan, or a "
                             "Console account that pays by use. Then come back here."),
                 "signed out": ("Claude Code isn't signed in",
                                "Type this in a terminal and follow what it says. You sign in with Anthropic, in your own browser. Tech Station never sees it:",
                                cc.SIGN_IN, "If it's already signed in and asks something else, answer that first. Then come back here.")}.get(self._state)
        if steps:
            title, first, cmd, then = steps
            self.setup.pack_start(ui.label(title, "h"), False, False, 0)
            self.setup.pack_start(ui.label(first, wrap=True), False, False, 0)
            b = ui.button("Copy", lambda: (copy(cmd), self.status("Copied. Paste it in a terminal with Ctrl+Shift+V.")), "quiet")
            self.setup.pack_start(ui.cls(ui.hbox(ui.label(cmd, wrap=True, sel=True), b, expand_first=True), "code"), False, False, 0)
            self.setup.pack_start(ui.label(then, "dim", wrap=True), False, False, 0)
            again = ui.button("Check again", self.check, "go")
            again.set_halign(Gtk.Align.START)
            self.setup.pack_start(again, False, False, 0)
            for ch in self.setup.get_children():
                ch.show_all()
        self.setup.set_visible(bool(steps))

    # ------------------------------------------------------------ typing
    def _text(self):
        buf = self.box.get_buffer()
        return buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False).strip()

    def _picked(self):
        return [k for k, b in self.attach.items() if b.get_active()]

    def _follow(self):
        buf, busy = self.box.get_buffer(), bool(self.answer)
        self.hint.set_visible(not buf.get_char_count())
        self.go.set_label("Stop" if busy else "Send")
        self.go.set_sensitive(busy or bool(self._text()) and self._state == "ready")
        if hasattr(self, "see"):
            self.see.set_sensitive(bool(self._picked()))
        if hasattr(self, "start"):
            self.start.set_visible(self._state == "ready" and not self.talk.get_children())

    def _key(self, _w, ev):
        if ev.keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter) and not ev.state & (Gdk.ModifierType.SHIFT_MASK | Gdk.ModifierType.CONTROL_MASK):
            if not self.answer:
                self.send()
            return True
        return False

    def suggest(self, text, facts):
        self.box.get_buffer().set_text(text)
        for k, b in self.attach.items():
            b.set_active(k in facts)
        self.box.grab_focus()

    def preview(self):
        """Exactly what would go along, before it does."""
        want = self._picked()
        self.status("Collecting…")

        def done(r):
            self.status("")
            if isinstance(r, Exception):
                return self.status(f"Couldn't collect it: {r}")
            d = Gtk.Dialog(title="What goes along", transient_for=self.app.win, modal=True)
            d.set_default_size(ui.px(720), ui.px(520))
            d.add_button("Close", Gtk.ResponseType.CLOSE)
            view = Gtk.TextView(editable=False, cursor_visible=False, monospace=True, wrap_mode=Gtk.WrapMode.WORD_CHAR)
            view.get_buffer().set_text("\n\n".join(f"── {cc.FACTS[k][0]} ──\n{t}" for k, t in r))
            area = d.get_content_area()
            area.set_spacing(10)
            area.set_border_width(14)
            area.pack_start(ui.label("Your user name, this PC's name and addresses are taken out. Names you gave your devices can still be in it. It's collected "
                                     "again when you press Send.", "dim", wrap=True), False, False, 0)
            sc = Gtk.ScrolledWindow()
            sc.add(view)
            area.pack_start(sc, True, True, 0)
            d.show_all()
            d.run()
            d.destroy()
        su.background(lambda: [(k, cc.fact(k)) for k in want], done)

    # ------------------------------------------------------------ talking
    def send(self):
        if self.answer:
            self.chat.stop()
            self.answer.doing.set_text("Stopping…")
            return
        text, facts = self._text(), self._picked()
        if not text or self._state != "ready":
            return
        if self.chat is None:
            self.chat = self._chat()
        asked = ui.vbox(ui.label(text, wrap=True, sel=True), gap=4)
        if facts:
            asked.pack_start(ui.label("With: " + ", ".join(cc.FACTS[k][0] for k in facts), "dim", "small", wrap=True), False, False, 0)
        ui.cls(asked, "asked").set_halign(Gtk.Align.END)
        asked.set_margin_start(ui.px(60))
        self.answer, self._new = Answer(self), ""
        for w in (asked, self.answer):
            self.talk.pack_start(w, False, False, 0)
            w.show_all()
        self._bottom = True
        self.box.get_buffer().set_text("")
        for b in self.attach.values():
            b.set_active(False)
        self._follow()
        self.chat.ask(text, facts)

    def _chat(self):
        """One that only gets heard while it's the one you're in."""
        chat = cc.Chat(lambda kind, what: GLib.idle_add(lambda: (self.chat is chat and self._heard(kind, what), False)[1]))
        chat.paid = False
        return chat

    def _heard(self, kind, what):
        a = self.answer
        if kind == "limit":
            self._limit = cc.limit_line(what)
            self.note.set_text(self._limit)
            self.note.set_visible(bool(self._limit))
        elif kind == "paid":
            self.chat.paid = what
        elif a is None:
            return
        elif kind == "text":
            self._new += what
            if not self._src:
                self._src = GLib.timeout_add(EVERY, self._draw)
        elif kind == "search":
            a.doing.set_text(f"Searching the web: {what}" if what else "Searching the web…")
            a.doing.show()
        elif kind == "done":
            self._done(what)

    def _draw(self):
        self._src = 0
        if self.answer and self._new:
            self.answer.text += self._new
            self._new = ""
            self.answer.draw()
            self.answer.doing.hide()
        return False

    def _done(self, end):
        if self._src:
            GLib.source_remove(self._src)
        self._draw()
        a, self.answer = self.answer, None
        if end.get("stopped"):
            a.finish("Stopped.")
        elif end["ok"]:
            a.text += end["text"]
            a.finish(f"This chat so far: about ${end['cost']:.2f}, by Claude Code's own estimate." if self.chat.paid and end.get("cost") else "")
        else:
            kind, say = ("blocked", end["text"]) if end.get("blocked") else cc.explain(end["text"])
            a.finish(say, bad=True)
            if kind == "signed out":
                self._state = kind
                self._say_setup()
        self._follow()
        if self.app.win and not self.app.win.is_active():
            self.app.tell("Ask", "Your answer is ready." if end["ok"] else "The answer didn't come. Open Ask to see why.")

    def new_chat(self):
        if self.chat:
            self.chat.stop()
        self.chat = self.answer = None
        for ch in self.talk.get_children():
            self.talk.remove(ch)
        self._follow()
        self.box.grab_focus()

    def full(self):
        app = full_app()
        if app:
            try:
                app.launch([], None)
                return self.status("Opening Claude…")
            except GLib.Error as e:
                print("claude app:", e)
        su.background(lambda: su.run(["xdg-open", "https://claude.ai"], timeout=5))
        self.status("Claude's own app isn't on this PC, so this opens it in your browser.")

    # ------------------------------------------------------------ the rest
    def arrange(self, room, high):
        width = self._size[0]
        edge = max(0, (width - ui.px(60) - ui.px(WIDEST)) // 2)
        for ch in self.body.get_children():
            ch.set_margin_start(edge)
            ch.set_margin_end(edge)
        side = max(0, (width - ui.px(44) - ui.px(WIDEST)) // 2)
        for ch in self.composer.get_children():
            ch.set_margin_start(side)
            ch.set_margin_end(side)

    def doing(self):
        return ("Claude is answering you", "The rest of the answer is lost.") if self.answer else None

    def shutdown(self):
        if self.chat:
            self.chat.stop(now=True)
