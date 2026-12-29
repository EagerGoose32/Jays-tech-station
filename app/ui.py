"""Tech Station: look and feel + tiny widget helpers.

A warm near-black, like a room with one lamp on. DS4 Hub uses the same colors so the merged pages look like one app.
"""
import math
import os
import re
import weakref

import cairo
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, GObject, Gtk, Pango

import sysutil as su

CSS = b"""
window, .page, stack { background-color: #151012; color: #f4ebe6; }
headerbar { background: #1a1316; border-bottom: 1px solid #2a2024; box-shadow: none; min-height: 46px; }
headerbar .title { color: #f4ebe6; font-weight: bold; }
headerbar .subtitle { color: #b8a7a5; }
button { background: #2b2226; background-image: none; color: #f4ebe6; border: 1px solid #3f3238;
  border-radius: 12px; box-shadow: none; text-shadow: none; -gtk-icon-shadow: none; padding: 5px 12px; }
.linked > button, stackswitcher button { border-radius: 0; }
.linked > button:first-child, stackswitcher button:first-child { border-radius: 12px 0 0 12px; }
.linked > button:last-child, stackswitcher button:last-child { border-radius: 0 12px 12px 0; }
.linked > button:only-child { border-radius: 12px; }
button:hover { background: #382b30; }
button:checked { background: #c9252d; border-color: #e5484d; color: #ffffff; }
button:disabled { color: #857674; background: #1d1619; }
button.go { background: #c9252d; border-color: #e5484d; color: #ffffff; font-weight: bold; }
button.go:hover { background: #dd333b; }
button.go:disabled { background: #3a1d20; border-color: #4a2529; color: #a58a8c; }
button.group-head { background: transparent; border: none; padding: 2px 6px 2px 0; }
button.group-head:hover { background: #271e21; }
button.danger { border-color: #e5484d; color: #ff9a9d; }
.page { padding: 18px 22px 22px 22px; }
.page-top { padding: 18px 22px 0 22px; }  /* the name and the tabs above a page */
.now { font-size: 115%; font-weight: bold; padding: 0 6px; }
.th-side { background: #181114; border-right: 1px solid #2a2024; }
.th-side row { padding: 9px 14px; color: #d6c7c4; border-left: 3px solid transparent; }
.th-side row:selected { background: #2a2024; color: #ffffff; border-left-color: #e5484d; }
.th-side row:hover { background: #21191c; }
.th-side row.head, .th-side row.head:hover, .th-side row.head:selected { background: transparent; border-left-color: transparent;
  padding: 14px 14px 4px 14px; }
button.side-set { background: transparent; border: none; border-top: 1px solid #2a2024; border-left: 3px solid transparent; border-radius: 0; padding: 11px 14px; }
button.side-set label { color: #d6c7c4; }
button.side-set:hover { background: #21191c; }
button.side-set.here { background: #2a2024; border-left-color: #e5484d; }
button.side-set.here label { color: #ffffff; }
button.gear.here { background: #c9252d; border-color: #e5484d; color: #ffffff; }
button.side-set.side-back { border-top: none; border-bottom: 1px solid #2a2024; margin-bottom: 6px; }
.card.rows { padding: 2px 16px; }
.srow { padding: 11px 0; border-top: 1px solid #2e2428; }
.srow:first-child { border-top: none; }
.badge { background: #c9252d; color: #ffffff; border-radius: 9px; padding: 1px 8px; font-size: 80%; font-weight: bold; }
.search-hit { background-color: rgba(229, 72, 77, 0.30); border-radius: 8px; }
.th-edit entry { background: #21191c; border: 1px solid #382b30; border-radius: 8px; color: #f4ebe6; }
.side-head { font-size: 78%; font-weight: bold; color: #9d8c8b; letter-spacing: 1px; }
.th-side row.head:hover .side-head { color: #e5484d; }
.card { background: #1f181b; border: 1px solid transparent; border-radius: 18px; padding: 14px 16px; }
frame.card { padding: 0; }  /* Wi-Fi Hub's cards are frames, with a border of their own inside: one is enough */
frame.card > border { border: none; }
frame.card.active { border-color: #e5484d; }
.h1 { font-weight: bold; font-size: 150%; }
.hello { font-weight: bold; font-size: 190%; }
.song { font-weight: bold; font-size: 150%; }
.huge { font-weight: bold; font-size: 250%; }
.mid { font-size: 140%; }
.clock { font-size: 860%; font-weight: 300; }
.night { background-color: #0d090b; }
.rooms button { padding: 5px 17px; }
.rooms button.here { background: #c9252d; border-color: #e5484d; color: #ffffff; }
.lamp { padding: 26px 30px 30px 30px; }
.page.lamp { background-color: transparent; }  /* or it would cover the light (Light, below) */
/* two lamps: one by the hello, one low on the other side in your accent color. The first follows the time of day */
.lamp.evening { background-image: radial-gradient(1200px 560px at 20% 0px, rgba(255, 150, 90, 0.17), rgba(255, 120, 90, 0.07) 50%, rgba(255, 110, 90, 0)),
  radial-gradient(1100px 620px at 86% 100%, rgba(229, 72, 77, 0.11), rgba(229, 72, 77, 0.04) 55%, rgba(229, 72, 77, 0)); }
.lamp.morning { background-image: radial-gradient(1200px 560px at 20% 0px, rgba(255, 205, 130, 0.17), rgba(255, 180, 120, 0.06) 50%, rgba(255, 160, 110, 0)),
  radial-gradient(1100px 620px at 86% 100%, rgba(229, 72, 77, 0.08), rgba(229, 72, 77, 0.03) 55%, rgba(229, 72, 77, 0)); }
.lamp.afternoon { background-image: radial-gradient(1200px 560px at 20% 0px, rgba(255, 180, 110, 0.15), rgba(255, 150, 100, 0.06) 50%, rgba(255, 130, 100, 0)),
  radial-gradient(1100px 620px at 86% 100%, rgba(229, 72, 77, 0.09), rgba(229, 72, 77, 0.03) 55%, rgba(229, 72, 77, 0)); }
/* after midnight: the first one turned down low */
.lamp.late { background-image: radial-gradient(1000px 440px at 20% 0px, rgba(255, 130, 80, 0.09), rgba(255, 105, 80, 0.03) 50%, rgba(255, 95, 80, 0)),
  radial-gradient(1100px 620px at 86% 100%, rgba(229, 72, 77, 0.08), rgba(229, 72, 77, 0.03) 55%, rgba(229, 72, 77, 0)); }
.lamp .card, .lamp button.door { background-color: #282023; box-shadow: inset 0 1px rgba(255, 220, 200, 0.06); }
.lamp button.door:hover { background-color: #332a2e; }
.lamp button.door:checked { background-color: #3a1d20; }
.lamp .card .card { background-color: #30272b; }
.lamp .card.song-card { background: transparent; box-shadow: none; }
.lamp .card.slim { padding: 7px 16px; }
.lamp .linked > button:checked { background: #4a2529; }
.shelf-item { background: #33292d; border: 1px solid transparent; border-radius: 14px; padding: 9px 16px; box-shadow: inset 0 1px rgba(255, 220, 200, 0.06); }
.shelf-item { min-height: 34px; }
.volume scale, .bright scale { padding: 12px 3px; }
.shelf-item:hover { background: #3f3338; }
.shelf-item:disabled { background: #251d20; }
.shelf-pair { background: #33292d; border-radius: 14px; box-shadow: inset 0 1px rgba(255, 220, 200, 0.06); }
.shelf-pair .shelf-item { background: transparent; box-shadow: none; }
.shelf-pair .shelf-item:hover { background: rgba(255, 220, 200, 0.06); }
button.chip { background: rgba(255, 225, 215, 0.055); border: 1px solid transparent; border-radius: 19px; padding: 4px 15px; min-height: 28px; box-shadow: none; }
button.chip:hover { background: rgba(255, 225, 215, 0.12); }
button.chip:disabled { background: transparent; }
.chip-pair { background: rgba(255, 225, 215, 0.055); border-radius: 19px; }
.chip-pair button.chip { background: transparent; padding-right: 8px; }
.chip-pair button.chip:hover { background: rgba(255, 225, 215, 0.07); }
.chip-pair button.round { padding: 6px; }
.lively { font-size: 92%; color: #f4ebe6; }
button.outpick { padding: 3px 11px; border-color: transparent; background: rgba(0, 0, 0, 0.28); }
button.outpick:hover { background: rgba(0, 0, 0, 0.45); }
button.mood { padding: 5px 11px; border-color: transparent; background: rgba(0, 0, 0, 0.22); }
button.mood:hover { background: rgba(0, 0, 0, 0.42); }
button.mood:checked { background: #4a2529; border-color: #e5484d; }
scrolledwindow undershoot.top, scrolledwindow undershoot.bottom { background: none; }  /* the theme's dashed line for "there's more" */
.card .card { background: #291f23; border-radius: 14px; }
.card.song-card { background: transparent; }
.song-card levelbar trough { background: rgba(0, 0, 0, 0.35); }
.song-card .side-head { color: #b8a7a5; }
.song-card .keys { margin-left: -11px; }  /* so the first drawing lines up with the text */
.h { font-weight: bold; font-size: 115%; }
.b { font-weight: bold; }
.dim { color: #b8a7a5; }
.small { font-size: 88%; }
.big { font-size: 190%; font-weight: bold; }
.ok { color: #7ee0a1; }
.bad { color: #ff7b7f; }
.warnc { color: #ffcf6e; }
.mono { font-family: monospace; }
.foot { background: #1a1316; border-top: 1px solid #2a2024; padding: 6px 14px; color: #b8a7a5; font-size: 92%; }
.warn { background: #3a1d20; color: #ffd9da; padding: 8px 14px; border-radius: 12px; }
.note { background: #251b1e; color: #ddcfcb; padding: 8px 12px; border-radius: 12px; border-left: 3px solid #e5484d; }
entry, spinbutton, textview text, textview { background: #181114; color: #f4ebe6; border-color: #3f3238;
  caret-color: #ff5a5f; box-shadow: none; }
entry { border: 1px solid #3f3238; border-radius: 11px; min-height: 30px; padding: 0 9px; }
spinbutton { border: 1px solid #3f3238; border-radius: 11px; }
spinbutton entry { border: none; }
spinbutton button { border: none; border-radius: 0; background: transparent; padding: 2px 6px; }
selection, entry selection { background: #c9252d; color: #ffffff; }
switch { background: #33282c; border: 1px solid #493a40; border-radius: 14px; }
switch:checked { background: #c9252d; border-color: #e5484d; }
switch slider { background: #f4ebe6; border: none; border-radius: 12px; min-width: 20px; min-height: 20px; }
scale trough { background: #33282c; border: none; border-radius: 4px; min-height: 6px; }
scale highlight { background: #e5484d; border: none; border-radius: 4px; }
scale slider { background: #f4ebe6; border: none; box-shadow: none; border-radius: 50%; min-width: 18px; min-height: 18px; margin: -9px; }
scale value { color: #b8a7a5; margin-left: 9px; }  /* clear of the knob when it's all the way up */
levelbar trough { background: #33282c; border: none; border-radius: 4px; min-height: 8px; }
levelbar block.filled { background: #e5484d; border-radius: 4px; }
levelbar block { border-color: transparent; }  /* the theme draws a green or orange edge around it */
levelbar block.empty { background: transparent; }
levelbar.q-excellent block.filled { background: #3fb950; }  /* how good the Wi-Fi is */
levelbar.q-good block.filled { background: #56d364; }
levelbar.q-okay block.filled { background: #d29922; }
levelbar.q-weak block.filled { background: #db6d28; }
levelbar.q-rough block.filled { background: #f85149; }
levelbar.thin trough { min-height: 4px; padding: 0; }
levelbar.thin block { min-height: 4px; border: none; }
levelbar.cool block.filled { background: #4fb6c9; }
levelbar.bat block.filled { background: #5fd38d; }
levelbar.bat.lowbat block.filled { background: #ff5a5f; }
menu, popover, .background.csd menu { background: #241b1f; color: #f4ebe6; }
menuitem:hover { background: #c9252d; color: #ffffff; }
combobox button { padding: 4px 10px; }
.fold > title { padding: 8px 10px 8px 6px; border-radius: 11px; }
.fold > title:hover { background: #2b2226; }
.fold-in { padding: 6px 4px 12px 28px; }
.tool button { padding: 3px 12px; min-height: 24px; }
expander combobox arrow { -gtk-icon-source: -gtk-icontheme("pan-down-symbolic"); }
dialog, messagedialog, dialog .dialog-vbox, messagedialog box { background: #151012; color: #f4ebe6; }
checkbutton check, radiobutton radio { background: #181114; border: 1px solid #675860; color: #ffffff; }
checkbutton check:checked, radiobutton radio:checked { background: #c9252d; border-color: #e5484d; }
/* our own tick and dot: the theme's are little pictures in its own color, and square boxes around round buttons look broken */
checkbutton check { border-radius: 4px; -gtk-icon-source: none; }
checkbutton check:checked { -gtk-icon-source: -gtk-icontheme("object-select-symbolic"); }
radiobutton radio { border-radius: 50%; -gtk-icon-source: none; }
radiobutton radio:checked { background: #ffffff; box-shadow: inset 0 0 0 5px #c9252d; }
scrollbar, scrollbar trough { background: transparent; border: none; }
scrollbar slider { background: #574850; }
tooltip, tooltip.background { background: #241b1f; color: #f4ebe6; }
list, list row { background: transparent; color: #f4ebe6; }
list row label, checkbutton label, radiobutton label { color: #f4ebe6; }
treeview.view { background: #181114; color: #f4ebe6; }
treeview.view header button { border-radius: 0; }
treeview.view:selected { background: #c9252d; }
infobar { background: transparent; }
placessidebar, placessidebar list, placessidebar viewport { background: #181114; color: #f4ebe6; }  /* the folders in "Choose a file" */
placessidebar row:selected { background: #2a2024; }
.say { font-size: 112%; color: #ff9a9d; }
button.sayer { background: transparent; border: none; padding: 0; min-height: 0; }
.swap { background: rgba(0, 0, 0, 0.25); border-radius: 10px; padding: 2px 9px; color: #b8a7a5; }
button.sayer:hover .swap { background: rgba(0, 0, 0, 0.5); }
button.sayer:hover label { color: #f4ebe6; }
button.tile { background: transparent; border: none; padding: 6px 8px; margin: 0 -8px; }
button.tile:hover { background: #2b2226; }
button.pin { padding: 8px 16px; border-color: transparent; border-radius: 14px; }
button.small-pin { padding: 3px 11px; }
button.quiet { background: transparent; border: none; padding: 2px 8px; color: #b8a7a5; }
button.quiet:hover { background: #2b2226; color: #f4ebe6; }
button.round { padding: 9px; border-radius: 50%; }
.rating { margin-left: -4px; }  /* so the heart lines up with the text */
button.mode { padding: 7px; min-width: 0; min-height: 0; }
button.mode .icon { color: #9d8c8b; }
button.mode.on { background: rgba(255, 235, 225, 0.13); }
button.mode.on .icon { color: #ff9a9d; }
button.mode.maybe { box-shadow: inset 0 0 0 1px rgba(255, 235, 225, 0.22); }
button.love, button.star { background: transparent; border: none; padding: 5px 4px; border-radius: 9px; }
button.love { margin-right: 8px; }
button.love .icon, button.star .icon { color: #9d8c8b; }
button.love:hover, button.star:hover { background: rgba(255, 235, 225, 0.1); }
button.love.on .icon { color: #ff5a5f; }
button.star.on .icon { color: #ffc65c; }
button.cover { padding: 0; background: transparent; border: none; color: #ff9a9d; }
button.cover:hover { opacity: 0.85; }
button.album { padding: 6px; background: transparent; border: none; border-radius: 16px; color: #ff9a9d; }
button.album label.b { color: #f4ebe6; }
button.album:hover { background: rgba(255, 235, 225, 0.07); }
button.cover:disabled { background: transparent; color: #ff9a9d; }
button.poster { padding: 4px 4px 6px 4px; background: transparent; border: none; border-radius: 15px; }
button.poster:hover { background: rgba(255, 235, 225, 0.07); }
.more-face { background: rgba(255, 225, 215, 0.055); border-radius: 11px; }
button.keep-on { background: #c9252d; border: none; border-radius: 14px; padding: 9px 18px; color: #ffffff; }
button.keep-on .icon { color: #ffffff; }
button.keep-on:hover { background: #dd333b; }
button.chip:checked { background: #4a2529; border-color: #e5484d; }
button.chip.here:disabled, button.chip.here:disabled label { background: #3a1d20; border-color: transparent; color: #ece4e1; }
button.quiet:disabled .icon { color: #57494d; }
.asked { background: #3a1d20; border-radius: 16px; padding: 9px 15px; }
.code { background: #110c0e; border-radius: 12px; padding: 10px 12px; }
.code label { font-family: monospace; font-size: 94%; }
.code button label { font-family: inherit; }
.composer { background: #1a1316; border-top: 1px solid #2a2024; padding: 12px 22px 14px 22px; }
.composer .typing { background: #181114; border: 1px solid #3f3238; border-radius: 14px; padding: 8px 12px; }
.composer textview, .composer textview text { background: transparent; }
button.door { background: #1f181b; border: 1px solid transparent; border-radius: 18px; padding: 18px 12px; }
button.door:hover { background: #2b2226; border-color: #3f3238; }
button.door:checked { background: #3a1d20; border-color: #e5484d; color: #f4ebe6; }
* { outline-color: #ff9a9d; outline-style: solid; outline-width: 2px; -gtk-outline-radius: 9px; }  /* where you are with the Tab key. Only drawn while you use the keyboard */
button.pin, button.small-pin, button.tile, button.door, button.quiet, button.cover, button.album, button.shelf-item, button.chip, button.poster, button.mood, button.outpick, button.sayer, button.love, button.star, button.side-set { outline: 2px solid #ff9a9d; outline-offset: -3px; -gtk-outline-radius: 10px; }
.phone-tip-window { background: transparent; }
.phone-tip { background: #2f2328; border: 1px solid #ff9a9d; border-radius: 14px; padding: 12px 16px; }
.icon { color: #ff9a9d; }
.look-bad { border-color: #ff7b7f; }
.look-warn { border-color: #6b5a34; }
flowbox, flowboxchild { background: transparent; padding: 0; }
.found { background: #151012; }
.found row { padding: 10px 22px; border-bottom: 1px solid #2a2024; }
.found row:selected, .found row:hover { background: #2a2024; }
headerbar entry { background: #130e10; border: 1px solid #3f3238; border-radius: 12px; }
.th-edit row { padding: 3px 6px 3px 10px; }
.th-edit row.edit-head { padding-top: 12px; }
.th-edit row.edit-head entry { font-weight: bold; min-height: 26px; }
.th-edit row button { padding: 2px 6px; min-height: 0; }
.th-side row.drop-above { box-shadow: inset 0 3px 0 0 #e5484d; }
.th-side row.drop-below { box-shadow: inset 0 -3px 0 0 #e5484d; }
.swatch { border-radius: 14px; min-width: 22px; min-height: 22px; padding: 0; border: 2px solid transparent; }
.swatch:checked { border-color: #ffffff; }
"""

# White letters go on main and hover, so those can't be too bright (a test checks: 4.5 to 1).
# Accent colours: (main, bright, hover, dark bg, dark border, light text)
ACCENTS = {
    "red": ("Red", "#c9252d", "#e5484d", "#dd333b", "#3a1d20", "#4a2529", "#ff9a9d"),
    "purple": ("Purple", "#6a46e0", "#7b5cff", "#7855ea", "#241c3d", "#30264f", "#c3b4ff"),
    "cyan": ("Cyan", "#087486", "#00c2db", "#097d92", "#10303a", "#16404c", "#8ee9f5"),
    "green": ("Green", "#1b7f49", "#33c27a", "#1d874e", "#15301f", "#1d4029", "#9eeec0"),
    "orange": ("Orange", "#b05314", "#f08a3c", "#bb5a19", "#3a2514", "#4c3019", "#ffc699"),
    "pink": ("Pink", "#c2286f", "#ec4c97", "#d0307c", "#3a1a2a", "#4c2237", "#ffa6cf"),
    "blue": ("Blue", "#2459c9", "#4a7ef0", "#3069dd", "#18233d", "#1f2e52", "#a9c3ff"),
}
SIZES = {"small": ("Small", "9pt"), "normal": ("Normal", None), "large": ("Large", "11.5pt"),
         "larger": ("Larger", "13pt")}
_providers = []

# "Strong contrast" in Settings: black and white, and an edge around everything you can press
CONTRAST = """
window, .page, stack, dialog, messagedialog, dialog .dialog-vbox, messagedialog box, .found, .night { background-color: #000000; color: #ffffff; }
label, list row label, checkbutton label, radiobutton label, .th-side row { color: #ffffff; }
.dim, .side-head, headerbar .subtitle, .foot, .swap, button.quiet, scale value, .song-card .side-head { color: #ece4e1; }
headerbar, .th-side, .foot, .composer { background: #000000; border-color: #b9adb1; }
.card, .lamp .card, .lamp .card .card, .card .card, button.door, .lamp button.door, .note, .warn, .phone-tip { background: #0d0a0b; border: 1px solid #b9adb1; }
button, .shelf-item, button.pin, button.small-pin, button.shelf-item, button.chip, button.mood, button.outpick, .chip-pair, .shelf-pair, entry, spinbutton, .composer .typing { border: 1px solid #d8ced1; }
button { background: #17110f; color: #ffffff; }
button.album, button.poster, button.cover, button.sayer, button.love, button.star, .chip-pair button, .shelf-pair .shelf-item, spinbutton button, button.group-head { border-color: transparent; }
button:disabled, button:disabled label, button.go:disabled, button.quiet:disabled .icon { color: #b9adb1; background: #000000; border-color: #7d7276; }
entry, spinbutton, textview text, textview, treeview.view { background: #000000; color: #ffffff; }
switch { background: #000000; border: 2px solid #ffffff; }
switch:checked { background: #c9252d; border-color: #ffffff; }
scale trough, levelbar trough { background: #4b4145; border: 1px solid #d8ced1; }
menu, popover, tooltip, tooltip.background { background: #000000; border: 1px solid #ffffff; color: #ffffff; }
.icon, button.mode .icon, button.love .icon, button.star .icon, .say { color: #ffffff; }
button.go, button:checked, .rooms button.here, button.gear.here { background: #c9252d; border: 2px solid #ffffff; color: #ffffff; }
.bad { color: #ff9ea1; }
.th-side row:selected, button.side-set.here { background: #c9252d; color: #ffffff; }
button.side-set { border-color: transparent; border-top-color: #b9adb1; }
button.side-set.side-back { border-bottom-color: #b9adb1; }
.srow { border-top-color: #7d7276; }
button.side-set label { color: #ffffff; }
"""

# ------------------------------------------------------------------ full screen: everything a bit bigger, instead of small in the middle
ZOOM = 1.0
FITS = 1500, 850     # the window all of this was drawn for. A screen that's twice as big shows it twice as big
MOST_ZOOM = 2.6
COLUMN = 1100        # an ordinary page gets no wider than this (at zoom 1), or a switch ends up a meter from its name
SIDE = 210           # the page list
_zoomed = weakref.WeakSet()  # the icons


def zoom_for(wide, high):
    """How much bigger things can be on a screen of this size. Never smaller."""
    return round(max(1.0, min(wide / FITS[0], high / FITS[1], MOST_ZOOM)), 2)


def px(n):
    """So many pixels, at the zoom we have now."""
    return round(n * ZOOM)


def set_zoom(k):
    """Text, icons and what's in the style sheets. Pages ask px() for the rest when they arrange themselves. True if it changed."""
    global ZOOM
    if k == ZOOM:
        return False
    ZOOM = k
    install_css(_bump[0])
    for icon in list(_zoomed):
        icon.fit()
    return True


def zoomed(css):
    """The pixels in a style sheet. Lines of 1 stay thin."""
    if ZOOM == 1:
        return css
    return re.sub(rb"(?<![\w.#])(\d+)px", lambda m: m[0] if int(m[1]) < 2 else b"%dpx" % px(int(m[1])), css)


def full_css(wide):
    """What's different on a full screen that's this wide."""
    edge = max(px(22), (wide - px(SIDE) - px(COLUMN)) // 2)
    return f"""
.full headerbar {{ padding: {px(3)}px {px(14)}px; }}
.full .foot {{ background: rgba(26, 19, 22, 0.94); border: none; border-radius: {px(12)}px; margin: 0 {px(14)}px {px(10)}px {px(14)}px; }}
.full .page {{ padding-left: {edge}px; padding-right: {edge}px; padding-bottom: {px(56)}px; }}
.full .page.lamp {{ padding-left: {px(30)}px; padding-right: {px(30)}px; }}
.full .page-top {{ padding-left: {edge}px; padding-right: {edge}px; }}
""".encode()


def lamps(one, two, by_cover=False):
    """Home's two lamps in other colors, a little stronger than the usual ones. by_cover: the first one is behind the big cover."""
    glow = lambda c, *much: [f"rgba({c[0]}, {c[1]}, {c[2]}, {a})" for a in much]  # noqa: E731
    a, b, c = glow(one, 0.2, 0.085, 0)
    d, e, f = glow(two, 0.15, 0.055, 0)
    return zoomed((f".lamp {{ background-image: radial-gradient({'1300px 820px at 22% 30%' if by_cover else '1200px 600px at 20% 0px'}, {a}, {b} 50%, {c}), "
            f"radial-gradient(1100px 640px at 86% 100%, {d}, {e} 55%, {f}); }}").encode())


class Light:
    """The lamps behind a room. They're big and soft, and slow to work out, so that's done once, small, and stretched from then on.
    Straight from the style sheet, all of it would be worked out again whenever anything on the page moves."""
    SMALL, FADE = 6, 420  # how much smaller, and ms from one color to the next

    def __init__(self, room):
        self.room, self.css, self.part = room, b"", ""
        self._made = self._was = self._t0 = None  # ((what for), the picture), the one it fades away from, and since when
        room.connect("draw", self._draw)

    def set(self, css=None, part=None):
        """css: from lamps(), or b"" for the time of day. part: which one that is (daily.PARTS)."""
        css, part = self.css if css is None else css, self.part if part is None else part
        if (css, part) == (self.css, self.part):
            return
        self.css, self.part = css, part
        if self._made and self.room.get_mapped() and Gtk.Settings.get_default().get_property("gtk-enable-animations"):
            self._was, first = self._made, self._t0 is None
            self._t0 = self.room.get_frame_clock().get_frame_time() / 1000
            if first:
                self.room.add_tick_callback(self._step)
        self.room.queue_draw()

    def _far(self):
        """How far it has faded, 0 to 1."""
        return min(1, (self.room.get_frame_clock().get_frame_time() / 1000 - self._t0) / self.FADE)

    def _step(self, *_):
        self.room.queue_draw()
        if self._far() < 1:
            return True
        self._t0 = self._was = None
        return False

    def _picture(self, w, h):
        import sysutil as su
        key = w, h, self.css, self.part, ZOOM, su.conf_get("accent", "red")
        if not self._made or self._made[0] != key:
            look = cls(Gtk.Box(), "lamp", *[self.part] * bool(self.part))  # never shown: it only knows what a lamp looks like
            own = Gtk.CssProvider()
            own.load_from_data(self.css)
            look.get_style_context().add_provider(own, Gtk.STYLE_PROVIDER_PRIORITY_USER)
            pic = cairo.ImageSurface(cairo.FORMAT_ARGB32, -(-w // self.SMALL) + 1, -(-h // self.SMALL) + 1)
            cr = cairo.Context(pic)
            cr.scale(1 / self.SMALL, 1 / self.SMALL)
            Gtk.render_background(look.get_style_context(), cr, 0, 0, w, h)
            self._made = key, pic
        return self._made[1]

    def _draw(self, room, cr):
        """Before the room draws itself, so it's behind everything."""
        import sysutil as su
        a = room.get_allocation()
        if a.width < 2 or a.height < 2 or su.conf_get("contrast", False):
            return False
        new, p = self._picture(a.width, a.height), 1 if self._t0 is None else self._far()
        for (pic, much) in ([(self._was[1], 1 - p)] if self._was else []) + [(new, p)]:
            if much > 0:
                cr.save()
                cr.scale(self.SMALL, self.SMALL)
                cr.set_source_surface(pic, 0, 0)
                cr.get_source().set_filter(cairo.FILTER_BILINEAR)
                cr.paint() if much == 1 else cr.paint_with_alpha(much)
                cr.restore()
        return False


def themed_css(css=CSS):
    """In your accent color."""
    import sysutil as su
    acc = ACCENTS.get(su.conf_get("accent", "red"), ACCENTS["red"])
    css = css.decode()
    _n, main, bright, hover, dbg, dbd, light = acc
    r, g, b = (int(bright[i:i + 2], 16) for i in (1, 3, 5))
    for old, new in (("#c9252d", main), ("#e5484d", bright), ("#dd333b", hover), ("#3a1d20", dbg),
                     ("#4a2529", dbd), ("#ff9a9d", light), ("#ff5a5f", bright),
                     ("rgba(229, 72, 77,", f"rgba({r}, {g}, {b},")):
        css = css.replace(old, new)
    return css.encode()


def desktop_text():
    """How big your desktop's own letters are, in points."""
    font = Pango.FontDescription(Gtk.Settings.get_default().get_property("gtk-font-name") or "Sans 10")
    return (font.get_size() / Pango.SCALE) or 10


def sized_css():
    """All of it: in your accent color and your text size."""
    import sysutil as su
    css = themed_css().decode()
    size = SIZES.get(su.conf_get("text_size", "normal"), SIZES["normal"])[1]
    if ZOOM != 1:
        size = f"{(float(size[:-2]) if size else desktop_text()) * ZOOM:.2f}pt"
    if size:
        css += f"\nwindow, menu, tooltip, dialog {{ font-size: {size}; }}\n"
    if su.conf_get("contrast", False):
        css += themed_css(CONTRAST.encode()).decode()
    if su.conf_get("side_compact", False):
        css += "\n.th-side row { padding: 5px 14px; }\n.th-side row.head { padding: 9px 14px 2px 14px; }\n"
    return zoomed(css.encode())


# The controller's ring. A sheet of its own, one notch above the rest: whatever a button looks like, you always see where you are
RING = b"""
.pad-here { outline: none; box-shadow: 0 0 0 3px #ff9a9d, 0 0 18px 4px rgba(229, 72, 77, 0.55); }
.pad-held { box-shadow: 0 0 0 3px #ffffff, 0 0 18px 4px rgba(229, 72, 77, 0.8); }
row.pad-here { box-shadow: inset 0 0 0 3px #ff9a9d; }
treeview.pad-here { box-shadow: inset 0 0 0 3px #ff9a9d; }
.pad-glide, row.pad-glide, treeview.pad-glide { box-shadow: none; }  /* the one from glide.py is on it */
"""


_bump = [1]


def install_css(priority_bump=1):
    """Load the look (again: call it after changing the accent, text size or compact page list)."""
    _bump[0] = priority_bump
    keep_still()
    screen = Gdk.Screen.get_default()
    for p in _providers:
        Gtk.StyleContext.remove_provider_for_screen(screen, p)
    _providers.clear()
    # one notch above the embedded apps' own sheets so everything matches
    for data, bump in ((sized_css(), priority_bump), (zoomed(themed_css(RING)), priority_bump + 1)):
        css = Gtk.CssProvider()
        css.load_from_data(data)
        Gtk.StyleContext.add_provider_for_screen(screen, css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + bump)
        _providers.append(css)
    Gtk.Settings.get_default().set_property("gtk-application-prefer-dark-theme", True)


def cls(w, *names):
    for n in names:
        w.get_style_context().add_class(n)
    return w


def label(text="", *classes, wrap=False, x=0.0, sel=False, markup=False):
    l = Gtk.Label(xalign=x)
    if markup:
        l.set_markup(text)
    else:
        l.set_text(text)
    if wrap:
        l.set_line_wrap(True)
        l.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        l.set_max_width_chars(80)
    l.set_selectable(sel)
    return cls(l, *classes)


def button(text, fn, *classes, tip=None):
    b = Gtk.Button(label=text)
    b.connect("clicked", lambda *_: fn())
    if tip:
        b.set_tooltip_text(tip)
    return cls(b, *classes)


def hbox(*widgets, gap=8, expand_first=False):
    b = Gtk.Box(spacing=gap)
    for i, w in enumerate(widgets):
        b.pack_start(w, expand_first and i == 0, expand_first and i == 0, 0)
    return b


def vbox(*widgets, gap=8):
    b = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=gap)
    for w in widgets:
        b.pack_start(w, False, False, 0)
    return b


def card(title=None, subtitle=None):
    """A rounded panel. Returns (frame, body_box)."""
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    cls(box, "card")
    if title:
        box.pack_start(label(title, "h"), False, False, 0)
    if subtitle:
        box.pack_start(label(subtitle, "dim", "small", wrap=True), False, False, 0)
    return box, box


def setting_row(title, widget, hint=None):
    """Label on the left (with optional hint underneath), control on the right."""
    left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1, valign=Gtk.Align.CENTER)
    left.pack_start(label(title), False, False, 0)
    if hint:
        left.pack_start(label(hint, "dim", "small", wrap=True), False, False, 0)
    row = Gtk.Box(spacing=12)
    row.pack_start(left, True, True, 0)
    widget.set_valign(Gtk.Align.CENTER)
    row.pack_end(widget, False, False, 0)
    name_it(widget, title, hint or "")
    return row


class Column(Gtk.Box):
    """What's on a page with switches: not wider than this, or a switch ends up far from its name. In the middle of what's left."""
    WIDE = 760

    def __init__(self, *widgets, gap=18):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=gap, halign=Gtk.Align.CENTER)
        for w in widgets:
            self.pack_start(w, False, False, 0)

    def do_get_preferred_width(self):
        least, _wants = Gtk.Box.do_get_preferred_width(self)
        return least, max(least, px(self.WIDE))

    def do_get_request_mode(self):
        return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH


def group(title, *rows, about=None):
    """Settings that belong together: a title, and a card with thin lines between the rows."""
    card_ = cls(vbox(*(cls(r, "srow") for r in rows), gap=0), "card", "rows")
    return vbox(*([label(title, "h")] if title else []), *([label(about, "dim", "small", wrap=True)] if about else []), card_, gap=7)


def combo(options, active=None, fn=None):
    """options: list of (id, text)."""
    c = Gtk.ComboBoxText()
    for oid, text in options:
        c.append(str(oid), text)
    if active is not None:
        c.set_active_id(str(active))
    if fn:
        c.connect("changed", lambda w: w.get_active_id() is not None and fn(w.get_active_id()))
    no_wheel(c)
    return c


def switch(active, fn=None):
    s = Gtk.Switch(active=bool(active))
    if fn:
        s.connect("notify::active", lambda w, _p: fn(w.get_active()))
    return s


def slider(value, lo, hi, step, fn=None, digits=0, width=220, on_release=False):
    s = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, lo, hi, step)
    s.set_value(value)
    s.set_digits(digits)
    s.set_size_request(width, -1)
    s.set_value_pos(Gtk.PositionType.RIGHT)
    no_wheel(s)
    if fn:
        if on_release:
            s.connect("button-release-event", lambda w, _e: (fn(w.get_value()), False)[1])
            s.connect("key-release-event", lambda w, _e: (fn(w.get_value()), False)[1])
        else:
            s.connect("value-changed", lambda w: fn(w.get_value()))
    return s


def spin(value, lo, hi, step, fn=None, digits=0):
    s = Gtk.SpinButton.new_with_range(lo, hi, step)
    s.set_value(value)
    s.set_digits(digits)
    no_wheel(s)
    if fn:
        s.connect("value-changed", lambda w: fn(w.get_value()))
    return s


def no_wheel(w):
    """Scrolling the page shouldn't change sliders/combos you happen to pass over."""
    w.connect("scroll-event", lambda *_: True)
    return w


def level(fraction, cool=False):
    lb = Gtk.LevelBar(min_value=0, max_value=1)
    lb.set_value(max(0.0, min(1.0, fraction)))
    lb.set_size_request(160, -1)
    lb.set_valign(Gtk.Align.CENTER)  # next to a button it would grow as tall as the button
    for name in ("low", "high", "full"):
        lb.remove_offset_value(name)
    if cool:
        cls(lb, "cool")
    return lb


ICON_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icons")
_shapes = {}


class Icon(Gtk.DrawingArea):
    """One of the drawings in app/icons, in one color: the accent's light shade. They come with the app, so they look
    the same whatever icon theme you use."""

    def __init__(self, name, size=20):
        super().__init__(valign=Gtk.Align.CENTER, halign=Gtk.Align.CENTER)
        self.name, self.size, self.filled = name, size, False
        self.fit()
        _zoomed.add(self)
        cls(self, "icon")
        self.connect("draw", self._draw)

    def change(self, name):
        if name != self.name:
            self.name = name
            self.queue_draw()

    def fill(self, on):
        """Colored in, instead of only its outline."""
        if on != self.filled:
            self.filled = on
            self.queue_draw()

    def resize(self, size):
        if size != self.size:
            self.size = size
            self.fit()

    def fit(self):
        self.set_size_request(px(self.size), px(self.size))

    def shape(self, k):
        """The drawing itself, for a screen where everything is k times as big."""
        big = px(self.size) * k
        key = (self.name, self.filled, big, k)
        if key not in _shapes:
            try:
                with open(os.path.join(ICON_DIR, self.name + ".svg"), "rb") as f:
                    svg = f.read()
                if self.filled:
                    svg = svg.replace(b'fill="none"', b'fill="currentColor"')
                svg = svg.replace(b"currentColor", b"#ffffff")
                pix = GdkPixbuf.Pixbuf.new_from_stream_at_scale(
                    Gio.MemoryInputStream.new_from_bytes(GLib.Bytes.new(svg)), big, big, True, None)
                _shapes[key] = Gdk.cairo_surface_create_from_pixbuf(pix, k, None)
            except (OSError, GLib.Error) as e:
                print("icon", self.name, e)
                _shapes[key] = None
        return _shapes[key]

    def _draw(self, _w, cr):
        shape = self.shape(self.get_scale_factor())
        if shape is None:
            return
        ctx, a = self.get_style_context(), self.get_allocation()
        Gdk.cairo_set_source_rgba(cr, ctx.get_color(ctx.get_state()))
        cr.mask_surface(shape, (a.width - px(self.size)) / 2, (a.height - px(self.size)) / 2)


class Tiles(Gtk.Grid):
    """Equal tiles in rows. set_columns() moves them without making new ones, so nothing loses its place."""

    def __init__(self, gap=10, row_gap=8):
        super().__init__(column_homogeneous=True, column_spacing=gap, row_spacing=row_gap)
        self.tiles, self.columns, self.first = [], 1, 1
        self._hold = []  # empty, one behind each place in the first row: GTK gives a column with nothing in it no width at all

    def put(self, w):
        w.set_hexpand(True)
        self.tiles.append(w)
        self.attach(w, 0, 0, 1, 1)
        self.set_columns(self.columns, self.first)

    def set_columns(self, n, first=1, fill=False):
        """n side by side. The first tile takes `first` of those places. fill: the last one takes what's left of its row."""
        self.columns = n = max(1, n)
        self.first = first = max(1, min(first, n))
        while len(self._hold) < n:
            b = Gtk.Box(visible=True)
            self.attach(b, len(self._hold), 0, 1, 1)
            self._hold.append(b)
        while len(self._hold) > n:
            self._hold.pop().destroy()
        x = y = 0
        for i, w in enumerate(self.tiles):
            wide = first if i == 0 else 1
            if x + wide > n:
                x, y = 0, y + 1
            if fill and i == len(self.tiles) - 1:
                wide = n - x
            spot = (x, y, wide)
            x += wide
            for prop, v in zip(("left-attach", "top-attach", "width"), spot):
                if self.child_get_property(w, prop) != v:
                    self.child_set_property(w, prop, v)

    def clear(self):
        for w in self.tiles:
            w.destroy()
        self.tiles = []


class Flow(Gtk.Fixed):
    """Things of any width side by side, and on to the next line when a line is full. Like words on a page. (GTK's FlowBox puts
    them in columns, and cuts off the controller's ring.)"""

    def __init__(self, gap=8, row_gap=8):
        super().__init__()
        self.gap, self.row_gap, self.tiles = gap, row_gap, []

    def put(self, w):
        self.tiles.append(w)
        self.add(w)

    def clear(self):
        for w in self.tiles:
            w.destroy()
        self.tiles = []

    def _lines(self, width):
        """[[(widget, how wide)]], line by line."""
        lines, left = [], 0
        for w in self.get_children():
            if not w.get_visible():
                continue
            least, wants = w.get_preferred_width()
            wants = max(least, min(wants, width))
            if not lines or wants > left:
                lines.append([])
                left = width
            lines[-1].append((w, wants))
            left -= wants + self.gap
        return lines

    def do_get_request_mode(self):
        return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH

    def do_get_preferred_width(self):
        each = [w.get_preferred_width() for w in self.get_children() if w.get_visible()]
        if not each:
            return 0, 0
        return max(a for a, _b in each), sum(b for _a, b in each) + self.gap * (len(each) - 1)

    def do_get_preferred_height_for_width(self, width):
        lines = self._lines(width)
        high = sum(max(w.get_preferred_height_for_width(wide)[1] for w, wide in line) for line in lines) + self.row_gap * max(0, len(lines) - 1)
        return high, high

    def do_get_preferred_height(self):
        return self.do_get_preferred_height_for_width(self.do_get_preferred_width()[1])

    def do_size_allocate(self, a):
        self.set_allocation(a)
        y = a.y
        for line in self._lines(a.width):
            x, high = a.x, max(w.get_preferred_height_for_width(wide)[1] for w, wide in line)
            for w, wide in line:
                r = Gdk.Rectangle()
                r.x, r.y, r.width, r.height = x, y, wide, high
                w.size_allocate(r)
                x += wide + self.gap
            y += high + self.row_gap
        r = Gdk.Rectangle()  # what's drawn may stick out a little: the ring does
        r.x, r.y, r.width, r.height = a.x - 24, a.y - 24, a.width + 48, a.height + 48
        self.set_clip(r)


def even_columns(n, most):
    """Columns for n tiles when `most` fit side by side, so no row ends up with one lonely tile: 7 in 6 is 4 + 3."""
    return math.ceil(n / math.ceil(n / max(1, most))) if n else 1


def chars_wide(w, n):
    """How wide n average letters are in this widget, so layouts follow the text size you picked."""
    return w.create_pango_layout("n" * 20).get_pixel_size()[0] * n / 20


def describe(w, name, text=""):
    """What a screen reader says for it."""
    a = w.get_accessible()
    a.set_name(name)
    if text:
        a.set_description(text)
    return w


CONTROLS = Gtk.Button, Gtk.Switch, Gtk.Range, Gtk.Entry, Gtk.TreeView, Gtk.TextView


def _inside(combo):
    """The parts of a dropdown you can get to with the Tab key."""
    out = []

    def look(x):
        if isinstance(x, (Gtk.ToggleButton, Gtk.Entry)):
            out.append(x)
        elif isinstance(x, Gtk.Container):
            x.forall(look)
    combo.forall(look)
    return out


def name_it(w, name, text=""):
    """A name for a screen reader to say, or it only says "switch". For a box: for what's in it. What has a name keeps it."""
    a, name = w.get_accessible(), " ".join(name.split())
    if isinstance(w, Gtk.ComboBox):
        for x in _inside(w):
            if isinstance(x, Gtk.ToggleButton):
                def said(*_, x=x):
                    x.get_accessible().set_name(f"{name}: {w.get_active_text() or ''}" if isinstance(w, Gtk.ComboBoxText) else name)
                w.connect("changed", said)
                said()
            else:
                describe(x, name, text)
    elif isinstance(w, CONTROLS):
        if not (a.get_name() or "").strip():
            a.set_name(name)
        if text and not a.get_description():
            a.set_description(text)
    elif isinstance(w, Gtk.Container) and not isinstance(w, Gtk.Window):
        for x in w.get_children():
            name_it(x, name)


def _words(w):
    """What's written in it."""
    if isinstance(w, Gtk.Label):
        return w.get_text().strip() if w.get_visible() else ""
    if isinstance(w, CONTROLS) or not isinstance(w, Gtk.Container):
        return ""
    return next((t for t in map(_words, w.get_children()) if t), "")


def _label_of(w):
    """The words before it, or above it."""
    for _ in range(3):
        box = w.get_parent()
        while isinstance(box, Gtk.Bin) and not isinstance(box, Gtk.Window):  # a scroller, a frame
            w, box = box, box.get_parent()
        if not isinstance(box, (Gtk.Box, Gtk.Grid)):
            return ""
        some = box.get_children()
        if isinstance(box, Gtk.Grid):  # (in the order they were put in, backwards)
            at = lambda x: (box.child_get_property(x, "top-attach"), box.child_get_property(x, "left-attach"))  # noqa: E731
            some = sorted((x for x in some if at(x)[0] == at(w)[0]), key=at)
        for x in reversed(some[:some.index(w)]):
            if _words(x):
                return _words(x)
        w = box
    return ""


def name_all(root):
    """Everything in here you can get to but that has no name yet gets one: its tip, its hint, or the words before it."""
    def look(w):
        combo = isinstance(w, Gtk.ComboBox)
        if combo or isinstance(w, CONTROLS) and w.get_can_focus():
            if not getattr(w, "_named", False):
                w._named = True
                tip = w.get_tooltip_text()
                if isinstance(w, Gtk.Button) and not w.get_label():  # only a drawing: its tip can change, like play and pause
                    def said(*_):
                        if w.get_tooltip_text():
                            w.get_accessible().set_name(w.get_tooltip_text())
                    if not (w.get_accessible().get_name() or "").strip():
                        w.connect("notify::tooltip-text", said)
                        said()
                inside = _inside(w) if combo else []
                if not ((inside[0] if inside else w).get_accessible().get_name() or "").strip():
                    name = (w.get_placeholder_text() if isinstance(w, Gtk.Entry) else "") or _label_of(w) or tip
                    if name:
                        name_it(w, name)
            return
        if isinstance(w, Gtk.Container):
            w.forall(look)
    look(root)


def announce(w, text):
    """A screen reader says this now, wherever you are. Without one nothing happens."""
    a = w.get_accessible()
    for signal, more in (("notification", (1,)), ("announcement", ())):  # (what it's called depends on how new ATK is. 1: polite)
        if a is not None and GObject.signal_lookup(signal, type(a)):
            return a.emit(signal, text, *more)


def calm():
    """You don't want things to move or flicker: you said so in Settings, or your desktop has animations off."""
    import sysutil as su
    return bool(su.conf_get("calm", False)) or not Gtk.Settings.get_default().get_property("gtk-enable-animations")


def keep_still():
    """GTK's own animations too, or what your desktop says again."""
    import sysutil as su
    all_ = Gtk.Settings.get_default()
    if su.conf_get("calm", False):
        all_.set_property("gtk-enable-animations", False)
    else:
        all_.reset_property("gtk-enable-animations")


def hideable(w):
    """Hidden until set_visible(True), with everything inside it ready to show.
    (show_all() skips a widget marked no-show-all, so its contents must be shown first.)"""
    w.show_all()
    w.set_no_show_all(True)
    w.hide()
    return w


def scrolled(child):
    sc = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
    sc.add(child)
    return sc


class Shrinks(Gtk.ScrolledWindow):
    """A scroller for a page that rearranges itself when it gets narrow. Without this, how it's arranged for a wide window would
    also be the narrowest it can get, and it would never hear that you want it smaller."""

    def __init__(self, child, letters):
        super().__init__(hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.letters = letters  # this many still fit side by side
        self.add(child)

    def do_get_preferred_width(self):
        least, wants = Gtk.ScrolledWindow.do_get_preferred_width(self)
        least = min(least, int(chars_wide(self, self.letters)))
        return least, max(least, wants)

    def reveal(self, w):
        """Scroll just far enough to see all of w, or its top if it's too big."""
        body, adj = self.get_child().get_child(), self.get_vadjustment()
        at = w.translate_coordinates(body, 0, 0)
        if at and w.get_mapped():
            top, bottom = at[1] - 60, at[1] + w.get_allocated_height() + 30
            if top < adj.get_value() or bottom > adj.get_value() + adj.get_page_size():
                adj.set_value(max(0, min(top, bottom - adj.get_page_size()) if bottom - top <= adj.get_page_size() else top))


def repaint_when_still(win, after=150, at_most=1000):
    """Draw the whole window once more when it stops changing. NVIDIA's Linux driver (580.119.02 and up, fixed in 595.45.04)
    can skip part of a GTK 3 window that changes quickly, which leaves half of the last page showing until the next repaint:
    https://forums.developer.nvidia.com/t/355216"""
    if not su.exists("/proc/driver/nvidia/version"):
        return
    st = {"src": 0, "since": 0, "ours": False}

    def again():
        st["src"], st["ours"] = 0, True
        win.queue_draw()
        return False

    def painted(_clock):
        if st["ours"]:  # that was the extra one. Counting it would go on forever
            st["ours"] = False
            return
        now = GLib.get_monotonic_time() // 1000
        if st["src"]:
            if now - st["since"] > at_most:  # something on the page never stops moving
                return
            GLib.source_remove(st["src"])
        else:
            st["since"] = now
        st["src"] = GLib.timeout_add(after, again)
    win.connect("realize", lambda w: w.get_window().get_frame_clock().connect("after-paint", painted))


def page_box():
    """Standard page body: padded vertical box inside a scroller."""
    body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
    cls(body, "page")  # its edges are CSS padding: GTK paints margins inside a scroller black
    return body


def question(parent, title):
    """A question to add buttons to. From the tray there may be no window to sit on: then it goes in the middle, on top."""
    seen = parent if parent is not None and parent.get_visible() else None
    d = Gtk.MessageDialog(transient_for=seen, modal=True, message_type=Gtk.MessageType.QUESTION,
                          buttons=Gtk.ButtonsType.NONE, text=title)
    if seen is None:
        d.set_title("Tech Station")
        d.set_position(Gtk.WindowPosition.CENTER)
        d.set_keep_above(True)
    return d


def confirm(parent, title, text, ok="Do it", danger=False, cancel="Cancel"):
    d = question(parent, title)
    d.format_secondary_text(text)
    d.add_button(cancel, Gtk.ResponseType.CANCEL)
    b = d.add_button(ok, Gtk.ResponseType.OK)
    cls(b, "danger" if danger else "go")
    r = d.run()
    d.destroy()
    return r == Gtk.ResponseType.OK


def keep_changes(parent, seconds=15):
    """'Keep this display setup?' with a countdown. Returns True to keep."""
    d = question(parent, "Keep these display settings?")
    d.add_button("Revert", Gtk.ResponseType.CANCEL)
    cls(d.add_button("Keep", Gtk.ResponseType.OK), "go")
    left = [seconds]

    def tick():
        left[0] -= 1
        d.format_secondary_text(f"Going back in {left[0]} seconds if you don't answer.")
        if left[0] <= 0:
            d.response(Gtk.ResponseType.CANCEL)
            return False
        return True
    d.format_secondary_text(f"Going back in {seconds} seconds if you don't answer.")
    src = GLib.timeout_add(1000, tick)
    r = d.run()
    GLib.source_remove(src) if left[0] > 0 else None
    d.destroy()
    return r == Gtk.ResponseType.OK


def fmt_secs(s):
    s = int(s)
    if s <= 0:
        return "Never"
    if s < 3600:
        return f"{s // 60} min"
    h, m = divmod(s // 60, 60)
    return f"{h} h" + (f" {m} min" if m else "")


class Page:
    """Base for every tab. Subclasses fill self.body and may poll while visible."""
    id = "page"
    title = "Page"
    icon = "applications-system"
    poll_ms = 0

    def __init__(self, app):
        self.app = app
        self.body = page_box()
        self.widget = scrolled(self.body)
        self._poll_src = None

    def status(self, text):
        self.app.say(text)

    def doing(self):
        """Something quitting would cut short? (what it is, what happens to it if you quit). None: nothing."""
        return None

    def shown(self):
        self.refresh()
        if self.poll_ms and not self._poll_src:
            self._poll_src = GLib.timeout_add(self.poll_ms, self._tick)

    def hidden(self):
        if self._poll_src:
            GLib.source_remove(self._poll_src)
            self._poll_src = None

    def _tick(self):
        self.refresh()
        return True

    def refresh(self):
        pass

    def header(self, title, subtitle=None):
        self.body.pack_start(label(title, "h1"), False, False, 0)
        if subtitle:
            self.body.pack_start(label(subtitle, "dim", wrap=True), False, False, 0)
