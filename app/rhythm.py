"""When a picture of the TV goes on the screen. No GTK in here.

A movie has 24 pictures a second and most screens change 60 times, so they stay for 2 and 3 of those in turn. A picture that's a few thousandths of a
second early or late can land on the other side of a change, and then it's 2-2-3-3: every few seconds a pan stumbled for a while. So we work out when each
picture should have come, from the ones before it, and near the edge we keep the turn it was in. It costs about a hundredth of a second, the same for all."""

EARLY = 0.007        # seconds every picture waits, so one that comes a bit late is still in time
STICK = 0.0025       # seconds near the edge in which it stays in its turn
FOLLOW, LEARN = 0.05, 0.002  # how much of what it's off by we believe: about when they come, and about how far they're apart. (More for the first ones)
QUICK = 1.7          # with fewer changes of the screen than this for each picture there's no room to wait
LONGEST = 0.2        # seconds. Further apart isn't a video that plays


class Rhythm:
    def __init__(self):
        self.last = self.at = self.apart = None   # when the last picture came, when it should have, and how far they're apart
        self.many = 0                             # how many we went by
        self.waiting = False                      # is there one that isn't on the screen yet
        self.on, self.turns = None, (0, 0)        # when the last one went on, and for how many changes the two before it stayed

    def came(self, t):
        """There's a new picture, at t (seconds)."""
        gap, self.last = None if self.last is None else t - self.last, t
        self.waiting = True
        if gap is None or not 0 < gap < LONGEST:   # the first one, after a pause, or somewhere else
            self.at, self.apart = t, None
        elif self.apart is None:
            self.at, self.apart, self.many = t, gap, 2
        else:
            off = t - self.at - self.apart
            if abs(off) > self.apart / 2:          # one is missing, or it plays at another speed
                self.at, self.apart = t, None
            else:
                self.many += 1
                n = self.many * (self.many + 1)
                self.at += self.apart + max(FOLLOW, (4 * self.many - 2) / n) * off  # (the straight line that fits those we had best)
                self.apart += max(LEARN, 6 / n) * off

    def due(self, now, every):
        """The screen changes at now, and does that every so many seconds. Does the picture that waits go on?"""
        if not self.waiting:
            return False
        stayed = 0 if self.on is None else round((now - self.on) / every)
        if self.apart is not None and self.apart > QUICK * every:
            edge = self.at + EARLY
            if self.turns[0]:                      # (the one before the last stayed as long as this one should)
                edge += -STICK if stayed == self.turns[0] else STICK if stayed < self.turns[0] else 0
            if now < edge:
                return False
        self.turns, self.on, self.waiting = (self.turns[1], stayed), now, False
        return True
