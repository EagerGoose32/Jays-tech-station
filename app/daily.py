"""One line a day for the top of Home: a kind word, or a sharp one if you like those better. All of them live in this file, so nothing goes online. Adding one? Keep it short,
plain, and something you'd actually say to a friend. No GTK in here."""
import datetime as dt
import getpass
import pwd
import random

LINES = """You've figured out harder things than today.
Slow progress still counts. Ask any loading bar.
You're allowed to be a beginner at this.
Rest is part of the work.
You don't have to earn a quiet day.
Your curiosity is a real skill.
One small fix today is still a fix.
You've survived every bad day so far. That's a perfect record.
Asking for help is what smart people do sooner.
You're doing better than the voice in your head says.
What you're building matters, even half finished.
It's fine to change your mind. That's called learning.
You bring something to the room nobody else does.
Today doesn't have to be big to be good.
You can restart a day at any hour.
The people who love you aren't keeping score.
Being gentle with yourself is not slacking off.
You notice things other people miss.
Your pace is a real pace.
You're more patient than you give yourself credit for.
Mistakes mean you were actually trying something.
You're allowed to take up space.
You already know more than you did last month.
Good enough is often great.
You don't need permission to be proud of yourself.
Somebody's day is better because you're in it.
You can do one thing at a time. That's all anyone does.
You're not behind. There's no schedule.
The hard part is starting, and you've started plenty of times.
Your weird ideas are usually the good ones.
Nobody has it all figured out. You're in good company.
It's okay to put it down and come back tomorrow.
You handle more than people can see.
You're worth the effort you put into others.
Try the thing. The worst case is a good story.
You get to decide what a good day looks like.
Kindness looks good on you.
You've fixed things people told you to throw away.
Doing it scared still counts as doing it.
There's no wrong way to need a break.
You keep showing up. That's most of it.
Drink some water. You're a houseplant with opinions.
You're a person, not a to-do list.
You're allowed to like what you like.
Saying no to one thing is saying yes to something else.
You can be a work in progress and still be proud.
Someone out there is glad they met you.
You've got good instincts. Trust them a little more.
Little wins stack up.
You don't have to be useful to be wanted.
What you did yesterday was enough.
Every expert once had no idea what they were doing.
You're steadier than you feel.
You can ask the question. Someone else is wondering too.
It's a fresh day, and it hasn't got any mistakes in it yet.
You make things better by poking at them.
Your best changes from day to day, and that's normal.
You belong wherever you decide to learn.
You're allowed to celebrate the small stuff.
Whatever happens today, you'll figure out the next step.""".splitlines()


# The other kind: standing your ground and seeing through people. Word for word from old translations anyone may use: Lionel Giles
# (1910), W. K. Marriott (1908), Joseph Jacobs (1892), J. W. Willis Bund and J. Hain Friswell (1871). Adding one? It has to be
# that old, and checked against the book: the internet is full of things these four never said.
SUN, MAC, GRA, ROC = "Sun Tzu", "Machiavelli", "Baltasar Gracián", "La Rochefoucauld"
SHARP = [(SUN, x) for x in """All warfare is based on deception.
If you know the enemy and know yourself, you need not fear the result of a hundred battles.
Peace proposals unaccompanied by a sworn covenant indicate a plot.
Humble words and increased preparations are signs that the enemy is about to advance.
To secure ourselves against defeat lies in our own hands.
He will win who knows when to fight and when not to fight.
If it is to your advantage, make a forward move; if not, stay where you are.
Anger may in time change to gladness; vexation may be succeeded by content.
Do not swallow bait offered by the enemy.
He who exercises no forethought but makes light of his opponents is sure to be captured by them.""".splitlines()] + [
    (MAC, x) for x in """It is necessary to be a fox to discover the snares and a lion to terrify the wolves.
Every one sees what you appear to be, few really know what you are.
He who seeks to deceive will always find someone who will allow himself to be deceived.
He who believes that new benefits will cause great personages to forget old injuries is deceived.
He who has relied least on fortune is established the strongest.
He who is the cause of another becoming powerful is ruined.""".splitlines()] + [
    (GRA, x) for x in """Do not show your wounded finger, for everything will knock up against it.
Never contend with a man who has nothing to lose.
Never guide the enemy to what he has to do.
Distinguish the man of words from the man of deeds.
When you hear anything favourable keep a tight rein on your credulity.
Flattery is more dangerous than hatred, because it covers the stains which the other causes to be wiped out.""".splitlines()] + [
    (ROC, x) for x in """Our distrust of another justifies his deceit.
We become so accustomed to disguise ourselves to others that at last we are disguised to ourselves.
The true way to be deceived is to think oneself more knowing than others.
It is sometimes necessary to play the fool to avoid being deceived by cunning men.
We are never so easily deceived as when trying to deceive.
The intention of never deceiving often exposes us to deception.
If we never flattered ourselves the flattery of others would not hurt us.
Flattery is base coin to which only our vanity gives currency.
Hypocrisy is the homage vice pays to virtue.
What seems generosity is often disguised ambition, that despises small to run after greater interest.
Interest speaks all sorts of tongues and plays all sorts of characters; even that of disinterestedness.
Truth does not do as much good in the world, as its counterfeits do evil.
We promise according to our hopes; we perform according to our fears.
Usually we only praise to be praised.
There is great ability in knowing how to conceal one's ability.""".splitlines()]


def line(day=None, sharp=False):
    """Today's line: a kind word, or a sharp one. The same all day, and every line gets its turn before any comes back."""
    lines = [f"“{x}” " + who.replace(" ", "\u00a0") for who, x in SHARP] if sharp else LINES
    n = (day or dt.date.today()).toordinal()
    turn, i = divmod(n, len(lines))
    order = list(range(len(lines)))
    random.Random(turn).shuffle(order)  # a new order each time round
    return lines[order[i]]


def account_name():
    """Your first name, if you gave Linux one when you made your account. Otherwise "": a login like jay4257 isn't a name."""
    try:
        full = pwd.getpwnam(getpass.getuser()).pw_gecos.split(",")[0].strip()
    except (KeyError, OSError):
        return ""
    first = full.split()[0] if full else ""
    return first[:1].upper() + first[1:] if first.isalpha() and first.lower() != "root" else ""


PARTS = ("morning", "afternoon", "evening", "late")  # each is also a lamp in ui.py ("night" was taken: it's the black of Dim the lights)


def part(now=None):
    h = (now or dt.datetime.now()).hour
    return "late" if h < 5 else "morning" if h < 12 else "afternoon" if h < 18 else "evening"


# The hello at the top of Home. The first of each is the plain one. ", {}" is your name, and goes away if there is none, so every line
# has to work without it. Adding one? Short, true for anybody, and never a nudge to go to bed or get to work.
HELLO = {
    "morning": """Good morning, {}
Morning, {}
Rise and tinker, {}
Coffee first, {}?
Fresh start, {}
Up and running, {}
What's on the bench today, {}?
Look who's up, {}""",
    "afternoon": """Good afternoon, {}
Afternoon, {}
Back at it, {}
What are we fixing, {}?
How's it going, {}?
There you are, {}
What's the project, {}?
Good to see you, {}""",
    "evening": """Good evening, {}
Evening, {}
Welcome back, {}
What's the plan tonight, {}?
Kick back, {}
Your station's ready, {}
Lights are on, {}
What are we listening to, {}?""",
    "late": """Still up, {}
Night shift, {}?
Hello, night owl
The quiet hours, {}
Midnight oil, {}?
Just us and the fans, {}
One more thing, {}?
The house is quiet, {}""",
}
HELLO = {when: lines.splitlines() for when, lines in HELLO.items()}
# Only on that day, next to the usual ones. By weekday (Monday is 0): not in the small hours, when it still feels like the day before
WEEKDAY = {0: ["New week, {}", "Hello, Monday"], 4: ["Happy Friday, {}", "Made it to Friday, {}"], 5: ["Happy Saturday, {}", "Weekend project, {}?"],
           6: ["Easy Sunday, {}", "Slow Sunday, {}?"]}
# By month and day
DATE = {(1, 1): "Happy New Year, {}", (3, 14): "Happy Pi Day, {}", (5, 4): "May the 4th be with you, {}", (10, 31): "Happy Halloween, {}",
        (12, 24): "Merry Christmas Eve, {}", (12, 25): "Merry Christmas, {}", (12, 31): "Last one of the year, {}"}


def hellos(now=None):
    """[(a hello, how likely)] for this moment."""
    now = now or dt.datetime.now()
    when = part(now)
    usual = HELLO[when]
    out = [(x, 1) for x in usual[1:]] + [(usual[0], 4 if when == "late" else 2)]  # "Still up" is the favorite of the night
    if when != "late":
        out += [(x, 2) for x in WEEKDAY.get(now.weekday(), ())]
    if (now.month, now.day) in DATE:
        out.append((DATE[now.month, now.day], len(out)))  # about half the time
    return out


def pick_hello(last=None, now=None, rnd=random):
    """One of them by chance, never the one you just had."""
    some = [(x, n) for x, n in hellos(now) if x != last]
    return rnd.choices([x for x, _n in some], [n for _x, n in some])[0]


def hello(name, now=None, line=None):
    """What it says, with your name in it. No line: the plain one for the time of day."""
    line = line or HELLO[part(now)][0]
    return line.replace("{}", name) if name else line.replace(", {}", "")
