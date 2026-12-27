"""Wallet: make or import a cryptocurrency recovery phrase and see the addresses and watch-only key it gives you.
It's built on the vetted bip_utils library, never goes online, and never sends or spends anything — it only makes
and reads keys. Saved wallets are encrypted with GnuPG; gpg's own pop-up handles the passphrase, so Tech Station
never sees it. A recovery phrase IS the money: this tab shows big warnings for a reason."""
import sys

from gi.repository import Gdk, Gtk

import sysutil as su
import ui
import wallet as w

WARN = ("A recovery phrase <b>is</b> the money. Anyone who sees it can take everything, and if you lose it nobody — "
        "not even Tech Station — can get it back. Write it on paper, keep it offline, never type it into a website or "
        "paste it into a chat. This tab never goes online and never sends coins; it only makes and reads keys.")


class WalletPage(ui.Page):
    id = "wallet"
    title = "Wallet"
    icon = "money"

    def __init__(self, app):
        super().__init__(app)
        self.header("Wallet", "Make or import a crypto recovery phrase and see its addresses — self-custody, offline, "
                              "and encrypted on disk. It never sends or spends; for that, use a full wallet app.")
        self.body.pack_start(ui.cls(ui.label(WARN, wrap=True, markup=True), "warn"), False, False, 0)
        if not w.available():
            return self._needs_lib()
        self.tabs = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, transition_duration=90)
        self.tabs.set_vhomogeneous(False)
        sw = Gtk.StackSwitcher(stack=self.tabs)
        sw.set_halign(Gtk.Align.START)
        self.body.pack_start(sw, False, False, 0)
        self.body.pack_start(self.tabs, False, False, 0)
        self.tabs.add_titled(self._new_tab(), "new", "New wallet")
        self.tabs.add_titled(self._import_tab(), "import", "Import")
        self.tabs.add_titled(self._list_tab(), "mine", "My wallets")
        self.tabs.connect("notify::visible-child-name", lambda *_: self.refresh())

    # ------------------------------------------------------------ library missing
    def _needs_lib(self):
        c, b = ui.card(None)
        b.pack_start(ui.label("The wallet needs a small key library (bip_utils) that isn't installed yet.", wrap=True),
                     False, False, 0)
        self.lib_btn = ui.button("Install wallet support", self._install_lib, "go")
        b.pack_start(self.lib_btn, False, False, 0)
        self.lib_note = ui.label("It installs for your user only (no root): pip install --user bip-utils.", "dim", "small",
                                 wrap=True)
        b.pack_start(self.lib_note, False, False, 0)
        self.body.pack_start(c, False, False, 0)

    def _install_lib(self):
        self.lib_btn.set_sensitive(False)
        self.lib_note.set_text("Installing…")
        su.background(lambda: su.run([sys.executable, "-m", "pip", "install", "--user", "--break-system-packages",
                                      "bip-utils"], timeout=300), self._lib_done)

    def _lib_done(self, res):
        import importlib
        importlib.invalidate_caches()
        w._HAS = None
        if w.available():
            self.lib_note.set_markup("Installed. <b>Close and reopen this tab</b> to use the wallet.")
        else:
            self.lib_btn.set_sensitive(True)
            self.lib_note.set_text("That didn't work. In a terminal: pip install --user bip-utils")

    # ------------------------------------------------------------ shared
    @staticmethod
    def _coin_combo():
        return ui.combo([(cid, name) for cid, name, _a in w.COINS], "bitcoin")

    def _preview(self, box, info):
        for ch in box.get_children():
            box.remove(ch)
        box.pack_start(ui.label(f"{info['coin_name']} — first addresses:", "b"), False, False, 0)
        for a in info["addresses"]:
            box.pack_start(ui.label(a, "mono", "small", sel=True), False, False, 0)
        box.pack_start(ui.label("Watch-only key (xpub) — safe-ish to share for receiving / tracking:", "b"), False, False, 0)
        box.pack_start(ui.label(info["xpub"], "mono", "small", wrap=True, sel=True), False, False, 0)
        box.show_all()

    def _clip(self, text):
        Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(text, -1)
        self.status("Copied to the clipboard.")

    # ------------------------------------------------------------ new
    def _new_tab(self):
        c, b = ui.card(None)
        row = Gtk.Box(spacing=8)
        row.pack_start(ui.label("Name"), False, False, 0)
        self.n_label = Gtk.Entry(placeholder_text="e.g. My cold BTC", width_chars=18)
        row.pack_start(self.n_label, False, False, 0)
        row.pack_start(ui.label("Coin"), False, False, 0)
        self.n_coin = self._coin_combo()
        row.pack_start(self.n_coin, False, False, 0)
        self.n_words = ui.combo([("12", "12 words"), ("24", "24 words (stronger)")], "12")
        row.pack_start(self.n_words, False, False, 0)
        row.pack_start(ui.button("🎲 Generate", self._generate, "go"), False, False, 0)
        b.pack_start(row, False, False, 0)
        b.pack_start(ui.label("Your recovery phrase — write this down on paper now:", "b"), False, False, 0)
        self.n_phrase = ui.label("—", "mono", wrap=True, sel=True)
        b.pack_start(ui.cls(self.n_phrase, "note"), False, False, 0)
        self.n_prev = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        b.pack_start(self.n_prev, False, False, 0)
        btns = Gtk.Box(spacing=8)
        self.n_save = ui.button("Save (encrypted)", self._save_new)
        self.n_save.set_sensitive(False)
        btns.pack_start(self.n_save, False, False, 0)
        btns.pack_start(ui.button("Copy phrase", lambda: self._clip(self._new_mnemonic or "")), False, False, 0)
        b.pack_start(btns, False, False, 0)
        self._new_mnemonic = ""
        return c

    def _generate(self):
        self._new_mnemonic = w.generate_mnemonic(int(self.n_words.get_active_id()))
        self.n_phrase.set_text(self._new_mnemonic)
        self._preview(self.n_prev, w.derive(self._new_mnemonic, self.n_coin.get_active_id()))
        self.n_save.set_sensitive(True)

    def _save_new(self):
        if not self._new_mnemonic:
            return
        if not ui.confirm(self.app.win, "Written it down?", "Make sure your recovery phrase is on paper first. If you "
                          "lose it, the coins are gone for good.", ok="I've saved it"):
            return
        self._do_save(self.n_label.get_text().strip() or "wallet", self.n_coin.get_active_id(), self._new_mnemonic)

    # ------------------------------------------------------------ import
    def _import_tab(self):
        c, b = ui.card(None)
        row = Gtk.Box(spacing=8)
        row.pack_start(ui.label("Name"), False, False, 0)
        self.i_label = Gtk.Entry(placeholder_text="a name for it", width_chars=18)
        row.pack_start(self.i_label, False, False, 0)
        row.pack_start(ui.label("Coin"), False, False, 0)
        self.i_coin = self._coin_combo()
        row.pack_start(self.i_coin, False, False, 0)
        b.pack_start(row, False, False, 0)
        b.pack_start(ui.label("Paste a 12 or 24-word recovery phrase:"), False, False, 0)
        self.i_tv = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, left_margin=8, top_margin=6)
        sc = Gtk.ScrolledWindow()
        sc.set_size_request(-1, 70)
        sc.add(self.i_tv)
        b.pack_start(sc, False, False, 0)
        btns = Gtk.Box(spacing=8)
        btns.pack_start(ui.button("Check & show", self._check_import, "go"), False, False, 0)
        self.i_save = ui.button("Save (encrypted)", self._save_import)
        self.i_save.set_sensitive(False)
        btns.pack_start(self.i_save, False, False, 0)
        b.pack_start(btns, False, False, 0)
        self.i_prev = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        b.pack_start(self.i_prev, False, False, 0)
        return c

    def _import_phrase(self):
        b = self.i_tv.get_buffer()
        return " ".join(b.get_text(b.get_start_iter(), b.get_end_iter(), True).split())

    def _check_import(self):
        m = self._import_phrase()
        if not w.validate(m):
            self.i_save.set_sensitive(False)
            return self.status("That isn't a valid recovery phrase (check the words and the order).")
        self._preview(self.i_prev, w.derive(m, self.i_coin.get_active_id()))
        self.i_save.set_sensitive(True)
        self.status("Looks valid.")

    def _save_import(self):
        m = self._import_phrase()
        if w.validate(m):
            self._do_save(self.i_label.get_text().strip() or "imported", self.i_coin.get_active_id(), m)

    # ------------------------------------------------------------ save (shared)
    def _do_save(self, label, coin, mnemonic):
        self.status("Saving… gpg will ask you to set a passphrase for this wallet file.")
        su.background(lambda: w.save_encrypted(label, coin, mnemonic), self._saved)

    def _saved(self, res):
        ok, got = res
        self.status(f"Saved, encrypted, as “{w.wallet_name(got)}”." if ok else got)
        self.refresh()

    # ------------------------------------------------------------ my wallets
    def _list_tab(self):
        c, b = ui.card(None)
        self.store = Gtk.ListStore(str, str)  # path, label
        self.view = Gtk.TreeView(model=self.store)
        self.view.append_column(Gtk.TreeViewColumn("Saved wallet (encrypted)", Gtk.CellRendererText(), text=1))
        sc = Gtk.ScrolledWindow()
        sc.set_size_request(-1, 160)
        sc.add(self.view)
        b.pack_start(sc, False, False, 0)
        bar = Gtk.Box(spacing=8)
        bar.pack_start(ui.button("Open", self._open, "go"), False, False, 0)
        bar.pack_start(ui.button("Back up file…", self._backup), False, False, 0)
        bar.pack_start(ui.button("Delete", self._delete, "danger"), False, False, 0)
        b.pack_start(bar, False, False, 0)
        self.mine_out = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        b.pack_start(self.mine_out, False, False, 0)
        return c

    def _load_list(self):
        self.store.clear()
        for p in w.list_wallets():
            self.store.append([p, w.wallet_name(p)])

    def _sel(self):
        m, it = self.view.get_selection().get_selected()
        return m[it][0] if it else None

    def _open(self):
        path = self._sel()
        if not path:
            return self.status("Pick a wallet first.")
        self.status("Opening… gpg will ask for this wallet's passphrase.")
        su.background(lambda: w.open_encrypted(path), self._opened)

    def _opened(self, res):
        ok, data = res
        for ch in self.mine_out.get_children():
            self.mine_out.remove(ch)
        if not ok:
            return self.status(data)
        info = w.derive(data["mnemonic"], data.get("coin", "bitcoin"))
        self._preview(self.mine_out, info)
        copy = ui.button("Copy watch-only key", lambda: self._clip(info["xpub"]))
        reveal = ui.button("Reveal recovery phrase", lambda m=data["mnemonic"]: self._reveal(m), "danger")
        self.mine_out.pack_start(ui.hbox(copy, reveal), False, False, 0)
        self.mine_out.show_all()
        self.status("Opened.")

    def _reveal(self, mnemonic):
        if ui.confirm(self.app.win, "Show the recovery phrase?", "Make sure nobody's looking at your screen and you're "
                      "not sharing it. Anyone who reads this controls the coins.", ok="Show it", danger=True):
            for ch in self.mine_out.get_children():
                self.mine_out.remove(ch)
            self.mine_out.pack_start(ui.cls(ui.label(mnemonic, "mono", wrap=True, sel=True), "note"), False, False, 0)
            self.mine_out.show_all()

    def _backup(self):
        path = self._sel()
        if path:
            self._clip(path)
            self.status(f"The encrypted wallet file is at {path} (copied the path). Back that file up — it still needs "
                        "its passphrase to open.")

    def _delete(self):
        path = self._sel()
        if not path:
            return self.status("Pick a wallet first.")
        if ui.confirm(self.app.win, f"Delete the wallet “{w.wallet_name(path)}”?", "This only removes the encrypted file from this PC. If "
                      "it's the only copy and you haven't written the phrase down, the coins are gone.", ok="Delete",
                      danger=True):
            w.delete_wallet(path)
            self.refresh()

    def refresh(self):
        if hasattr(self, "store"):
            self._load_list()
