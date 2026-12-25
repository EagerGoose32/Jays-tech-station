"""One kind line a day for the top of Home. All of them live in this file, so nothing goes online. Adding one? Keep it short,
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


def line(day=None):
    """Today's line. The same all day, and every line gets its turn before any comes back."""
    n = (day or dt.date.today()).toordinal()
    turn, i = divmod(n, len(LINES))
    order = list(range(len(LINES)))
    random.Random(turn).shuffle(order)  # a new order each time round
    return LINES[order[i]]


def account_name():
    """Your first name, if you gave Linux one when you made your account. Otherwise "": a login like jay4257 isn't a name."""
    try:
        full = pwd.getpwnam(getpass.getuser()).pw_gecos.split(",")[0].strip()
    except (KeyError, OSError):
        return ""
    first = full.split()[0] if full else ""
    return first[:1].upper() + first[1:] if first.isalpha() and first.lower() != "root" else ""


def hello(name, now=None):
    h = (now or dt.datetime.now()).hour
    when = "morning" if 5 <= h < 12 else "afternoon" if 12 <= h < 18 else "evening"
    return f"Good {when}, {name}" if name else f"Good {when}"
