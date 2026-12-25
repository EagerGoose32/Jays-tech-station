"""A DualShock 4 that's only half paired: says so, and pairs it properly. Used by Home and the Bluetooth page."""
from gi.repository import GLib, Gtk

import btdev as bt
import sysutil as su
import ui

WHAT = "Your DualShock 4 is only half paired, so this PC ignores its buttons."
LEFTOVER = ("This is a leftover: the same controller is paired properly with your other Bluetooth radio. Connecting this one can't work, "
            "and gets in the way of the one that does. Forgetting it doesn't touch the good pairing.")
WHY = ("That can happen when you plug a controller into the PC: the cable starts the pairing, but doesn't finish it. "
       "This makes the PC forget the controller and pairs it from the beginning. Your other devices stay as they are.")
STEPS = ("1.  Hold PS for 10 seconds, until its light goes out.\n"
         "2.  Hold Share, then press PS too, until the light flashes twice at a time.\n"
         "3.  Press Pair.")


class PadFix(Gtk.Dialog):
    open_one, running = None, False  # one at a time, and closing it halfway takes a moment

    @classmethod
    def ask(cls, app, address, done=lambda: None):
        if cls.open_one:
            return cls.open_one.present()
        if cls.running:
            return app.say("One moment, still stopping the last try.")
        cls.open_one = cls(app, address, done)
        cls.open_one.show_all()

    def __init__(self, app, address, done):
        super().__init__(title="Pair your controller again", transient_for=app.win, modal=True)
        self.app, self.address, self.done = app, address, done
        self.busy = self.gone = False
        self.agent = bt.Agent(lambda kind, *_: kind != "pin")  # you just asked for this one yourself. Controllers don't use codes
        self.close_btn = self.add_button("Cancel", Gtk.ResponseType.CANCEL)
        self.go = ui.cls(self.add_button("Pair", Gtk.ResponseType.OK), "go")
        self.set_default_response(Gtk.ResponseType.OK)
        self.text = ui.label(STEPS, wrap=True)
        self.now = ui.label("", "b", wrap=True)
        self.spin = Gtk.Spinner()
        box = ui.vbox(ui.label(WHY, "dim", wrap=True), self.text, ui.hbox(self.spin, self.now, gap=10), gap=14)
        for w in (box.get_children()[0], self.text, self.now):
            w.set_max_width_chars(58)
            w.set_width_chars(58 if w is not self.now else 50)
        area = self.get_content_area()
        area.set_border_width(16)
        area.pack_start(box, True, True, 0)
        self.connect("response", self._answer)
        self.connect("destroy", self._closed)

    def _answer(self, _d, answer):
        if answer == Gtk.ResponseType.OK:
            self.start()
        else:
            self.destroy()

    def _closed(self, *_a):
        self.gone, PadFix.open_one = True, None
        if not self.busy:
            self.done()

    def say(self, text):
        """From any thread."""
        GLib.idle_add(lambda: (None if self.gone else self.now.set_text(text), False)[1])

    def start(self):
        if self.busy:
            return
        if bt.ds4_on_usb():
            return self.now.set_text("Unplug it from this PC first, or it ends up half paired again.")
        try:
            self.agent.start()
        except GLib.Error as e:
            return self.now.set_text(bt.explain(e))
        self.busy = PadFix.running = True
        self.go.set_sensitive(False)
        self.spin.start()
        su.background(lambda: bt.pair_again(self.address, self.say, lambda: self.gone, self.agent), self._ended)

    def _ended(self, r):
        self.busy = PadFix.running = False
        self.agent.stop()
        if self.gone:
            return self.done()
        self.spin.stop()
        if r == "works":
            self.app.say("Your DualShock 4 is paired properly now.")
            self.now.set_text("It works! Charge it from the wall or a power bank, not from this PC, and it should stay that way.")
            self.go.hide()
            self.close_btn.set_label("Done")
            return self.close_btn.grab_focus()
        self.go.set_sensitive(True)
        self.go.set_label("Try again")
        self.now.set_text({"unseen": "Didn't see it. Is it double-flashing? A single slow flash means it's calling its old PC: do steps 1 and 2 again.",
                           "paired": "It's paired, but its buttons never came through. Tap PS once. Still nothing? Try again."}.get(r) if isinstance(r, str) else str(r) if isinstance(r, RuntimeError) else bt.explain(r))
