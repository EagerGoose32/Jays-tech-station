"""Encryption (PGP): encrypt, decrypt, sign and verify text, and manage your keys — a friendly face on GnuPG. Tech
Station never asks for or stores your passphrase; when gpg needs it, gpg's own pop-up asks you."""
import time

from gi.repository import Gdk, Gtk

import pgp
import sysutil as su
import ui


def _date(v):
    """gpg gives a date either as epoch seconds or yyyy-mm-dd; show yyyy-mm-dd."""
    if v.isdigit():
        return time.strftime("%Y-%m-%d", time.localtime(int(v)))
    return v[:10]


class CryptoPage(ui.Page):
    id = "crypto"
    title = "Encryption"
    icon = "application-certificate"

    def __init__(self, app):
        super().__init__(app)
        self.header("Encryption (PGP)", "Scramble a message so only the right person can read it, sign one so people know "
                                    "it's really from you, and manage your keys. Tech Station never sees your passphrase "
                                    "— gpg's own pop-up asks for it.")
        if not pgp.have_gpg():
            self.body.pack_start(ui.cls(ui.label("GnuPG isn't installed yet. Add it in Settings → Tools (it's under Security "
                                                 "tools), then restart Tech Station.", wrap=True), "warn"), False, False, 0)
            return
        self.tabs = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, transition_duration=90)
        self.tabs.set_vhomogeneous(False)
        sw = Gtk.StackSwitcher(stack=self.tabs)
        sw.set_halign(Gtk.Align.START)
        self.body.pack_start(sw, False, False, 0)
        self.body.pack_start(self.tabs, False, False, 0)
        self.tabs.add_titled(self._crypt_tab(), "crypt", "Encrypt / Decrypt")
        self.tabs.add_titled(self._sign_tab(), "sign", "Sign / Verify")
        self.tabs.add_titled(self._keys_tab(), "keys", "Keys")
        self.tabs.connect("notify::visible-child-name", lambda *_: self.refresh())

    # ------------------------------------------------------------ shared bits
    @staticmethod
    def _editor(placeholder=""):
        tv = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, left_margin=8, right_margin=8, top_margin=6, monospace=True)
        sc = Gtk.ScrolledWindow()
        sc.set_size_request(-1, 150)
        sc.add(tv)
        return sc, tv

    @staticmethod
    def _get(tv):
        b = tv.get_buffer()
        return b.get_text(b.get_start_iter(), b.get_end_iter(), True)

    @staticmethod
    def _set(tv, text):
        tv.get_buffer().set_text(text)

    def _copy(self, tv):
        text = self._get(tv)
        if text:
            Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(text, -1)
            self.status("Copied to the clipboard.")

    def _key_combo(self, secret=False):
        c = Gtk.ComboBoxText()
        for k in pgp.list_keys(secret=secret):
            name = (k["uids"][0] if k["uids"] else k["keyid"])
            c.append(k["fpr"] or k["keyid"], f"{name} · {k['keyid'][-8:]}")
        return c

    # ------------------------------------------------------------ encrypt / decrypt
    def _crypt_tab(self):
        c, b = ui.card(None)
        self.in_sc, self.in_tv = self._editor()
        b.pack_start(ui.label("Message / PGP block"), False, False, 0)
        b.pack_start(self.in_sc, False, False, 0)
        row = Gtk.Box(spacing=8)
        row.pack_start(ui.label("To"), False, False, 0)
        self.recip = self._key_combo()
        row.pack_start(self.recip, False, False, 0)
        self.sign_too = Gtk.CheckButton(label="sign it too, as")
        row.pack_start(self.sign_too, False, False, 0)
        self.signer = self._key_combo(secret=True)
        row.pack_start(self.signer, False, False, 0)
        b.pack_start(row, False, False, 0)
        btns = Gtk.Box(spacing=8)
        btns.pack_start(ui.button("🔒 Encrypt", self._encrypt, "go"), False, False, 0)
        btns.pack_start(ui.button("🔓 Decrypt", self._decrypt), False, False, 0)
        btns.pack_start(ui.button("Copy result", lambda: self._copy(self.out_tv)), False, False, 0)
        b.pack_start(btns, False, False, 0)
        self.out_sc, self.out_tv = self._editor()
        b.pack_start(ui.label("Result"), False, False, 0)
        b.pack_start(self.out_sc, False, False, 0)
        return c

    def _encrypt(self):
        text = self._get(self.in_tv)
        rid = self.recip.get_active_id()
        if not text.strip():
            return self.status("Type a message first.")
        if not rid:
            return self.status("Pick who it's for (you need their public key — import it on the Keys tab).")
        signer = self.signer.get_active_id() if self.sign_too.get_active() else None
        su.background(lambda: pgp.encrypt(text, [rid], signer), self._crypt_done)

    def _decrypt(self):
        text = self._get(self.in_tv)
        if not text.strip():
            return self.status("Paste a PGP message first.")
        self.status("Decrypting… gpg will ask for your passphrase if it needs it.")
        su.background(lambda: pgp.decrypt(text), self._crypt_done)

    def _crypt_done(self, res):
        ok, out = res
        self._set(self.out_tv, out)
        self.status("Done." if ok else out)

    # ------------------------------------------------------------ sign / verify
    def _sign_tab(self):
        c, b = ui.card(None)
        self.s_in_sc, self.s_in_tv = self._editor()
        b.pack_start(ui.label("Message / signed block"), False, False, 0)
        b.pack_start(self.s_in_sc, False, False, 0)
        row = Gtk.Box(spacing=8)
        row.pack_start(ui.label("Sign as"), False, False, 0)
        self.s_key = self._key_combo(secret=True)
        row.pack_start(self.s_key, False, False, 0)
        row.pack_start(ui.button("✍ Sign", self._sign, "go"), False, False, 0)
        row.pack_start(ui.button("✔ Verify", self._verify), False, False, 0)
        row.pack_start(ui.button("Copy result", lambda: self._copy(self.s_out_tv)), False, False, 0)
        b.pack_start(row, False, False, 0)
        self.s_out_sc, self.s_out_tv = self._editor()
        b.pack_start(self.s_out_sc, False, False, 0)
        self.s_note = ui.label("A clear-signed message keeps the text readable with a signature wrapped around it.",
                               "dim", "small", wrap=True)
        b.pack_start(self.s_note, False, False, 0)
        return c

    def _sign(self):
        text = self._get(self.s_in_tv)
        if not text.strip():
            return self.status("Type something to sign.")
        self.status("Signing… gpg will ask for your passphrase.")
        su.background(lambda: pgp.sign(text, self.s_key.get_active_id()), lambda r: (self._set(self.s_out_tv, r[1]),
                      self.status("Signed." if r[0] else r[1])))

    def _verify(self):
        text = self._get(self.s_in_tv)
        if not text.strip():
            return self.status("Paste a signed message to check.")
        su.background(lambda: pgp.verify(text), lambda r: (self._set(self.s_out_tv, r[1]),
                      self.status("Signature is good ✔" if r[0] else "Couldn't verify the signature.")))

    # ------------------------------------------------------------ keys
    def _keys_tab(self):
        c, b = ui.card(None)
        bar = Gtk.Box(spacing=8)
        bar.pack_start(ui.button("➕ New key", self._new_key, "go"), False, False, 0)
        bar.pack_start(ui.button("Import…", self._import), False, False, 0)
        bar.pack_start(ui.button("Export public", lambda: self._export(False)), False, False, 0)
        bar.pack_start(ui.button("Export private", lambda: self._export(True)), False, False, 0)
        bar.pack_start(ui.button("Delete", self._delete, "danger"), False, False, 0)
        b.pack_start(bar, False, False, 0)
        self.store = Gtk.ListStore(str, str, str, str, str)  # fpr, who, keyid, kind, dates
        self.view = Gtk.TreeView(model=self.store)
        for title, col, grow in (("Name", 1, True), ("Key ID", 2, False), ("Type", 3, False), ("Made / expires", 4, False)):
            cc = Gtk.TreeViewColumn(title, Gtk.CellRendererText(), text=col)
            cc.set_resizable(True)
            cc.set_expand(grow)
            self.view.append_column(cc)
        sc = Gtk.ScrolledWindow()
        sc.set_size_request(-1, 300)
        sc.add(self.view)
        b.pack_start(sc, False, False, 0)
        self.keys_note = ui.label("", "dim", "small", wrap=True)
        b.pack_start(self.keys_note, False, False, 0)
        return c

    def _load_keys(self):
        self.store.clear()
        secret = {k["fpr"] for k in pgp.list_keys(secret=True)}
        for k in pgp.list_keys():
            who = k["uids"][0] if k["uids"] else "(no name)"
            kind = "key pair (yours)" if k["fpr"] in secret else "public only"
            dates = _date(k["created"]) + " → " + (_date(k["expires"]) if k["expires"] else "never")
            self.store.append([k["fpr"], who, k["keyid"][-8:], kind, dates])
        self.keys_note.set_text(f"{len(self.store)} key(s). A ‘key pair’ is yours (you can decrypt and sign); ‘public "
                                "only’ is someone else's, for sending them encrypted messages.")

    def _picked(self):
        m, it = self.view.get_selection().get_selected()
        return (m[it][0], m[it][1]) if it else (None, None)

    def _new_key(self):
        d = Gtk.Dialog(title="New PGP key", transient_for=self.app.win, modal=True)
        d.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Create", Gtk.ResponseType.OK)
        area = d.get_content_area()
        area.set_border_width(12)
        area.set_spacing(8)
        name = Gtk.Entry(placeholder_text="Your name", activates_default=True)
        email = Gtk.Entry(placeholder_text="you@example.com (optional)")
        kind = ui.combo([("default", "Modern (ed25519) — recommended"), ("rsa4096", "RSA 4096 — most compatible")], "default")
        expire = ui.combo([("2y", "Expires in 2 years"), ("1y", "1 year"), ("0", "Never expires")], "2y")
        for w in (ui.label("Name"), name, ui.label("Email"), email, ui.label("Type"), kind, ui.label("Expiry"), expire):
            area.pack_start(w, False, False, 0)
        d.set_default_response(Gtk.ResponseType.OK)
        d.show_all()
        go = d.run() == Gtk.ResponseType.OK
        n, e, k, x = name.get_text(), email.get_text(), kind.get_active_id(), expire.get_active_id()
        d.destroy()
        if not go:
            return
        ok, msg = pgp.valid_identity(n, e)
        if not ok:
            return self.status(msg)
        self.status("Making your key… gpg will ask you to set a passphrase.")
        su.background(lambda: pgp.generate(n, e, k, x), lambda r: (self.status(r[1]), self.refresh()))

    def _import(self):
        d = Gtk.Dialog(title="Import a key", transient_for=self.app.win, modal=True)
        d.add_buttons("From file…", 1, "Cancel", Gtk.ResponseType.CANCEL, "Import pasted", Gtk.ResponseType.OK)
        area = d.get_content_area()
        area.set_border_width(12)
        area.pack_start(ui.label("Paste a public or private key block, or pick a .asc/.gpg file:"), False, False, 0)
        sc, tv = self._editor()
        area.pack_start(sc, True, True, 0)
        d.show_all()
        r = d.run()
        text = self._get(tv)
        d.destroy()
        if r == 1:
            text = self._read_file()
        if r in (1, Gtk.ResponseType.OK) and text.strip():
            su.background(lambda: pgp.import_key(text), lambda res: (self.status(res[1].splitlines()[-1] if res[1] else
                          ("Imported." if res[0] else "Nothing imported.")), self.refresh()))

    def _read_file(self):
        d = Gtk.FileChooserDialog(title="Pick a key file", transient_for=self.app.win, action=Gtk.FileChooserAction.OPEN)
        d.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Open", Gtk.ResponseType.OK)
        path = d.get_filename() if d.run() == Gtk.ResponseType.OK else None
        d.destroy()
        if path:
            try:
                with open(path, encoding="utf-8", errors="replace") as f:
                    return f.read()
            except OSError as e:
                self.status(str(e))
        return ""

    def _export(self, secret):
        fpr, who = self._picked()
        if not fpr:
            return self.status("Pick a key first.")
        if secret and not ui.confirm(self.app.win, "Export your private key?", "A private key is the whole secret — "
                                     "anyone who gets it can be you. Only save it somewhere safe.", ok="Export", danger=True):
            return
        text = pgp.export_secret(fpr) if secret else pgp.export_public(fpr)
        if not text:
            return self.status("Nothing to export (gpg may have refused the private key without your passphrase).")
        Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(text, -1)
        self.status(f"{'Private' if secret else 'Public'} key for {who} copied to the clipboard.")

    def _delete(self):
        fpr, who = self._picked()
        if not fpr:
            return self.status("Pick a key first.")
        secret = fpr in {k["fpr"] for k in pgp.list_keys(secret=True)}
        warn = ("This removes your PRIVATE key too — anything encrypted only to it becomes unreadable forever."
                if secret else "This removes their public key from your keyring.")
        if not ui.confirm(self.app.win, f"Delete {who}?", warn, ok="Delete", danger=True):
            return
        su.background(lambda: pgp.delete_key(fpr, secret), lambda r: (self.status("Deleted." if r[0] else r[1]), self.refresh()))

    def refresh(self):
        if hasattr(self, "store"):
            self._load_keys()
        for name in ("recip", "signer", "s_key"):
            c = getattr(self, name, None)
            if c is not None:
                cur = c.get_active_id()
                c.remove_all()
                for k in pgp.list_keys(secret=(name != "recip")):
                    who = k["uids"][0] if k["uids"] else k["keyid"]
                    c.append(k["fpr"] or k["keyid"], f"{who} · {k['keyid'][-8:]}")
                c.set_active_id(cur)
