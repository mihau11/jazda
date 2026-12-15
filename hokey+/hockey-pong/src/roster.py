"""The squad behind a side: who is on the ice, who is on the bench, and why.

A side used to be exactly the skaters its formation spawned — identical
bodies, told apart only by where they happened to be standing. Here it is a
roster: numbered, named players with their own ratings and their own way of
playing, sorted into forward lines and defence pairs, most of them sitting out
any given shift. They tire while they play and recover while they watch, which
is what makes a change worth making rather than a cosmetic shuffle.

The piece to understand first is the distinction between a *slot* and a
*player*. A slot is a position on the ice — centre, left wing, right defence —
and is filled for the whole match by one :class:`classes.AIPlayer` or
:class:`classes.UserPlayer` object. A change does not swap those objects; it
points a slot at a different :class:`Profile`. That matters because the team
brains key every decision they hold on skater identity (``roles``,
``directives``, ``_marks`` in :mod:`tactics`), and a side whose skaters were
replaced wholesale would throw all of it away — or, worse, keep half of it.
Swapping the player inside the shirt leaves the brain none the wiser.

Nothing here imports pygame: a roster is bookkeeping, and bookkeeping is worth
being able to test without a window.
"""

import random

from config import (
    DEFENCE_PAIRS,
    ENERGY_DRAIN,
    ENERGY_RECOVERY,
    ENERGY_SKATING_DRAIN,
    FORWARD_LINES,
    JERSEY_RANGE,
    LINE_QUALITY_STEP,
    OUT_OF_POSITION_PENALTY,
    POSITION_LABELS,
    RATING_AIM_RANGE,
    RATING_CHASE_RANGE,
    RATING_DECISION_RANGE,
    RATING_MEAN,
    RATING_NAMES,
    RATING_RANGE,
    RATING_SPEED_RANGE,
    RATING_SPREAD,
    RATING_STAMINA_RANGE,
    ROLE_AFFINITY,
    STYLES,
    STYLE_AFFINITY,
    STYLE_WEIGHTS,
    SURNAMES,
    TIRED_AIM_FACTOR,
    TIRED_DECISION_FACTOR,
    TIRED_ENOUGH,
    TIRED_SPEED_FACTOR,
    position_kind,
    position_rank,
)

RATINGS = RATING_NAMES


def blend(rating, at_worst, at_best):
    """A rating of 1 to 10 read as a value between its two ends.

    The same shape as :meth:`tactics.TeamBrain._by_skill`, which does this for
    the side's skill: a rating is a number out of ten, and what it is worth is
    written where the thing it affects is tuned.
    """
    low, high = RATING_RANGE
    share = (max(low, min(high, rating)) - low) / float(high - low)
    return at_worst + (at_best - at_worst) * share


class Profile:
    """One player on a side's roster, on the ice or not.

    Ratings are what the player *is* and never change. ``energy`` is what is
    left of them today: it falls through a shift and comes back on the bench,
    and every factor below is the rating and the tiredness together, because
    nothing in the game wants one without the other.
    """

    __slots__ = ('number', 'name', 'position', 'style', 'ratings',
                 'energy', 'shift_seconds', 'line')

    def __init__(self, number, name, position, style, ratings, line=0):
        self.number = number
        self.name = name
        self.position = position
        self.style = style
        self.ratings = dict(ratings)
        self.line = line          # 0 for the first line or pair, 1 for the next
        self.energy = 1.0
        self.shift_seconds = 0.0

    # --- what the player is ------------------------------------------------
    @property
    def kind(self):
        return position_kind(self.position)

    @property
    def label(self):
        return POSITION_LABELS.get(self.position, self.position)

    def rating(self, name):
        return self.ratings.get(name, RATING_MEAN)

    def trait(self, name, default=1.0):
        """A multiplier this player's style puts on one tuning constant."""
        return STYLES.get(self.style, {}).get(name, default)

    # --- what the player is worth right now --------------------------------
    @property
    def tiredness(self):
        """0 when fresh, 1 when spent."""
        return 1.0 - max(0.0, min(1.0, self.energy))

    def _tired(self, spent_factor):
        """Blend a fresh value of 1.0 toward ``spent_factor`` as energy goes."""
        return 1.0 + (spent_factor - 1.0) * self.tiredness

    @property
    def speed_factor(self):
        """Multiplier on the side's skating speed: rating, less tiredness."""
        return (blend(self.rating('skating'), *RATING_SPEED_RANGE)
                * self._tired(TIRED_SPEED_FACTOR))

    def aim_factor(self, action):
        """Multiplier on the side's aiming error, by what is being attempted.

        A shot is a shooter's business and a pass a passer's, so the two read
        off different ratings — and a style can be surer of one than the other.
        """
        rating = 'shooting' if action in ('shoot', 'dump', 'carry') else 'passing'
        style = self.trait('aim_shot' if rating == 'shooting' else 'aim_pass')
        return (blend(self.rating(rating), *RATING_AIM_RANGE)
                * style * self._tired(TIRED_AIM_FACTOR))

    @property
    def decision_factor(self):
        """Multiplier on the side's chance of taking the second-best play."""
        thinking = (self.rating('passing') + self.rating('defence')) / 2
        return (blend(thinking, *RATING_DECISION_RANGE)
                * self._tired(TIRED_DECISION_FACTOR))

    @property
    def chase_factor(self):
        """Multiplier on the cost of going for the puck: lower means keener."""
        return (blend(self.rating('skating'), *RATING_CHASE_RANGE)
                * self.trait('chase'))

    def affinity(self, role, slot=None):
        """How reluctantly this player would fill ``role``. 1.0 is a natural fit.

        This is what gives the positions teeth. The brain picks the skater
        closest to where a role wants somebody; multiplying that distance by
        an affinity is how a winger ends up conceding the last-man-back job to
        a defenceman who is standing a little further away.
        """
        forward, defence = ROLE_AFFINITY.get(role, (1.0, 1.0))
        weight = defence if self.kind == 'defence' else forward
        weight *= STYLE_AFFINITY.get(self.style, {}).get(role, 1.0)
        if slot is not None and slot != self.position:
            weight *= OUT_OF_POSITION_PENALTY
        return weight

    # --- the shift ---------------------------------------------------------
    @property
    def stamina_factor(self):
        """How fast this player burns, against an average one. Lower lasts."""
        return blend(self.rating('stamina'), *RATING_STAMINA_RANGE)

    def drain_rate(self, effort=0.0):
        """Energy spent per second on the ice at a given effort, 0 to 1."""
        rate = ENERGY_DRAIN + ENERGY_SKATING_DRAIN * max(0.0, min(1.0, effort))
        return rate * self.stamina_factor

    def spend(self, seconds, effort=0.0):
        """Take a stretch of ice time out of this player.

        ``effort`` is how hard they were working over it, 0 for standing and 1
        for a flat-out sprint — a skater parked in the slot lasts longer than
        one chasing the puck end to end.
        """
        self.energy = max(0.0, self.energy - self.drain_rate(effort) * seconds)
        self.shift_seconds += seconds

    def rest(self, seconds):
        self.energy = min(1.0, self.energy + ENERGY_RECOVERY * seconds)
        self.shift_seconds = 0.0

    def __repr__(self):
        return f"<#{self.number} {self.name} {self.label} {self.style}>"


class Unit:
    """A line or a defence pair: a fixed group of players, named."""

    __slots__ = ('label', 'index', 'players', 'out', 'title')

    def __init__(self, label, index, players, out=0, title=None):
        self.label = label        # 'LINE' or 'PAIR'
        self.index = index
        self.players = list(players)
        # How many of them are on the ice. A swap can leave a unit half out,
        # and a line with two players still skating is not a rested line
        # however the rest of it is sitting.
        self.out = out
        # A group gathered from the ice rather than off the depth chart —
        # the players a change would displace — is not any one line, so it
        # is allowed to say what it is instead of being numbered.
        self.title = title

    @property
    def name(self):
        return self.title or f"{self.label} {self.index + 1}"

    @property
    def on_ice(self):
        """True only when the whole unit is out."""
        return bool(self.players) and self.out == len(self.players)

    @property
    def state(self):
        """'on ice', 'rested', or how much of it is out."""
        if self.on_ice:
            return 'on ice'
        if not self.out:
            return 'rested'
        return f"{self.out} out"

    @property
    def energy(self):
        """A unit is as fresh as its most tired player."""
        return min((p.energy for p in self.players), default=1.0)

    def rating(self, name):
        """The unit's rating: the average of the players in it.

        Named and shaped like :meth:`Profile.rating` on purpose, so one line
        or one player can be compared against another without the screen
        having to know which it is holding.
        """
        if not self.players:
            return 0.0
        return sum(p.rating(name) for p in self.players) / len(self.players)


class Roster:
    """One side's squad, and which of them are on the ice.

    ``on_ice`` maps a slot — a position name — to the profile currently
    wearing it. The slots themselves never change; see the module docstring
    for why that is the whole point.
    """

    def __init__(self, team, slots, players, forward_lines, defence_pairs,
                 goalie=None):
        self.team = team
        self.slots = tuple(slots)
        self.players = list(players)
        # The goalie is one of the side's players and carries a number like
        # anybody else, but is not part of the squad that rotates: they are
        # never on the bench and never in a line, so they are kept apart
        # from the list those are drawn from.
        self.goalie = goalie
        self.forward_lines = [list(line) for line in forward_lines]
        self.defence_pairs = [list(pair) for pair in defence_pairs]
        self.on_ice = {}
        self.forward_line = 0
        self.defence_pair = 0
        if self.forward_lines:
            self.apply_forward_line(0)
        if self.defence_pairs:
            self.apply_defence_pair(0)

    # --- who is where ------------------------------------------------------
    @property
    def bench(self):
        """Everyone not on the ice, by position and then by depth.

        Sorted rather than left in roster order so that looking for cover at
        one position means looking in one place: all the centres together,
        then the wings, then the pair, and the better player of a position
        above the one behind them.
        """
        playing = set(id(profile) for profile in self.on_ice.values())
        waiting = [p for p in self.players if id(p) not in playing]
        return sorted(waiting, key=lambda p: (position_rank(p.position),
                                              p.line, p.number))

    def profile_for(self, slot):
        return self.on_ice.get(slot)

    def slot_of(self, profile):
        return next((slot for slot, p in self.on_ice.items() if p is profile), None)

    def assign(self, slot, profile):
        """Put ``profile`` in ``slot``, sending whoever was there to the bench.

        If the player is already on the ice elsewhere the two trade places,
        so a roster can never field the same player twice.
        """
        if slot not in self.slots or profile is None:
            return
        held = self.slot_of(profile)
        outgoing = self.on_ice.get(slot)
        if held == slot:
            return
        if held is not None:
            # Already playing: a straight trade rather than a clone. An empty
            # slot takes nobody back, so it is cleared rather than left
            # holding a None for everything else to step around.
            if outgoing is None:
                del self.on_ice[held]
            else:
                self.on_ice[held] = outgoing
        if outgoing is not None:
            outgoing.shift_seconds = 0.0
        self.on_ice[slot] = profile
        profile.shift_seconds = 0.0

    def swap(self, slot, profile):
        """The line-change screen's single swap. Its own name for clarity."""
        self.assign(slot, profile)

    def is_on_ice(self, profile):
        return self.slot_of(profile) is not None

    def send_on(self, profile):
        """Put one player out, in the position they play.

        There is no choosing where they go: a centre goes to the centre
        slot and takes over from whoever was there. That is what makes a
        change one decision rather than two — pick a player, and where they
        belong is already known.
        """
        if profile is None or profile.position not in self.slots:
            return None
        displaced = self.on_ice.get(profile.position)
        self.assign(profile.position, profile)
        return displaced

    def replaces(self, profile):
        """Who this player would come on for, without doing it."""
        if profile is None:
            return None
        return self.on_ice.get(profile.position)

    def displaced_by(self, unit):
        """Who a whole unit would come on for: whoever holds its places now.

        Worked out from the positions the unit would fill rather than from
        whichever line was last sent out, so it stays right after a swap has
        broken a line up.
        """
        held = (self.on_ice.get(p.position) for p in unit.players)
        return [p for p in held if p is not None and p not in unit.players]

    def units(self):
        """Every line and pair, as the change screen lists them.

        A unit is a fixed group of players — it does not change when they
        do — so a line is still line two whether it is out, rested, or
        broken up by a swap. Each comes back with enough to describe it:
        where it sits, who is in it, and whether it is on the ice now.
        """
        found = []
        for label, group in (('LINE', self.forward_lines),
                             ('PAIR', self.defence_pairs)):
            for index, players in enumerate(group):
                found.append(Unit(label, index, players,
                                  sum(self.is_on_ice(p) for p in players)))
        return found

    def apply_unit(self, unit):
        """Put a whole line or pair out at once."""
        if unit.label == 'LINE':
            self.apply_forward_line(unit.index)
        else:
            self.apply_defence_pair(unit.index)

    def ice_order(self):
        """The slots in the order a line-up is read: centre out, then the pair.

        The formations fill their slots in an order that keeps the small
        ones balanced, not in the order anybody would read them, so this is
        where that is put right for the screen.
        """
        return sorted(self.slots, key=position_rank)

    def _apply(self, group, index):
        """Put a whole unit out, each player into the position they play.

        By the player's own position rather than by their place in the
        list, so a unit lands right however either is ordered, and nobody
        can end up out of position through a reordering somewhere else.
        """
        if not group:
            return None
        index %= len(group)
        for profile in group[index]:
            self.assign(profile.position, profile)
        return index

    def apply_forward_line(self, index):
        """Roll the forwards over to line ``index``."""
        applied = self._apply(self.forward_lines, index)
        if applied is not None:
            self.forward_line = applied

    def apply_defence_pair(self, index):
        applied = self._apply(self.defence_pairs, index)
        if applied is not None:
            self.defence_pair = applied

    # --- the shift ---------------------------------------------------------
    def tick(self, seconds, efforts=None):
        """Advance everyone's energy by ``seconds`` of play.

        ``efforts`` maps a slot to how hard that skater is working, 0 to 1.
        Anyone not on the ice is resting, which includes a side whose bench is
        its whole roster because the formation fields nobody.
        """
        if seconds <= 0:
            return
        efforts = efforts or {}
        for slot, profile in self.on_ice.items():
            profile.spend(seconds, efforts.get(slot, 0.0))
        for profile in self.bench:
            profile.rest(seconds)

    def needs_change(self, shift_length):
        """True once the line out there has had its shift, or is spent."""
        if not self.on_ice:
            return False
        longest = max(p.shift_seconds for p in self.on_ice.values())
        weakest = min(p.energy for p in self.on_ice.values())
        return longest >= shift_length or weakest <= TIRED_ENOUGH

    def auto_change(self):
        """Roll to the freshest line and pair: what a bench does by itself.

        Rolling in order would put a line back out while a fresher one sat, so
        the next line is chosen on energy — which, over a match, comes to the
        same rotation, and over an uneven one does the sensible thing instead.
        """
        self.apply_forward_line(self._freshest(self.forward_lines, self.forward_line))
        self.apply_defence_pair(self._freshest(self.defence_pairs, self.defence_pair))

    def _freshest(self, group, current):
        """The index of the group with the most left in it, excluding the one out."""
        if not group:
            return current
        choices = [index for index in range(len(group)) if index != current] or [current]
        return max(choices,
                   key=lambda index: min((p.energy for p in group[index]), default=0.0))


# --- building one ----------------------------------------------------------
def _roll_ratings(rng, quality):
    """One player's ratings, spread around a mean set by their depth."""
    low, high = RATING_RANGE
    return {
        name: max(low, min(high, round(rng.gauss(quality, RATING_SPREAD))))
        for name in RATINGS
    }


def _pick_style(rng, position):
    weighted = STYLE_WEIGHTS[position_kind(position)]
    names = [name for name, _ in weighted]
    return rng.choices(names, weights=[weight for _, weight in weighted])[0]


def build_roster(team, slots, rng=None, forward_lines=FORWARD_LINES,
                 defence_pairs=DEFENCE_PAIRS):
    """Build a side's squad for the slots a formation puts on the ice.

    Depth follows the slots: however many forward spots the formation fields,
    the side carries that many forwards per line and that many lines of them,
    and the same for the pairs. A formation that fields nobody gets an empty
    roster rather than a special case everywhere else.

    Jersey numbers and names are drawn without replacement, so no side has two
    of either, and each line down the chart is rolled around a slightly lower
    mean — a fourth line really is a fourth line.
    """
    rng = rng or random
    ordered = sorted(slots, key=position_rank)
    forward_slots = [s for s in ordered if position_kind(s) == 'forward']
    defence_slots = [s for s in ordered if position_kind(s) == 'defence']

    low, high = JERSEY_RANGE
    wanted = (len(forward_slots) * forward_lines
              + len(defence_slots) * defence_pairs
              + 1)   # and one for the goalie
    numbers = rng.sample(range(low, high + 1), wanted)
    names = rng.sample(SURNAMES, wanted)

    players, lines, pairs = [], [], []
    issued = iter(zip(numbers, names))
    for group, positions, depth in ((lines, forward_slots, forward_lines),
                                    (pairs, defence_slots, defence_pairs)):
        # A formation with no defencemen in it has no defence pairs either,
        # rather than two empty ones for the change screen to offer.
        if not positions:
            continue
        for index in range(depth):
            quality = RATING_MEAN + LINE_QUALITY_STEP * ((depth - 1) / 2.0 - index)
            unit = []
            for position in positions:
                number, name = next(issued)
                profile = Profile(number, name, position,
                                  _pick_style(rng, position),
                                  _roll_ratings(rng, quality), line=index)
                players.append(profile)
                unit.append(profile)
            group.append(unit)

    number, name = next(issued)
    goalie = Profile(number, name, 'goalie', 'two_way',
                     _roll_ratings(rng, RATING_MEAN))
    return Roster(team, slots, players, lines, pairs, goalie)
