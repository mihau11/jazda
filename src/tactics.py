"""Team-level decision making: who goes for the puck and where the rest stand.

One :class:`TeamBrain` per side reads the play and hands every computer skater
a :class:`Directive`: a spot to skate to and, for the single skater it puts on
the puck, what to do with it. Deciding centrally is what turns a set of
independent puck-chasers into something that plays like a line — one skater
pressures the puck, one supports it, one trails as the safety valve and one
stays home. It also guarantees the two properties a side of individuals can
never hold on to: exactly one skater goes for the puck, and somebody is always
back between the puck and their own net.

The brain reasons about the whole side, the human included, but only issues
directives to the skaters it controls. So the user's team-mates read the user
as the puck carrier and support them, rather than crowding the puck.
"""

import itertools
import math
import random

import gameclock
from classes import distance, lane_is_clear, simulate_puck
from config import (
    AI_AIM_NOISE_RANGE,
    SCREEN_WIDTH,
    AI_MISTAKE_RANGE,
    AI_POSITIONING_NOISE,
    AI_REACTION_RANGE,
    AI_SKILL,
    BACKCHECK_DEPTH,
    BLOCK_DEPTH,
    CARRY_LOOKAHEAD,
    CARRY_POWER,
    DUMP_DEPTH,
    DUMP_POWER,
    DUMP_PRESSURE,
    GOAL_AIM_INSET,
    GOAL_Y_END,
    GOAL_Y_START,
    HIGH_DEPTH,
    INTERCEPT_STEPS,
    MARK_GOAL_SIDE,
    MIN_PASS_GAIN,
    PASS_LANE_WIDTH,
    PASS_LEAD_FACTOR,
    PASS_SPEED_FACTOR,
    PHASE_HYSTERESIS,
    POSSESSION_MEMORY,
    POSSESSION_RADIUS,
    PRESSURE_STANDOFF,
    REAR_GUARD_DEPTH,
    REAR_GUARD_FLANK,
    ROLE_LOCK,
    ROLE_SWITCH_MARGIN,
    SCREEN_HEIGHT,
    SHOT_ANGLE,
    SHOT_LANE_WIDTH,
    SHOT_RANGE,
    SLOT_MARGIN,
    SLOT_SPACING,
    SLOT_SPEED_FACTOR,
    SPACING_PASSES,
    SUPPORT_FLANK,
    SUPPORT_TRAIL,
    TRAILER_DEPTH,
)
from rink import confine

# Players within this distance of the puck get fresh directives every step,
# even when the full team decision is not due yet.  Those further away hold
# their last directive — their slot barely changes between team decisions.
_NEAR_PUCK_RADIUS = SCREEN_WIDTH * 0.22

# Which side of the puck the play is on. ATTACK means we have it, DEFEND means
# they do, LOOSE means it is nobody's yet.
ATTACK = 'ATTACK'
DEFEND = 'DEFEND'
LOOSE = 'LOOSE'

# Roles, in the order the brain fills them.
CHASE = 'chase'            # goes for the puck, or pressures whoever has it
REAR_GUARD = 'rear_guard'  # stays between the puck and our own net
SUPPORT = 'support'        # the short outlet, just behind the puck
TRAILER = 'trailer'        # the safety valve, further back through the middle
MARK = 'mark'              # picks up an opponent while defending
BLOCK = 'block'            # stands in the shooting lane while defending
BACKCHECK = 'backcheck'    # caught up ice, hustling back into the play
PARTNER = 'partner'        # the second defenceman, holding the other side
HIGH = 'high'              # left up ice while defending, ready for the outlet


class Directive:
    """One skater's orders for the current decision.

    ``aim`` is only ever set for the skater assigned to the puck, so nobody
    else takes a swing at it. Whether that swing connects is still up to
    :meth:`classes.Player.strike`: out of reach or on cooldown, it misses.
    """

    __slots__ = ('role', 'target', 'speed_factor', 'action', 'aim', 'power')

    def __init__(self, role, target, speed_factor=1.0, action=None, aim=None,
                 power=1.0):
        self.role = role
        self.target = target
        self.speed_factor = speed_factor
        self.action = action
        self.aim = aim
        self.power = power


def clamp_to_rink(x, y, margin=0.0):
    """A spot inside the boards, kept ``margin`` clear of them.

    Skating orders go through here, so a slot worked out from the puck can
    never sit inside a board or out in a rounded corner nobody can reach.
    """
    return confine(x, y, margin)


def lerp_point(ax, ay, bx, by, along):
    return ax + (bx - ax) * along, ay + (by - ay) * along


def intercept(player, puck, steps=INTERCEPT_STEPS, path=None):
    """Earliest point on the puck's path this player can get to.

    Returns ``(frames, x, y)``. Skating to where the puck *will* be rather than
    where it is now is the difference between cutting a pass off and trailing
    it up the ice forever. A puck that cannot be caught at all reports the cost
    of chasing the end of its path, which still ranks players sensibly against
    each other.

    ``path`` is an optional pre-computed list of ``(frame, x, y)`` samples from
    ``simulate_puck``.  Pass it when calling intercept for several players at
    once: the puck trajectory is identical for all of them, so computing it once
    and reusing it here cuts the work from N × steps down to steps.
    """
    reach = player.reach + puck.radius
    speed = max(player.speed, 1e-6)
    x, y = puck.x, puck.y
    if distance(player.x, player.y, x, y) <= reach:
        return 0.0, x, y

    source = path if path is not None else simulate_puck(puck, steps)
    frame = 0
    for frame, x, y in source:
        gap = distance(player.x, player.y, x, y) - reach
        if gap <= speed * frame:
            return float(frame), x, y
    return frame + (distance(player.x, player.y, x, y) - reach) / speed, x, y


def nearest(candidates, x, y):
    return min(candidates, key=lambda c: distance(c.x, c.y, x, y), default=None)


class TeamBrain:
    """The shared decision maker for one side."""

    def __init__(self, settings, team, own_goal, target_goal):
        self.settings = settings
        self.team = team
        self.own_goal = own_goal
        self.target_goal = target_goal
        # +1 for a side attacking toward larger x, -1 for the other way.
        self.attack_dir = 1.0 if target_goal[0] > own_goal[0] else -1.0
        self.phase = LOOSE
        self.roles = {}
        self.directives = {}
        self._marks = {}
        self._trailer_flanks = {}
        self._chaser = None
        self._chaser_since = 0.0
        self._pending_phase = None
        self._pending_since = 0.0
        self._next_decision = 0.0

    # --- difficulty --------------------------------------------------------
    @property
    def skill(self):
        attr = 'skill_blue' if self.team == 'user' else 'skill_red'
        return getattr(self.settings, attr, AI_SKILL)

    def _by_skill(self, at_worst, at_best):
        """Blend a value between its skill-1 and skill-10 ends."""
        share = (max(1, min(10, self.skill)) - 1) / 9.0
        return at_worst + (at_best - at_worst) * share

    @property
    def reaction_delay(self):
        """Seconds between decisions: a weak side plays off a stale read.

        Clamped to at least one simulation step so the brain never fires more
        than once per step regardless of what AI_REACTION_RANGE says — a value
        below FIXED_STEP would otherwise make it run on every update and
        trigger hundreds of puck-simulation calls per rendered frame.
        """
        from config import FIXED_STEP
        return max(FIXED_STEP, self._by_skill(*AI_REACTION_RANGE))

    @property
    def aim_noise(self):
        """Standard deviation, in radians, of the side's aiming error."""
        return self._by_skill(*AI_AIM_NOISE_RANGE)

    @property
    def mistake_chance(self):
        """How often the carrier passes up the best play for the next one."""
        return self._by_skill(*AI_MISTAKE_RANGE)

    # --- the player in the shirt -------------------------------------------
    @staticmethod
    def _trait(player, name, base=1.0):
        """Scale a side-wide number by the acting player's own style.

        Skill is what the *side* is; a trait is what this player does
        differently within it. A skater with no roster behind it — a shirt
        nobody has been put in — plays the plain side-wide way.
        """
        profile = getattr(player, 'profile', None)
        return base if profile is None else base * profile.trait(name)

    @staticmethod
    def _affinity(player, role):
        """How reluctantly this player would take ``role``: 1.0 is natural."""
        profile = getattr(player, 'profile', None)
        if profile is None:
            return 1.0
        return profile.affinity(role, getattr(player, 'slot', None))

    def _player_aim_noise(self, player, action):
        """The side's aiming error, as this player on this play makes it."""
        profile = getattr(player, 'profile', None)
        if profile is None:
            return self.aim_noise
        return self.aim_noise * profile.aim_factor(action)

    def _player_mistake_chance(self, player):
        profile = getattr(player, 'profile', None)
        if profile is None:
            return self.mistake_chance
        return min(0.95, self.mistake_chance * profile.decision_factor)

    # --- driving the brain -------------------------------------------------
    def reset(self):
        """Forget the play. Called at a stoppage, so nothing carries over."""
        self.phase = LOOSE
        self.roles = {}
        self.directives = {}
        self._marks = {}
        self._trailer_flanks = {}
        self._chaser = None
        self._pending_phase = None
        self._next_decision = 0.0

    def plan(self, puck, side, opponents, opponent_goalie=None):
        """Return this side's directives, keyed by player.

        Full team decisions (role assignment, puck path, spacing) run at the
        brain's reaction_delay rate.  Between them, players close to the puck
        get their directive recomputed every step — their target slot moves fast
        and they need a fresh read.  Players further away hold their last
        directive; their position barely changes between full decisions so the
        stale read is fine and skipping the work is free performance.
        """
        if not any(player.ai_controlled for player in side):
            return {}

        now = gameclock.now()
        if not self.directives or now >= self._next_decision:
            self._decide(puck, side, opponents, opponent_goalie, now)
            self._next_decision = now + self.reaction_delay
        else:
            self._refresh_near_puck(puck, side, opponents, opponent_goalie)
        return self.directives

    def _refresh_near_puck(self, puck, side, opponents, opponent_goalie):
        """Recompute directives only for players close to the puck.

        Roles stay fixed (last full decision); only the target coordinates and
        aim are refreshed.  No puck simulation runs here — _directive_for does
        simple geometry — so this is cheap even when called every step.
        """
        for player, directive in list(self.directives.items()):
            if distance(player.x, player.y, puck.x, puck.y) <= _NEAR_PUCK_RADIUS:
                self.directives[player] = self._directive_for(
                    player, directive.role, puck, side, opponents, opponent_goalie)

    def _decide(self, puck, side, opponents, opponent_goalie, now):
        # Simulate the puck path once for the whole decision cycle.
        # intercept() is called for every eligible player; without this cache
        # each call re-runs the physics from scratch (N players × steps each).
        self._puck_path = list(simulate_puck(puck, min(INTERCEPT_STEPS, 45)))
        self.phase = self._read_phase(puck, side, opponents, now)
        self.roles = self._assign_roles(puck, side, opponents, now)
        self.directives = self._orders(puck, side, opponents, opponent_goalie)
        self._space_out(self.directives)
        self._apply_positioning_noise(self.directives)

    def _apply_positioning_noise(self, directives):
        """Blur off-puck players' target positions at low skill.

        The chaser must actually reach the puck, so it is left alone. Everyone
        else gets gaussian noise added to their target — their lane discipline
        falls apart the lower the skill, which is the most visible sign of a
        weak side.
        """
        if self.skill >= 10:
            return
        noise = AI_POSITIONING_NOISE * (1.0 - (self.skill - 1) / 9.0)
        for directive in directives.values():
            if directive.role == CHASE:
                continue
            tx, ty = directive.target
            tx += random.gauss(0, noise)
            ty += random.gauss(0, noise)
            directive.target = clamp_to_rink(tx, ty)

    def _orders(self, puck, side, opponents, opponent_goalie):
        return {
            player: self._directive_for(
                player, role, puck, side, opponents, opponent_goalie)
            for player, role in self.roles.items()
            if player.ai_controlled
        }

    def _space_out(self, directives):
        """Nudge orders apart until no two send a skater to the same spot.

        Roles are worked out one at a time and several of them are measured
        along the line from the puck back to our own goal, so a full side would
        otherwise queue up single file along it — a defence that covers one
        lane and leaves the rest of the ice open. The chaser is left where it
        is, since it has to go where the puck is; everybody else gives way.
        """
        orders = list(directives.values())
        for _ in range(SPACING_PASSES):
            crowded = False
            for first, second in itertools.combinations(orders, 2):
                ax, ay = first.target
                bx, by = second.target
                gap = math.hypot(ax - bx, ay - by)
                if gap >= SLOT_SPACING:
                    continue

                crowded = True
                nx, ny = ((ax - bx) / gap, (ay - by) / gap) if gap else (1.0, 0.0)
                room = SLOT_SPACING - gap
                # Only one skater can hold the chase job, so at most one of a
                # pair is ever anchored.
                give = (0.0 if first.role == CHASE else
                        (1.0 if second.role == CHASE else 0.5))
                if give < 1.0:
                    second.target = clamp_to_rink(
                        bx - nx * room * (1.0 - give), by - ny * room * (1.0 - give),
                        SLOT_MARGIN)
                if give > 0.0:
                    first.target = clamp_to_rink(
                        ax + nx * room * give, ay + ny * room * give, SLOT_MARGIN)
            if not crowded:
                return

    # --- reading the play --------------------------------------------------
    def _read_phase(self, puck, side, opponents, now):
        """Who has the puck, with hysteresis so a scramble is not a flicker."""
        raw = self._read_possession(puck, side, opponents, now)
        if raw == self.phase:
            self._pending_phase = None
            return self.phase
        if raw != self._pending_phase:
            self._pending_phase = raw
            self._pending_since = now
        elif now - self._pending_since >= PHASE_HYSTERESIS:
            self._pending_phase = None
            return raw
        return self.phase

    def _read_possession(self, puck, side, opponents, now):
        """Which side the puck belongs to at this instant.

        Whoever last played it owns it for a moment: that is what makes a shot
        or a pass keep its side on the attack instead of dropping everyone back
        to neutral the moment the puck leaves a stick. Only once nobody has
        touched it for a while does it come down to who is nearest, and then
        only if somebody is genuinely on it.
        """
        # An empty side and one that has never touched the puck come to the
        # same thing: infinitely long ago, not at the kick-off of the clock.
        ours_touch = max((p.last_strike_time for p in side), default=-math.inf)
        theirs_touch = max((p.last_strike_time for p in opponents), default=-math.inf)
        if now - max(ours_touch, theirs_touch) <= POSSESSION_MEMORY:
            return ATTACK if ours_touch >= theirs_touch else DEFEND

        ours = min((distance(p.x, p.y, puck.x, puck.y) for p in side), default=None)
        theirs = min((distance(p.x, p.y, puck.x, puck.y) for p in opponents),
                     default=None)
        if ours is not None and ours <= POSSESSION_RADIUS and (theirs is None or ours <= theirs):
            return ATTACK
        if theirs is not None and theirs <= POSSESSION_RADIUS and (ours is None or theirs < ours):
            return DEFEND
        return LOOSE

    def _eligible_chasers(self, puck, side):
        """Who may be sent after the puck.

        The human counts only while actually on the puck or skating at it. A
        side whose human stood still would otherwise leave the puck to nobody,
        with every computer skater dutifully holding a support position around
        it. Team-mates cover for a human who is not going.
        """
        going = [player for player in side
                 if player.ai_controlled or self._is_going_for(player, puck)]
        return going or list(side)

    @staticmethod
    def _is_going_for(player, puck):
        if distance(player.x, player.y, puck.x, puck.y) <= player.reach + puck.radius:
            return True  # they have it
        closing = ((puck.x - player.x) * player.vx
                   + (puck.y - player.y) * player.vy)
        return closing > 0

    def _pick_chaser(self, puck, side, now):
        """The one skater who goes for the puck: whoever gets there first.

        The pick is sticky. Two skaters a hair apart would otherwise trade the
        job every decision and both end up hesitating, so taking it over needs
        both a clear margin and the previous chaser to have had a fair go.
        """
        # Weighted by how keen each skater is to go: a grinder gets there
        # first on a tie, a stay-at-home defenceman lets somebody else have it.
        path = getattr(self, '_puck_path', None)
        costs = {player: intercept(player, puck, path=path)[0] * self._chase_weight(player)
                 for player in self._eligible_chasers(puck, side)}
        quickest = min(costs, key=costs.get)

        if self._chaser not in costs:
            self._chaser, self._chaser_since = quickest, now
        elif (self._chaser is not quickest
                and now - self._chaser_since >= ROLE_LOCK
                and costs[quickest] < costs[self._chaser] * (1 - ROLE_SWITCH_MARGIN)):
            self._chaser, self._chaser_since = quickest, now
        return self._chaser

    @staticmethod
    def _chase_weight(player):
        profile = getattr(player, 'profile', None)
        return 1.0 if profile is None else profile.chase_factor

    def _assign_roles(self, puck, side, opponents, now):
        """Hand out one role per skater, cheapest player for each job."""
        chaser = self._pick_chaser(puck, side, now)
        roles = {chaser: CHASE}
        self._marks = {}
        self._trailer_flanks = {}

        # Positions are only handed to skaters that will actually take them up.
        # Giving the human the job of covering the net would leave the side with
        # nobody there at all, since the human is never told where to go.
        others = [player for player in side
                  if player is not chaser and player.ai_controlled]
        if not others:
            return roles

        # Whoever is deepest stays home. A side that all chases the puck at
        # once is exactly what leaves its own slot wide open. Defending, that
        # same skater has a sharper job: stand in the shooting lane.
        #
        # Deepest is weighed against whose job it is: a winger standing a
        # little nearer the net than a defenceman is still not the one who
        # should be left as the last man back. That is what the positions buy.
        last_back = BLOCK if self.phase == DEFEND else REAR_GUARD
        roles[self._take(others, last_back)] = last_back

        # A side big enough to spare one plays a pair at the back, the second
        # holding the side the first has left, the way a defence pair does.
        # Below that the extra bodies are worth more up the ice.
        if len(others) >= 3:
            roles[self._take(others, PARTNER)] = PARTNER

        if self.phase == DEFEND:
            self._assign_marks(roles, others, puck, opponents)
            return roles

        # Attacking or chasing a loose puck: the nearest skater gives the
        # carrier a short option, anyone else trails as the safety valve.
        if not others:
            return roles
        # The short outlet goes to the nearest forward, not simply the
        # nearest body: a defenceman two strides closer is still the one who
        # should be staying behind the play.
        ordered = [self._take(others, SUPPORT, puck.x, puck.y)]
        others.sort(key=lambda p: distance(p.x, p.y, puck.x, puck.y))
        ordered.extend(others)
        for index, player in enumerate(ordered):
            if index == 0:
                roles[player] = SUPPORT
                continue
            roles[player] = TRAILER
            # Trailers fan out either side of the middle rather than queue up
            # on one spot, which is what more than one of them would do.
            self._trailer_flanks[player] = (
                0.0 if index == 1 else (1.0 if index % 2 == 0 else -1.0))
        return roles

    def _take(self, others, role, anchor_x=None, anchor_y=None):
        """Pull the best player for ``role`` out of ``others``.

        Best is nearest to where the role wants somebody, weighed by how
        natural the job is to them — a defenceman is measured as closer to the
        last-man-back job than a winger standing the same distance away, and a
        stay-at-home defenceman is barely in the running for a job up ice at
        all. Weighting the distance rather than filtering by position keeps
        the brain's guarantees intact: somebody always fills every role, even
        a side with nobody suited to it.
        """
        if not others:
            return None
        if anchor_x is None:
            anchor_x, anchor_y = self.own_goal
        pick = min(others, key=lambda p: (distance(p.x, p.y, anchor_x, anchor_y)
                                          * self._affinity(p, role)))
        others.remove(pick)
        return pick

    def _assign_marks(self, roles, others, puck, opponents):
        """Pick up opponents, most dangerous first — once you are back.

        A skater caught further from our net than the puck is has been beaten,
        and chasing a man from there only follows the play in. It backchecks
        instead: get between the puck and the net first, pick somebody up after.

        The carrier is left out of the marking: the chaser is already on them,
        and doubling up on the puck is what leaves a man open in front.
        """
        # A side with bodies to spare leaves its highest forward up ice rather
        # than collapsing all five around its own net: somebody has to be there
        # to take the puck when it is won back, or winning it back achieves
        # nothing but another shift in our own end.
        if len(others) >= 2:
            roles[self._take(others, HIGH, *self.target_goal)] = HIGH

        puck_depth = distance(puck.x, puck.y, *self.own_goal)
        carrier = nearest(opponents, puck.x, puck.y)
        threats = sorted(
            (o for o in opponents if o is not carrier),
            key=lambda o: distance(o.x, o.y, *self.own_goal),
        )
        for player in sorted(others, key=lambda p: distance(p.x, p.y, *self.own_goal)):
            if distance(player.x, player.y, *self.own_goal) > puck_depth:
                roles[player] = BACKCHECK
            elif threats:
                self._marks[player] = threats.pop(0)
                roles[player] = MARK
            else:
                roles[player] = TRAILER

    # --- turning roles into orders -----------------------------------------
    def _directive_for(self, player, role, puck, side, opponents, opponent_goalie):
        if role == CHASE:
            return self._chase_directive(
                player, puck, side, opponents, opponent_goalie)
        if role == MARK:
            return Directive(role, self._mark_slot(self._marks[player]))
        if role == SUPPORT:
            return Directive(role, self._support_slot(puck, opponents))
        if role == BLOCK:
            # In the lane, and at pace: a shot does not wait to be blocked.
            return Directive(role, self._depth_slot(puck, BLOCK_DEPTH))
        if role == BACKCHECK:
            # Back on the puck side, beside the blocked lane rather than behind
            # it, so the two are not queued on the same line.
            flank = self._puck_side(puck) * REAR_GUARD_FLANK
            return Directive(role, self._depth_slot(puck, BACKCHECK_DEPTH, flank))
        if role == HIGH:
            return Directive(role, self._high_slot(puck), SLOT_SPEED_FACTOR)
        if role == PARTNER:
            return Directive(role, self._rear_guard_slot(puck, partner=True),
                             SLOT_SPEED_FACTOR)
        if role == TRAILER:
            flank = self._trailer_flanks.get(player, 0.0) * REAR_GUARD_FLANK
            return Directive(role, self._depth_slot(puck, TRAILER_DEPTH, flank),
                             SLOT_SPEED_FACTOR)
        return Directive(role, self._rear_guard_slot(puck), SLOT_SPEED_FACTOR)

    def _chase_directive(self, player, puck, side, opponents, opponent_goalie):
        _, x, y = intercept(player, puck, path=getattr(self, '_puck_path', None))
        if self.phase == DEFEND:
            # Take the lane away from the carrier rather than chase their back.
            carrier = nearest(opponents, puck.x, puck.y)
            if carrier is not None:
                x, y = self._goal_side_of(
                    carrier, self._trait(player, 'standoff', PRESSURE_STANDOFF))

        action, aim, power = self._puck_decision(
            player, puck, side, opponents, opponent_goalie)
        return Directive(CHASE, clamp_to_rink(x, y), 1.0, action,
                         self._with_noise(player, aim, action), power)

    # --- the slots ---------------------------------------------------------
    def _depth_slot(self, puck, depth, flank=0.0):
        """A spot ``depth`` of the way from the puck back toward our own goal."""
        x, y = lerp_point(puck.x, puck.y, *self.own_goal, depth)
        return clamp_to_rink(x, y + flank, SLOT_MARGIN)

    def _support_slot(self, puck, opponents):
        """Just behind the puck on the open side: the give-and-go option."""
        return clamp_to_rink(
            puck.x - self.attack_dir * SUPPORT_TRAIL,
            puck.y + self._open_side(puck, opponents) * SUPPORT_FLANK,
            SLOT_MARGIN,
        )

    def _open_side(self, puck, opponents):
        """+1 below the puck, -1 above it: whichever has the freer ice."""
        above = min((distance(o.x, o.y, puck.x, puck.y - SUPPORT_FLANK)
                     for o in opponents), default=None)
        if above is None:
            # Nobody to avoid: take the side with more room to work in.
            return 1.0 if puck.y < SCREEN_HEIGHT / 2 else -1.0
        below = min(distance(o.x, o.y, puck.x, puck.y + SUPPORT_FLANK)
                    for o in opponents)
        return -1.0 if above > below else 1.0

    def _high_slot(self, puck):
        """Up ice of the puck: where the pass out of our own end can reach."""
        x, y = lerp_point(puck.x, puck.y, *self.target_goal, HIGH_DEPTH)
        return clamp_to_rink(x, y, SLOT_MARGIN)

    @staticmethod
    def _puck_side(puck):
        """+1 when the puck is on the low side of the ice, -1 when high."""
        return 1.0 if puck.y > SCREEN_HEIGHT / 2 else -1.0

    def _rear_guard_slot(self, puck, partner=False):
        """Between the puck and our net, shaded off the side the puck is on.

        A defence partner takes the mirror of it, so the pair covers both sides
        of the ice instead of standing on the same spot.
        """
        flank = -self._puck_side(puck) * REAR_GUARD_FLANK
        if partner:
            flank = -flank
        return self._depth_slot(puck, REAR_GUARD_DEPTH, flank)

    def _mark_slot(self, opponent):
        """Goal-side of an opponent: body between them and our net."""
        return clamp_to_rink(*self._goal_side_of(opponent, MARK_GOAL_SIDE),
                             SLOT_MARGIN)

    def _goal_side_of(self, opponent, gap):
        angle = math.atan2(self.own_goal[1] - opponent.y,
                           self.own_goal[0] - opponent.x)
        return opponent.x + math.cos(angle) * gap, opponent.y + math.sin(angle) * gap

    # --- what to do with the puck ------------------------------------------
    def _puck_decision(self, carrier, puck, side, opponents, opponent_goalie):
        """Shoot, pass, carry or get rid of it: ``(action, aim, power)``.

        Every play that is on, best first, and normally the first one is taken.
        A weaker side talks itself out of it and settles for the next — which is
        what being outplayed usually looks like, rather than skating slower.
        """
        options = self._options(carrier, puck, side, opponents, opponent_goalie)
        if len(options) > 1 and random.random() < self._player_mistake_chance(carrier):
            options.pop(0)
        return options[0]

    def _options(self, carrier, puck, side, opponents, opponent_goalie):
        """The plays available to the carrier, in order of ambition.

        A shot on goal beats a pass that gains ground, which beats carrying it
        up ice. Only with a checker on us does the puck have to go, and even
        then a team-mate in more space is the better answer — the relief pass
        out of trouble is most of what a forward does with the puck.
        """
        options = []
        shot = self._shot_aim(carrier, opponents, opponent_goalie)
        forward = self._pass_aim(carrier, side, opponents)
        plays = []
        if shot is not None:
            plays.append((self._trait(carrier, 'shot_bias'),
                          ('shoot', shot, 1.0)))
        if forward is not None:
            plays.append((self._trait(carrier, 'pass_bias'),
                          ('pass', forward, PASS_SPEED_FACTOR)))
        # A shot still outranks a pass all else being equal; a sniper and a
        # playmaker simply disagree about how equal that is.
        plays.sort(key=lambda play: play[0])
        options.extend(play for _, play in plays)

        pressure = nearest(opponents, carrier.x, carrier.y)
        checked = (pressure is not None
                   and distance(pressure.x, pressure.y, carrier.x, carrier.y)
                   <= self._trait(carrier, 'dump_pressure', DUMP_PRESSURE))
        if not checked:
            options.append(('carry', self._carry_aim(puck), CARRY_POWER))
            return options

        relief = self._relief_aim(carrier, side, opponents)
        if relief is not None:
            options.append(('pass', relief, PASS_SPEED_FACTOR))
        options.append(('dump', self._dump_aim(carrier), DUMP_POWER))
        return options

    def _shot_aim(self, carrier, opponents, goalie):
        """The open part of the net, if a shot from here is worth taking."""
        goal_x, goal_y = self.target_goal
        if (distance(carrier.x, carrier.y, goal_x, goal_y)
                > self._trait(carrier, 'shot_range', SHOT_RANGE)):
            return None

        # A shot from a flat angle, or from behind the goal line, is a
        # giveaway rather than a chance — though a shooter will take one from
        # further out, and from tighter, than a player who should be passing.
        off_line = abs(math.atan2(goal_y - carrier.y,
                                  (goal_x - carrier.x) * self.attack_dir))
        if off_line > math.radians(self._trait(carrier, 'shot_angle', SHOT_ANGLE)):
            return None

        aim = (goal_x, self._open_goal_y(goalie))
        if not lane_is_clear(carrier.x, carrier.y, *aim, opponents, SHOT_LANE_WIDTH):
            return None
        return aim

    def _open_goal_y(self, goalie):
        """The middle of the larger gap the goalie is leaving in the mouth."""
        if goalie is None:
            return random.uniform(GOAL_Y_START + GOAL_AIM_INSET,
                                  GOAL_Y_END - GOAL_AIM_INSET)
        top = max(goalie.y - GOAL_Y_START, 0.0)
        bottom = max(GOAL_Y_END - (goalie.y + goalie.height), 0.0)
        if top >= bottom:
            return GOAL_Y_START + min(top / 2, GOAL_AIM_INSET)
        return GOAL_Y_END - min(bottom / 2, GOAL_AIM_INSET)

    @staticmethod
    def _pass_blockers(carrier, opponents):
        """The opponents that can actually cut a pass off.

        Whoever is right on top of the carrier is being passed *around* rather
        than through — a stick reaches past a checker's skates. Counting them
        would leave a checked player unable to pass at all, which is the
        opposite of what a checked player does. A shot is judged strictly
        instead: you can pass out of a check, but you cannot shoot through one.
        """
        return [rival for rival in opponents
                if distance(rival.x, rival.y, carrier.x, carrier.y) > carrier.reach]

    def _pass_aim(self, carrier, side, opponents):
        """The best open team-mate, led by where they are skating to."""
        goal_x, goal_y = self.target_goal
        blockers = self._pass_blockers(carrier, opponents)
        our_gap = distance(carrier.x, carrier.y, goal_x, goal_y)
        best, best_gain = None, self._trait(carrier, 'min_pass_gain', MIN_PASS_GAIN)
        for mate in side:
            if mate is carrier:
                continue
            lead_x, lead_y = self._lead_point(carrier, mate)
            gain = our_gap - distance(lead_x, lead_y, goal_x, goal_y)
            if gain <= best_gain:
                continue
            if not lane_is_clear(carrier.x, carrier.y, lead_x, lead_y,
                                 blockers, PASS_LANE_WIDTH):
                continue
            best, best_gain = (lead_x, lead_y), gain
        return best

    def _relief_aim(self, carrier, side, opponents):
        """A team-mate in more space than we are, wherever they are.

        Used when checked with no shot and no pass up ice. It is allowed to go
        sideways or backwards — a pass that gains nothing but keeps the puck is
        still worth far more than giving it away.
        """
        blockers = self._pass_blockers(carrier, opponents)
        our_room = self._room_at(carrier.x, carrier.y, opponents)
        best, best_room = None, our_room + PASS_LANE_WIDTH
        for mate in side:
            if mate is carrier:
                continue
            lead_x, lead_y = self._lead_point(carrier, mate)
            room = self._room_at(lead_x, lead_y, opponents)
            if room <= best_room:
                continue
            if not lane_is_clear(carrier.x, carrier.y, lead_x, lead_y,
                                 blockers, PASS_LANE_WIDTH):
                continue
            best, best_room = (lead_x, lead_y), room
        return best

    @staticmethod
    def _room_at(x, y, opponents):
        """How much space a spot has: the distance to the nearest opponent."""
        return min((distance(o.x, o.y, x, y) for o in opponents), default=math.inf)

    def _lead_point(self, carrier, mate):
        """Where a receiver will be by the time the puck reaches them."""
        speed = max(self.settings.puck_speed * PASS_SPEED_FACTOR, 1e-6)
        flight = distance(carrier.x, carrier.y, mate.x, mate.y) / speed
        return clamp_to_rink(mate.x + mate.vx * flight * PASS_LEAD_FACTOR,
                             mate.y + mate.vy * flight * PASS_LEAD_FACTOR,
                             SLOT_MARGIN)

    def _dump_aim(self, carrier):
        """Into the corner past the net, on the side the carrier is already on.

        With ice behind the goal there is somewhere to put the puck that is not
        a giveaway: deep, wide of the net, where our forecheck can go and win it
        back. The rounded boards pull the spot into the corner by themselves.
        """
        wall_y = 0.0 if carrier.y < SCREEN_HEIGHT / 2 else SCREEN_HEIGHT
        return clamp_to_rink(self.target_goal[0] + self.attack_dir * DUMP_DEPTH,
                             wall_y, SLOT_MARGIN)

    def _carry_aim(self, puck):
        """A spot ahead of the puck: a nudge up ice, not a shot."""
        goal_x, goal_y = self.target_goal
        angle = math.atan2(goal_y - puck.y, goal_x - puck.x)
        return clamp_to_rink(puck.x + math.cos(angle) * CARRY_LOOKAHEAD,
                             puck.y + math.sin(angle) * CARRY_LOOKAHEAD,
                             SLOT_MARGIN)

    def _with_noise(self, carrier, aim, action='shoot'):
        """Swing an aim point off true by this player's aiming error.

        The side's skill sets the scale of it; the carrier's own shooting or
        passing — and how far into a shift they are — decides what they make
        of it. A tired fourth-liner misses by more than a fresh sniper from
        the same spot, which is most of what a roster is for.
        """
        noise = self._player_aim_noise(carrier, action)
        if aim is None or noise <= 0:
            return aim
        dx, dy = aim[0] - carrier.x, aim[1] - carrier.y
        angle = math.atan2(dy, dx) + random.gauss(0.0, noise)
        span = math.hypot(dx, dy)
        return carrier.x + math.cos(angle) * span, carrier.y + math.sin(angle) * span
