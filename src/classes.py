"""Game objects: the puck, the skaters, the goalies and the face-off contest.

Everything that moves takes a ``scale`` argument: the number of reference
frames the current real frame is worth. Multiplying by it keeps movement
independent of the frame rate.
"""

import math
import random

import pygame

import gameclock
import fields as _fields
from config import (
    AI_GOALIE_NOISE,
    AI_REACTION_RANGE,
    AI_SKILL,
    ARRIVAL_TOLERANCE,
    BLACK,
    BLUE,
    CONTACT_GRACE,
    FLASH_DURATION,
    FLASH_RADIUS,
    FACE_OFF_DELAY_RANGE,
    FACE_OFF_WINDOW,
    GOALKEEPER_CLEAR_ANGLE,
    GOALKEEPER_SPEED_FACTOR,
    GOALKEEPER_STRIKE_FACTOR,
    GOALKEEPER_WIDTH,
    GOAL_Y_END,
    GOAL_Y_START,
    HOME_OFFSET,
    GOALIE_JERSEY_BOX,
    JERSEY_BOX,
    JERSEY_MIN_FONT,
    OUTLET_MIN_RANGE,
    OUTLET_RANGE,
    PASS_LANE_WIDTH,
    PLAYER_BOOST_MULTIPLIER,
    PLAYER_PUSH_FACTOR,
    PREDICTION_STEPS,
    PUCK_FRICTION,
    PUCK_RESTITUTION,
    PUCK_STALL_SPEED,
    RED,
    RETURN_SPEED_FACTOR,
    SCREEN_HEIGHT,
    SCREEN_WIDTH,
    STRIKE_COOLDOWN,
    STRIKE_DISTANCE,
    STRIKE_SPEED_VARIATION,
    WHITE,
    ZONES,
)
from rink import GOALS, confine, goal_for, keep_out_of_nets, settle_puck
from text import boxed_font, draw_at


def home_spot(zone, team):
    """The spot a player holds inside its zone.

    The two teams' zones mirror each other, so their centres coincide. Each
    team's home spot is offset toward its own goal, otherwise opponents would
    line up on the exact same pixel at every face-off.
    """
    zone_x, zone_y, zone_w, zone_h = zone
    shift = zone_w * HOME_OFFSET
    center_x = zone_x + zone_w / 2
    return (center_x - shift if team == 'user' else center_x + shift,
            zone_y + zone_h / 2)


def distance(ax, ay, bx, by):
    return math.hypot(ax - bx, ay - by)


def point_to_segment_distance(px, py, ax, ay, bx, by):
    """Distance from a point to the segment a-b, not to the infinite line.

    A player standing beyond the end of a pass is not in the way of it, which
    is exactly what the segment (rather than the line) gets right.
    """
    dx, dy = bx - ax, by - ay
    length_squared = dx * dx + dy * dy
    if length_squared == 0:
        return distance(px, py, ax, ay)
    along = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / length_squared))
    return distance(px, py, ax + dx * along, ay + dy * along)


def lane_is_clear(ax, ay, bx, by, blockers, width):
    """True if nobody stands inside the corridor from (ax, ay) to (bx, by)."""
    return all(
        point_to_segment_distance(blocker.x, blocker.y, ax, ay, bx, by)
        >= width + blocker.radius
        for blocker in blockers
    )


class _PuckGhost:
    """A throwaway copy of the puck, for running its path forward.

    It carries just enough of a puck for the real physics to act on, so a
    prediction cannot drift away from what will actually happen.
    """

    __slots__ = ('x', 'y', 'dx', 'dy', 'radius', 'prev_x', 'prev_y')

    def __init__(self, puck):
        self.x, self.y = puck.x, puck.y
        self.prev_x, self.prev_y = puck.x, puck.y
        self.dx, self.dy = puck.dx, puck.dy
        self.radius = puck.radius


def simulate_puck(puck, steps):
    """Yield ``(frames_ahead, x, y)`` samples of where the puck is heading.

    Run through the very same board and net physics the puck itself obeys, so
    whoever reads the path — a goalie picking its spot, a skater cutting a pass
    off — sees where the puck really ends up rather than a straight line. Stops
    early once friction has all but killed it, since every later sample would
    only repeat the last one.
    """
    ghost = _PuckGhost(puck)
    for frame in range(1, steps + 1):
        ghost.prev_x, ghost.prev_y = ghost.x, ghost.y
        ghost.x += ghost.dx
        ghost.y += ghost.dy
        ghost.dx *= PUCK_FRICTION
        ghost.dy *= PUCK_FRICTION

        in_net = settle_puck(ghost)
        yield frame, ghost.x, ghost.y
        if in_net or math.hypot(ghost.dx, ghost.dy) < PUCK_STALL_SPEED:
            return


class PlayerOrder:
    """A freeze-time command: skate somewhere and optionally strike the puck.

    If ``move_to`` is None the player holds position and waits for the puck.
    If ``shoot_aim`` is None the player ignores the puck while moving.
    The order is consumed once the player arrives (move orders) or strikes
    (shoot-only orders).
    """

    __slots__ = ('move_to', 'shoot_aim')

    def __init__(self, move_to, shoot_aim=None):
        self.move_to = move_to      # (x, y) destination, or None to stay put
        self.shoot_aim = shoot_aim  # (x, y) aim target for puck, or None


class Puck:
    def __init__(self, settings, x=None, y=None):
        self.settings = settings
        self.color = BLACK
        # `place` also sets the step the puck remembers taking, which the nets
        # are handed to test rather than only where the puck ended up.
        self.place(SCREEN_WIDTH // 2 if x is None else x,
                   SCREEN_HEIGHT // 2 if y is None else y)
        self.dx = 0.0
        self.dy = 0.0
        self._flash_time = -math.inf
        self._flash_x = 0.0
        self._flash_y = 0.0
        self.launch()

    @property
    def radius(self):
        return self.settings.puck_radius

    @property
    def speed(self):
        return self.settings.puck_speed

    def speed_magnitude(self):
        return math.hypot(self.dx, self.dy)

    def launch(self):
        """Send the puck off at the configured speed, biased toward a goal."""
        angle = random.uniform(-math.pi / 3, math.pi / 3)
        if random.choice([True, False]):
            angle = math.pi - angle
        self.dx = self.speed * math.cos(angle)
        self.dy = self.speed * math.sin(angle)

    def aim_at(self, x, y, speed=None):
        """Point the puck at a target at ``speed`` (defaults to puck speed)."""
        speed = self.speed if speed is None else speed
        angle = math.atan2(y - self.y, x - self.x)
        self.dx = speed * math.cos(angle)
        self.dy = speed * math.sin(angle)

    def place(self, x, y):
        """Put the puck somewhere without it having travelled there.

        The step it remembers comes along, so nothing reads a jump across the
        rink as a shot that went through a net on the way.
        """
        self.x = self.prev_x = x
        self.y = self.prev_y = y

    def move(self, scale):
        self.prev_x, self.prev_y = self.x, self.y
        self.x += self.dx * scale
        self.y += self.dy * scale

        # Friction is a per-reference-frame factor, so compound it by `scale`.
        friction = PUCK_FRICTION ** scale
        self.dx *= friction
        self.dy *= friction

    def bounce(self):
        """Keep the puck on the ice: off the boards, and off the nets."""
        return settle_puck(self)

    def reset(self):
        self.place(SCREEN_WIDTH // 2, SCREEN_HEIGHT // 2)
        self.dx = 0.0
        self.dy = 0.0
        self.color = BLACK

    def flash_hit(self):
        """Record a hit at the puck's current position for the flash effect."""
        self._flash_time = gameclock.now()
        self._flash_x = self.x
        self._flash_y = self.y

    def draw_flash(self, screen):
        """Expanding ring that fades out after a hit."""
        age = gameclock.now() - self._flash_time
        if age >= FLASH_DURATION:
            return
        t = age / FLASH_DURATION          # 0 = fresh, 1 = gone
        brightness = int(230 * (1.0 - t))
        radius = int(self.radius + (FLASH_RADIUS - self.radius) * t)
        width = max(1, round(4 * (1.0 - t * 0.6)))
        size = radius * 2 + 4
        surf = pygame.Surface((size, size))
        surf.fill((0, 0, 0))
        pygame.draw.circle(surf, (brightness, brightness, 0),
                           (size // 2, size // 2), radius, width)
        screen.blit(surf, (int(self._flash_x) - size // 2,
                           int(self._flash_y) - size // 2),
                    special_flags=pygame.BLEND_ADD)

    def draw(self, screen):
        pygame.draw.circle(screen, self.color, (int(self.x), int(self.y)), self.radius)


class Player:
    zone = None  # subclasses that play a position override this
    slot = None  # the position on the ice this body holds, for a whole match
    # Whether a team brain gives this player its orders. The human is part of
    # the side its brain reasons about, but is never told where to go.
    ai_controlled = False

    def __init__(self, settings, team, x, y, color):
        self.settings = settings
        self.team = team
        # The roster player currently in this shirt. A line change re-points
        # it; the object itself stays put for the match, because the team
        # brains key their decisions on skater identity. See src/roster.py.
        self.profile = None
        self.x = x
        self.y = y
        self.color = color
        # No strike yet, and none infinitely long ago either: the cooldown is
        # measured against a clock that starts at zero with the match, so a
        # zero here would put every skater on cooldown for the opening face-off.
        self.last_strike_time = -math.inf
        # Per-reference-frame velocity, used for momentum transfer to the puck.
        self.vx = 0.0
        self.vy = 0.0
        self._prev_x = x
        self._prev_y = y
        # Manual orders queued during freeze; executed FIFO.
        self.order_queue = []

    @property
    def radius(self):
        return self.settings.player_radius

    @property
    def speed(self):
        raise NotImplementedError

    @property
    def reach(self):
        return STRIKE_DISTANCE + self.radius

    def can_strike(self):
        return gameclock.now() - self.last_strike_time > STRIKE_COOLDOWN

    def strike(self, puck, dx, dy):
        """Send the puck along (dx, dy) if it is in reach and off cooldown."""
        if not self.can_strike():
            return False
        if distance(self.x, self.y, puck.x, puck.y) > self.reach + puck.radius:
            return False

        speed_multiplier = 1.0 + random.uniform(-STRIKE_SPEED_VARIATION, STRIKE_SPEED_VARIATION)
        puck.dx = dx * speed_multiplier
        puck.dy = dy * speed_multiplier
        self.last_strike_time = gameclock.now()
        puck.flash_hit()
        return True

    def strike_toward(self, puck, x, y, speed_factor=1.0):
        angle = math.atan2(y - self.y, x - self.x)
        speed = self.settings.puck_speed * speed_factor
        return self.strike(puck, speed * math.cos(angle), speed * math.sin(angle))

    def clamp_to_field(self):
        """Keep this skater on the ice, and out of both nets."""
        self.x, self.y = confine(self.x, self.y, self.radius)
        for goal in GOALS:
            freed = goal.push_out(self.x, self.y, self.radius, open_mouth=False)
            if freed is not None:
                self.x, self.y = freed[0], freed[1]

    def sync_velocity(self, scale):
        """Derive this frame's skating velocity from the distance covered."""
        if scale > 0:
            self.vx = (self.x - self._prev_x) / scale
            self.vy = (self.y - self._prev_y) / scale
        self.mark_position()

    def mark_position(self):
        """Accept the current position without treating the change as motion.

        Called after overlap resolution so being nudged out of a team-mate does
        not register as skating speed and shove the puck.
        """
        self._prev_x = self.x
        self._prev_y = self.y

    def move_toward(self, target_x, target_y, step):
        """Step toward a target without overshooting it (no jitter)."""
        dx = target_x - self.x
        dy = target_y - self.y
        dist = math.hypot(dx, dy)
        if dist <= max(step, ARRIVAL_TOLERANCE):
            self.x = target_x
            self.y = target_y
            return True
        self.x += dx / dist * step
        self.y += dy / dist * step
        return False

    def return_to_zone(self, scale):
        """Skate back to the home spot in the assigned zone between face-offs."""
        if not self.zone:
            return True
        target_x, target_y = home_spot(self.zone, self.team)
        return self.move_toward(target_x, target_y, self.speed * RETURN_SPEED_FACTOR * scale)

    def collide_with_puck(self, puck):
        """Bounce the puck off this skater's body.

        Skipped briefly after a strike so a player never blocks its own shot.
        """
        if gameclock.now() - self.last_strike_time < CONTACT_GRACE:
            return False

        dx = puck.x - self.x
        dy = puck.y - self.y
        dist = math.hypot(dx, dy)
        min_dist = self.radius + puck.radius
        if dist >= min_dist:
            return False

        if dist == 0:
            angle = random.uniform(0, 2 * math.pi)
            nx, ny = math.cos(angle), math.sin(angle)
        else:
            nx, ny = dx / dist, dy / dist

        # Push the puck out of the body, then reflect it if it was closing in.
        shoved_from = (puck.x, puck.y)
        puck.x = self.x + nx * min_dist
        puck.y = self.y + ny * min_dist
        # A skater working behind a net must not be able to shove the puck
        # through the back of it, which would count as a goal.
        keep_out_of_nets(puck, *shoved_from)

        approach = puck.dx * nx + puck.dy * ny
        if approach < 0:
            puck.dx -= (1 + PUCK_RESTITUTION) * approach * nx
            puck.dy -= (1 + PUCK_RESTITUTION) * approach * ny

        # A skater moving into the puck shoves it along.
        push = self.vx * nx + self.vy * ny
        if push > 0:
            puck.dx += push * PLAYER_PUSH_FACTOR * nx
            puck.dy += push * PLAYER_PUSH_FACTOR * ny
        return True

    # --- the player in the shirt ------------------------------------------
    @property
    def speed_factor(self):
        """What the roster player in this shirt is worth, fatigue included.

        An unfilled shirt is simply an average skater, so nothing has to care
        whether a roster exists.
        """
        return 1.0 if self.profile is None else self.profile.speed_factor

    @property
    def effort(self):
        """How hard this skater is working, 0 standing to 1 flat out.

        Read off the distance actually covered rather than off what the
        skater was told to do: a player held up against the boards is not
        spending a shift's worth of energy getting nowhere.
        """
        pace = self.settings.max_speed
        return min(1.0, math.hypot(self.vx, self.vy) / pace)

    def draw(self, screen):
        pygame.draw.circle(screen, self.color, (int(self.x), int(self.y)), self.radius)
        # A circle only has its inscribed square to write in.
        box = self.radius * 2 * JERSEY_BOX
        self.draw_number(screen, self.x, self.y, box, box)

    def draw_number(self, screen, x, y, width, height):
        """The jersey number, written on the body it belongs to.

        Sized to the body rather than to the window: as large as will fit
        the box the caller says it has, down to a floor below which a
        number stops being one. White, since both shirts are dark enough to
        read it against.
        """
        if self.profile is None or not self.settings.show_numbers:
            return
        number = str(self.profile.number)
        font = boxed_font(number, width, height, JERSEY_MIN_FONT)
        draw_at(screen, font, number, x, y, WHITE, center=True, middle=True)


class UserPlayer(Player):
    """The human-controlled skater."""

    # Every key that swings the stick, aimed shot included.
    SHOOT_KEYS = (
        pygame.K_i, pygame.K_COMMA, pygame.K_j, pygame.K_l,
        pygame.K_u, pygame.K_o, pygame.K_m, pygame.K_PERIOD,
        pygame.K_k,
    )

    def __init__(self, settings, zone, slot='center'):
        super().__init__(settings, 'user', *home_spot(zone, 'user'), BLUE)
        self.zone = zone
        self.slot = slot
        self.position = slot
        self._held_shoot_keys = frozenset()

    @property
    def speed(self):
        """Your own speed, as the player you are currently out there.

        A line change puts you in somebody else's skates, and a long shift
        wears them down, so the shirt you are wearing is worth something.
        """
        return self.settings.user_speed * self.speed_factor

    def handle_input(self, keys, puck, opponent_goal, scale):
        boosting = keys[pygame.K_LSHIFT] or keys[pygame.K_RSHIFT]
        step = self.speed * scale
        if boosting:
            step *= PLAYER_BOOST_MULTIPLIER

        if keys[pygame.K_w]:
            self.y -= step
        if keys[pygame.K_s]:
            self.y += step
        if keys[pygame.K_a]:
            self.x -= step
        if keys[pygame.K_d]:
            self.x += step

        self.clamp_to_field()
        self._handle_shooting(keys, puck, opponent_goal, boosting)

    def track_keys(self, keys):
        """Follow the shoot keys while play is stopped.

        A key held through a regroup or a face-off is then already known to be
        down, so resuming play does not read it as a fresh press.
        """
        self._take_presses(keys)

    def _take_presses(self, keys):
        """Return the shoot keys that went down since the last frame."""
        held = frozenset(key for key in self.SHOOT_KEYS if keys[key])
        pressed = held - self._held_shoot_keys
        self._held_shoot_keys = held
        return pressed

    def _handle_shooting(self, keys, puck, opponent_goal, boosting):
        """Semi-automatic striking: one swing per press.

        Only keys that went down this frame swing the stick, so a press that
        finds the puck out of reach simply misses instead of holding the swing
        until the puck arrives. Another shot needs another press.
        """
        pressed = self._take_presses(keys)
        if not pressed:
            return

        strike_speed = self.settings.puck_speed
        if boosting:
            strike_speed *= PLAYER_BOOST_MULTIPLIER
        diagonal = strike_speed / math.sqrt(2)

        directions = {
            pygame.K_i: (0, -strike_speed),           # up
            pygame.K_COMMA: (0, strike_speed),        # down
            pygame.K_j: (-strike_speed, 0),           # left
            pygame.K_l: (strike_speed, 0),            # right
            pygame.K_u: (-diagonal, -diagonal),       # up-left
            pygame.K_o: (diagonal, -diagonal),        # up-right
            pygame.K_m: (-diagonal, diagonal),        # down-left
            pygame.K_PERIOD: (diagonal, diagonal),    # down-right
        }
        for key, (dx, dy) in directions.items():
            if key in pressed and self.strike(puck, dx, dy):
                return

        # Aimed shot: pick a random spot inside the opponent's goal mouth.
        if pygame.K_k in pressed:
            goal_x = opponent_goal[0]
            goal_y = random.uniform(GOAL_Y_START, GOAL_Y_END)
            angle = math.atan2(goal_y - self.y, goal_x - self.x)
            self.strike(puck, strike_speed * math.cos(angle), strike_speed * math.sin(angle))


class AIPlayer(Player):
    """A computer skater that carries out the orders its team brain gives it.

    The skater itself holds no tactics: where to go and what to do with the
    puck arrive as a directive from :class:`tactics.TeamBrain`, which decides
    for the whole side at once. Only the skater the brain put on the puck is
    given an action, so team-mates never fight each other for it.

    ``zone`` and ``position`` are kept for spawning and for skating home
    between face-offs.
    """

    ai_controlled = True

    def __init__(self, settings, team, position):
        self.position = position
        self.slot = position
        self.zone = ZONES[team][position]
        super().__init__(settings, team, *home_spot(self.zone, team),
                         BLUE if team == 'user' else RED)
        self.role = None

    @property
    def speed(self):
        """The one AI speed, spread a little by who is in the shirt.

        The base is read off the team rather than off the human: the two
        settings do not always round to the same number, and reading the
        human's would make its line-mates quicker than the opposition's. The
        skater's own skating rating and how tired it is move it either side
        of that base, symmetrically for both sides, so a roster has quick
        players and slow ones without either side being the quicker side.
        """
        return self.settings.ai_speed * self.speed_factor

    def update(self, puck, directive, teammates, opponents, scale):
        self.role = directive.role
        step = self.speed * directive.speed_factor * scale
        dx, dy = _fields.move_direction(
            self, directive.target, puck, teammates, opponents, directive.role)
        self.x += dx * step
        self.y += dy * step
        self.clamp_to_field()
        if directive.aim is not None:
            self.strike_toward(puck, *directive.aim, directive.power)


class Goalkeeper(Player):
    """A goalie that tracks the puck's predicted arrival and clears it away.

    It stands in the mouth on the ice side of its own goal line, since that is
    the line the puck has to cross to count.
    """

    def __init__(self, settings, team):
        goal = goal_for(team)
        x = goal.line_x if team == 'user' else goal.line_x - GOALKEEPER_WIDTH
        super().__init__(settings, team, x,
                         SCREEN_HEIGHT // 2 - settings.goalkeeper_height // 2,
                         BLUE if team == 'user' else RED)
        self.width = GOALKEEPER_WIDTH
        self.rect = pygame.Rect(int(self.x), int(self.y), self.width, self.height)
        self._next_decision = 0.0
        self._target_y = float(SCREEN_HEIGHT // 2 - settings.goalkeeper_height // 2)

    @property
    def radius(self):
        return 0

    @property
    def height(self):
        return self.settings.goalkeeper_height

    @property
    def speed(self):
        # Both goalies are computer-played, so both move alike.
        return self.settings.ai_speed * GOALKEEPER_SPEED_FACTOR

    @property
    def _skill(self):
        attr = 'skill_blue' if self.team == 'user' else 'skill_red'
        return getattr(self.settings, attr, AI_SKILL)

    def _by_skill(self, at_worst, at_best):
        share = (max(1, min(10, self._skill)) - 1) / 9.0
        return at_worst + (at_best - at_worst) * share

    @property
    def is_user_goalie(self):
        return self.team == 'user'

    def _sync_rect(self):
        self.rect.update(int(self.x), int(self.y), self.width, self.height)

    def update(self, puck, scale):
        self._sync_rect()
        now = gameclock.now()
        if now >= self._next_decision:
            predicted_y = self.predict_puck_y(puck)
            noise = self._by_skill(AI_GOALIE_NOISE, 0.0)
            self._target_y = predicted_y + random.gauss(0, noise) - self.height / 2
            self._next_decision = now + self._by_skill(*AI_REACTION_RANGE)
        self.move_toward(self.x, self._target_y, self.speed * scale)
        # Stay inside the goal mouth.
        self.y = max(GOAL_Y_START, min(self.y, GOAL_Y_END - self.height))
        self._sync_rect()

    def predict_puck_y(self, puck):
        """Where the puck will cross this goalie's line, bounces included."""
        goal_line = self.rect.centerx
        if (goal_line - puck.x) * puck.dx <= 0:
            return puck.y  # not coming our way

        heading = 1 if puck.dx > 0 else -1
        y = puck.y
        for _, x, sample_y in simulate_puck(puck, PREDICTION_STEPS):
            y = sample_y
            if (goal_line - x) * heading <= 0:
                break
        return y

    def check_block(self, puck, mates=(), opponents=()):
        """Stop the puck and put it back in play.

        Given team-mates to look at, the goalie makes the outlet pass a real
        goalie makes; with nobody open it falls back to banking the puck out
        toward the nearer wall.
        """
        self._sync_rect()
        puck_rect = pygame.Rect(
            int(puck.x - puck.radius), int(puck.y - puck.radius),
            puck.radius * 2, puck.radius * 2,
        )
        if not self.rect.colliderect(puck_rect):
            return False

        outlet = self._find_outlet(mates, opponents)
        if outlet is not None:
            angle = math.atan2(outlet.y - self.rect.centery,
                               outlet.x - self.rect.centerx)
        else:
            # Clear toward mid-ice: the user goalie shoots right, the AI one left.
            base_angle = 0.0 if self.is_user_goalie else math.pi
            closer_to_top = puck.y < SCREEN_HEIGHT - puck.y
            offset = math.radians(
                GOALKEEPER_CLEAR_ANGLE if closer_to_top else -GOALKEEPER_CLEAR_ANGLE
            )
            angle = base_angle + offset

        speed_multiplier = 1.0 + random.uniform(-STRIKE_SPEED_VARIATION, STRIKE_SPEED_VARIATION)
        speed = self.settings.puck_speed * GOALKEEPER_STRIKE_FACTOR * speed_multiplier
        puck.dx = math.cos(angle) * speed
        puck.dy = math.sin(angle) * speed

        # Nudge the puck clear of the body so it cannot be blocked twice.
        if self.is_user_goalie:
            puck.x = self.rect.right + puck.radius
        else:
            puck.x = self.rect.left - puck.radius
        puck.flash_hit()
        return True

    def _find_outlet(self, mates, opponents):
        """The team-mate furthest up ice with a clear lane, if there is one.

        Anyone too close is skipped: a clearance played into a team-mate's back
        from inside the crease only puts the puck straight back on our net.
        """
        forward = 1 if self.is_user_goalie else -1
        cx, cy = self.rect.centerx, self.rect.centery
        candidates = [
            mate for mate in mates
            if (mate.x - cx) * forward > 0
            and OUTLET_MIN_RANGE <= distance(cx, cy, mate.x, mate.y) <= OUTLET_RANGE
            and lane_is_clear(cx, cy, mate.x, mate.y, opponents, PASS_LANE_WIDTH)
        ]
        return max(candidates, key=lambda mate: (mate.x - cx) * forward, default=None)

    def return_to_zone(self, scale):
        self.move_toward(self.x, SCREEN_HEIGHT / 2 - self.height / 2, self.speed * scale)
        self._sync_rect()
        return True

    def draw(self, screen):
        self._sync_rect()
        pygame.draw.rect(screen, self.color, self.rect)
        # A rectangle, unlike a skater, can be written on corner to corner.
        self.draw_number(screen, *self.rect.center,
                         self.rect.width * GOALIE_JERSEY_BOX,
                         self.rect.height * GOALIE_JERSEY_BOX)


class FaceOff:
    """Reaction-time contest that restarts play after a goal or a stall.

    All of the contest's state lives here and is cleared in one place by
    :meth:`start`, so a resolved face-off can never leak into the next one.

    With ``auto`` set there is no human to react, so the draw is settled by a
    coin toss the moment it arms. Timing out instead would hand every single
    face-off to the same side.
    """

    def __init__(self, auto=False):
        self.auto = auto
        self.ready_at = 0.0
        self.armed_at = None
        self.winner = None

    def start(self):
        self.ready_at = gameclock.now() + random.uniform(*FACE_OFF_DELAY_RANGE)
        self.armed_at = None
        self.winner = None

    @property
    def armed(self):
        """True once the puck has turned red and presses are being timed."""
        return self.armed_at is not None

    def update(self):
        """Arm the contest when the delay elapses; time out in the AI's favour."""
        now = gameclock.now()
        if not self.armed and now >= self.ready_at:
            self.armed_at = now
            if self.auto:
                self.winner = random.choice(('user', 'ai'))
        if self.armed and self.winner is None and now > self.armed_at + FACE_OFF_WINDOW:
            self.winner = 'ai'
        return self.winner

    def press(self):
        """Register the player's attempt. Pressing early loses the draw."""
        if self.winner is not None:
            return self.winner
        reaction = gameclock.now() - self.armed_at if self.armed else -1.0
        self.winner = 'user' if 0.0 < reaction <= FACE_OFF_WINDOW else 'ai'
        return self.winner
