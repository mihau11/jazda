"""The match clock: the time the game itself keeps.

Every delay in the simulation is measured against this rather than against the
wall: a strike cooldown, the grace a striker gets from its own shot, a brain's
reaction between decisions, the possession it is credited with after a touch,
the wait before a face-off arms and the count that calls a stalled puck.

It is advanced one fixed step at a time by the loop that steps the simulation,
so it runs at whatever speed the match is being run at and stops dead when the
match does. That is what makes a slowed-down game the same game slowed down:
were these delays kept in real time, a match watched at a quarter speed would
be played by sides that suddenly thought four times as fast, and one watched at
four times speed by sides that had gone slow-witted. A pause would be worse
still — the clock would run on through it and the game would come back to a
face-off already settled and a puck already called stalled.

The clock is a module-level singleton because there is one match at a time and
everything in it shares the one clock, in the way every object shares the one
``Settings``.
"""

_now = 0.0


def now():
    """Seconds of play since the current match began."""
    return _now


def tick(seconds):
    """Advance the clock by one simulation step."""
    global _now
    _now += seconds


def reset():
    """Start a fresh match from zero."""
    global _now
    _now = 0.0
