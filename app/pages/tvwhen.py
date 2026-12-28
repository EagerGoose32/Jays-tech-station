"""Play this when that happens: the list of what you picked, and the window to pick something. What the events are, and how that works, is in tvtoday.py."""
from gi.repository import Gtk

import kodi
import sysutil as su
import tv
import tvmine
import tvtoday
import ui
import weather
from pages.tvchannel import _dialog

HOURS = (12, 15, 18, 19, 20, 21, 22, 23, 0)
ANY = "any"    # (a dropdown needs a name for any episode)
NEWS, DAYS = "news", "days"


def _clock(hour):
    return "midnight" if hour == 0 else "noon" if hour == 12 else f"{hour % 12} PM" if weather.fahrenheit() else f"{hour}:00"


def often(days):
    """'on 48 days of 2026, so about 4 times a month'"""
    month = days / 12
    if month < 0.7:
        return f"In the news on only {days} days of 2026, so this one can take a while."
    return f"In the news on {days} days of 2026, so about " + ("once a month" if month < 1.5 else f"{round(month)} times a month" if month < 9 else f"{round(days / 52)} times a week") + "."


class Whens:
    """The list. news(on): switches the news on, and says so everywhere."""

    def __init__(self, parent, lib, news, look):
        self.lib, self.news, self.look = lib, news, look
        self.units = tv.units(lib)
        self.d, area = _dialog(parent, "Play this when…")
        self.d.add_button("Close", Gtk.ResponseType.CANCEL)
        area.add(ui.label("Pick an episode or a movie, and what has to happen. If it's in the news, or was in the last 30 days, or on that holiday, it gets on TV. Each day of news counts once.", "dim", "small", wrap=True))
        self.sw = ui.switch(tvtoday.news_on(), self._news)
        self.off = ui.hideable(ui.setting_row("The news is off", self.sw, "So everything here waits, except holidays. On, Tech Station reads Wikipedia's news every 2 hours. Wikipedia doesn't hear what you picked."))
        area.add(self.off)
        self.list_ = ui.vbox(gap=14)
        area.add(self.list_)
        self.add = ui.button("Add one…", self._edit, "go")
        area.add(ui.hbox(self.add))
        self._by_itself(area)
        self._fill()
        self.d.show_all()
        self.d.start_at = self.add

    def _by_itself(self, area):
        """What the TV picks something for on its own, each with a switch."""
        news, days = tvtoday.by_itself()
        area.add(ui.vbox(ui.label("Picked for you", "b"), ui.label("What the TV finds something for by itself, out of what's on your channels. The last 30 days of news count, and what's new or in there a lot goes first. Switch off what you don't want. What's on today already stays.",
                                                                   "dim", "small", wrap=True), gap=2))
        self.switches, mine = {}, tv.on_a_channel(self.lib)
        for title, some, many in (("In the news", news, {tvtoday.TOPIC + t[0]: len(tvtoday.fitting(mine, *t[2:4], grown=True)) for t in tvtoday.TOPICS}), ("Holidays" if su.conf_get("tv_holidays", True) else "Holidays (all off, in TV setup)", days, None)):
            into = ui.vbox(gap=10)
            into.set_margin_top(10)
            fold = Gtk.Expander(label=title, expanded=many is not None)
            fold.add(into)
            for key, name in some:
                sw = self.switches[key] = ui.switch(tvtoday.wanted(key), lambda on, key=key: self._want(key, on))
                n = (many or {}).get(key)
                about = "One of theirs, if they're in arts news or on Wikipedia's front page" if key == tvtoday.PEOPLE else None if n is None else f"{n} of yours fit{'s' * (n == 1)}" if n else "Nothing you have fits yet"
                into.add(ui.setting_row(name, ui.describe(sw, name, about or ""), about))
            area.add(fold)

    def _want(self, key, on):
        tvtoday.want(key, on)
        if on:
            self.look()

    def _news(self, on):
        self.news(on)

    def _fill(self):
        for w in self.list_.get_children():
            w.destroy()
        some = tvtoday.triggers()
        for tr in some:
            its = tvtoday.its_units(tr, self.units)
            self.list_.add(ui.setting_row(self.name_of(tr, its), ui.describe(ui.button("Change…", lambda tr=tr: self._edit(tr)), f"Change {self.name_of(tr, its)}"), self.said(tr, its)))
        if not some:
            self.list_.add(ui.label("Nothing yet.", "dim"))
        self.list_.show_all()
        self.off.set_visible(not tvtoday.news_on())

    @staticmethod
    def name_of(tr, its):
        if tr["kind"] == "movie":
            return tvmine.name_of(its[0][0]) if its else tr["title"].partition(":")[2].title()
        name = its[0][1]["title"] if its else tr["title"].partition(":")[2].title()
        return f"{name}: any episode" if tr.get("episode") is None else f"{name}: {tr.get('name') or kodi.number(tr)}"

    @staticmethod
    def said(tr, its):
        day = tr["event"].startswith(tvtoday.DAY)
        out = f"{tvtoday.called(tr['event'])}, around {_clock(tr['hour'])}" + ("" if day else f". {tvtoday.RESTING.get(tr['rest'], '')}")
        return out + ("" if its else ". You don't have this one, so nothing happens")

    def _edit(self, tr=None):
        changed = When(self.d, self.lib, self.units, tr).run()
        if changed:
            if changed == NEWS and not tvtoday.news_on():
                self.news(True)
            self._fill()
            self.look()

    def run(self):
        self.d.run()
        self.d.destroy()


class When:
    """One of them. run() returns NEWS or DAYS (what it waits for), "gone", or None if nothing changed."""

    def __init__(self, parent, lib, units, tr=None):
        self.tr, self.units = tr, units
        self.d, area = d, area = _dialog(parent, "Play this when…")
        if tr:
            d.add_button("Delete it", Gtk.ResponseType.REJECT)
        d.add_button("Cancel", Gtk.ResponseType.CANCEL)
        self.ok = ui.cls(d.add_button("Save", Gtk.ResponseType.OK), "go")
        event = tr["event"] if tr else "space"
        day = event.startswith(tvtoday.DAY)
        self.kind = ui.combo([(NEWS, "It's in the news"), (DAYS, "It's a holiday")], DAYS if day else NEWS, lambda _k: self._events())
        area.add(ui.setting_row("When", self.kind))
        self.which, self.event = Gtk.Box(), None
        area.add(ui.setting_row("What", self.which))
        self.often = ui.label("", "dim", "small", wrap=True)
        area.add(self.often)
        self.titles = {}
        for x, s in units:
            self.titles.setdefault(tvmine.known_as(s or x), (s or x, []))[1].append(x)
        some = sorted(self.titles.items(), key=lambda t: (t[1][0]["kind"] != "show", kodi.sort_name(t[1][0]["title"])))
        first = tr["title"] if tr and tr["title"] in self.titles else some[0][0] if some else None
        names = [(k, tvmine.name_of(t)) for k, (t, _its) in some]
        self.title = ui.combo([(k, n if len(n) < 40 else n[:38] + "…") for k, n in names], first, lambda _k: self._seasons())
        area.add(ui.setting_row("Play", self.title, "Your shows, and then your movies."))
        self.season_at, self.episode_at, self.season, self.episode = Gtk.Box(), Gtk.Box(), None, None
        self.show_rows = [ui.hideable(ui.setting_row("Season", self.season_at)), ui.hideable(ui.setting_row("Episode", self.episode_at))]
        for row in self.show_rows:
            area.add(row)
        hours = HOURS if not tr or tr["hour"] in HOURS else (*HOURS, tr["hour"])
        self.hour = ui.combo([(h, _clock(h)) for h in hours], tr["hour"] if tr else 20)
        area.add(ui.setting_row("Around", self.hour, "As close to it as the channel gets, and never in the middle of something. If that's over already, it's on after what's up next."))
        self.rest = ui.combo(list(tvtoday.RESTING.items()), tr["rest"] if tr else 7)
        self.rest_row = ui.hideable(ui.setting_row("How often", self.rest, "Some things are in the news every day. News from before you made this counts too, up to 30 days back."))
        area.add(self.rest_row)
        for w, name in ((self.kind, "When"), (self.title, "What to play"), (self.hour, "Around what time"), (self.rest, "How often")):
            ui.describe(w, name)
        self._events(event)
        self._seasons(tr)
        self.ok.set_sensitive(bool(some))
        d.show_all()
        d.start_at = self.kind

    @staticmethod
    def _swap(box, old, new, name):
        if old:
            old.destroy()
        box.add(ui.describe(new, name))
        new.show()
        return new

    def _events(self, event=None):
        day = self.kind.get_active_id() == DAYS
        if day:
            some = [(tvtoday.DAY + n, n[:1].upper() + n[1:]) for n in tvtoday.DAY_NAMES]
        else:
            some = sorted(((k, e[0]) for k, e in tvtoday.EVENTS.items()), key=lambda e: e[1].casefold())
        now = event if event in dict(some) else some[0][0]
        self.event = self._swap(self.which, self.event, ui.combo(some, now, lambda _k: self._how_often()), "What has to happen")
        self.rest_row.set_visible(not day)
        self._how_often()

    def _how_often(self):
        k = self.event.get_active_id()
        said = "Once a year, on the day itself." if k.startswith(tvtoday.DAY) else often(tvtoday.EVENTS[k][3])
        if k == tvtoday.DAY + "Friday the 13th":
            said = "Every Friday the 13th. There's at least one a year."
        if not k.startswith(tvtoday.DAY) and not tvtoday.news_on():
            said += " The news is off now. Save switches it on: Tech Station reads Wikipedia's news every 2 hours, and Wikipedia doesn't hear what you picked."
        self.often.set_text(said)

    def _seasons(self, tr=None):
        t, its = self.titles.get(self.title.get_active_id(), (None, []))
        show = bool(t) and t["kind"] == "show"
        for row in self.show_rows:
            row.set_visible(show)
        if not show:
            return
        there = sorted({e["season"] for e in its})
        now = tr["season"] if tr and tr.get("season") in there else ANY if tr and tr.get("episode") is None and tr["kind"] == "show" else there[0]
        self.season = self._swap(self.season_at, self.season, ui.combo([(ANY, "Any episode")] + [(n, f"Season {n}") for n in there], now, lambda _k: self._episodes()), "Season")
        self._episodes(tr)

    def _episodes(self, tr=None):
        season = self.season.get_active_id()
        self.show_rows[1].set_visible(season != ANY)
        if season == ANY:
            return
        its = [e for e in self.titles[self.title.get_active_id()][1] if e["season"] == int(season)]
        names = [(e["episode"], f"{e['episode']}. {e['title']}") for e in its]
        now = tr["episode"] if tr and tr.get("episode") in dict(names) else names[0][0]
        self.episode = self._swap(self.episode_at, self.episode, ui.combo([(k, n if len(n) < 44 else n[:42] + "…") for k, n in names], now), "Episode")

    def what(self):
        """What you picked, the way tvtoday.py keeps it."""
        key = self.title.get_active_id()
        t, its = self.titles[key]
        out = {"id": self.tr["id"] if self.tr else None, "event": self.event.get_active_id(), "kind": t["kind"], "title": key, "hour": int(self.hour.get_active_id()),
               "rest": 1 if self.kind.get_active_id() == DAYS else int(self.rest.get_active_id())}
        if t["kind"] == "show":
            if self.season.get_active_id() == ANY:
                return {**out, "season": None, "episode": None}
            season, episode = int(self.season.get_active_id()), int(self.episode.get_active_id())
            out.update(season=season, episode=episode, name=next(e["title"] for e in its if (e["season"], e["episode"]) == (season, episode)))
        return out

    def run(self):
        r, out = self.d.run(), None
        if r == Gtk.ResponseType.REJECT:
            if ui.confirm(self.d, "Delete this?", "Only this rule. The episode or movie stays where it is.", ok="Delete it", danger=True):
                tvtoday.drop_trigger(self.tr["id"])
                out = "gone"
        elif r == Gtk.ResponseType.OK:
            tvtoday.save_trigger(self.what())
            out = self.kind.get_active_id()
        self.d.destroy()
        return out
