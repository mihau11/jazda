"""Per-event log: every pass, shot, turnover, block and goal in one list.

Each strike creates a *pending* event. The next touch resolves it:
  same team   → pass completed (receiver filled in)
  other team  → turnover (receiver = who intercepted)
  other team + it was a shot → blocked (shot kind re-labelled)
  goalie save → pending cleared; the shot stays without a receiver (saved/missed)
  goal        → pending cleared; a 'goal' event is appended

Nothing here imports pygame: event logging is bookkeeping.
"""

import gameclock


class GameEvent:
    """One moment in the match, with the skater who caused it and where they were."""

    __slots__ = ('clock', 'kind', 'team',
                 'actor', 'ax', 'ay',
                 'puck_x', 'puck_y',
                 'receiver', 'rx', 'ry',
                 'positions')

    def __init__(self, clock, kind, team, actor, ax, ay, puck_x, puck_y,
                 positions=None):
        self.clock = clock
        self.kind = kind
        self.team = team
        self.actor = actor
        self.ax = round(ax)
        self.ay = round(ay)
        self.puck_x = round(puck_x)
        self.puck_y = round(puck_y)
        self.receiver = None
        self.rx = None
        self.ry = None
        # List of (profile, team, x, y) for every skater/goalie at this moment.
        self.positions = positions or []

    def fill_receiver(self, profile, x, y):
        self.receiver = profile
        self.rx = round(x)
        self.ry = round(y)

    @property
    def clock_str(self):
        t = int(self.clock)
        return f"{t // 60}:{t % 60:02d}"

    @property
    def actor_str(self):
        if self.actor is None:
            return '---'
        return f"#{self.actor.number} {self.actor.name}"

    @property
    def receiver_str(self):
        if self.receiver is None:
            return None
        return f"#{self.receiver.number} {self.receiver.name}"


class EventLog:
    """Collects game events and resolves pass/shot outcomes on the fly."""

    def __init__(self):
        self._events = []
        self._pending = None   # a 'pass' or 'shot' waiting for its resolution

    @property
    def events(self):
        return self._events

    # --- resolution ---------------------------------------------------------

    def _resolve(self, profile, team, x, y):
        """Close out a pending pass or shot given the next player to touch the puck."""
        if self._pending is None:
            return
        p = self._pending
        self._pending = None

        if p.kind == 'pass':
            if p.team == team and p.actor is not profile:
                p.fill_receiver(profile, x, y)          # pass completed
            elif p.team != team:
                p.kind = 'turnover'
                p.fill_receiver(profile, x, y)          # receiver = who intercepted
            # same player getting their own pass back → leave unresolved (board bounce)
        elif p.kind == 'shot' and p.team != team:
            p.kind = 'blocked'
            p.fill_receiver(profile, x, y)              # receiver = blocker

    # --- recording ----------------------------------------------------------

    def record_strike(self, profile, team, ax, ay, puck_x, puck_y, is_shot,
                      positions=None):
        """A player struck the puck — a shot aimed at goal, or a pass."""
        self._resolve(profile, team, ax, ay)
        kind = 'shot' if is_shot else 'pass'
        ev = GameEvent(gameclock.now(), kind, team, profile, ax, ay,
                       puck_x, puck_y, positions)
        self._events.append(ev)
        self._pending = ev

    def record_touch(self, profile, team, x, y, puck_x, puck_y):
        """A player's body deflected the puck (not a stick strike)."""
        self._resolve(profile, team, x, y)

    def record_save(self, profile, team, x, y, puck_x, puck_y, positions=None):
        """Goalie blocked the puck. Pending shot/pass is cleared (saved/missed)."""
        self._pending = None
        ev = GameEvent(gameclock.now(), 'save', team, profile, x, y,
                       puck_x, puck_y, positions)
        self._events.append(ev)

    def record_goal(self, scoring_team, puck_x, puck_y, positions=None):
        """A goal was scored. The last actor on the scoring team is the scorer."""
        self._pending = None
        actor = None
        for ev in reversed(self._events):
            if ev.team == scoring_team and ev.kind in ('shot', 'pass'):
                actor = ev.actor
                break
        ev = GameEvent(gameclock.now(), 'goal', scoring_team, actor,
                       puck_x, puck_y, puck_x, puck_y, positions)
        self._events.append(ev)
