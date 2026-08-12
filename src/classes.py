"""Game objects: the puck, the skaters, the goalies and the face-off contest.

Everything that moves takes a ``scale`` argument: the number of reference
frames the current real frame is worth. Multiplying by it keeps movement
independent of the frame rate.
"""

import math
import random
import time

import pygame

from config import (
    ARRIVAL_TOLERANCE,
    BLACK,
    BLUE,
    CONTACT_GRACE,
    FACE_OFF_DELAY_RANGE,
    FACE_OFF_WINDOW,
    GOALKEEPER_CLEAR_ANGLE,
    GOALKEEPER_SPEED_FACTOR,
    GOALKEEPER_STRIKE_FACTOR,
    GOALKEEPER_WIDTH,
    GOAL_Y_END,
    GOAL_Y_START,
    HOME_OFFSET,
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
    ZONES,
)
from rink import GOALS, confine, goal_for, settle_puck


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

    __slots__ = ('x', 'y', 'dx', 'dy', 'radius')

    def __init__(self, puck):
        self.x, self.y = puck.x, puck.y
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
        ghost.x += ghost.dx
        ghost.y += ghost.dy
        ghost.dx *= PUCK_FRICTION
        ghost.dy *= PUCK_FRICTION

        in_net = settle_puck(ghost)
        yield frame, ghost.x, ghost.y
        if in_net or math.hypot(ghost.dx, ghost.dy) < PUCK_STALL_SPEED:
            return


class Puck:
    def __init__(self, settings, x=None, y=None):
        self.settings = settings
        self.color = BLACK
        self.x = SCREEN_WIDTH // 2 if x is None else x
        self.y = SCREEN_HEIGHT // 2 if y is None else y
        self.dx = 0.0
        self.dy = 0.0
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

    def move(self, scale):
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
        self.x = SCREEN_WIDTH // 2
        self.y = SCREEN_HEIGHT // 2
        self.dx = 0.0
        self.dy = 0.0
        self.color = BLACK

    def draw(self, screen):
        pygame.draw.circle(screen, self.color, (int(self.x), int(self.y)), self.radius)


class Player:
    zone = None  # subclasses that play a position override this
    # Whether a team brain gives this player its orders. The human is part of
    # the side its brain reasons about, but is never told where to go.
    ai_controlled = False

    def __init__(self, settings, team, x, y, color):
        self.settings = settings
        self.team = team
        self.x = x
        self.y = y
        self.color = color
        self.last_strike_time = 0.0
        # Per-reference-frame velocity, used for momentum transfer to the puck.
        self.vx = 0.0
        self.vy = 0.0
        self._prev_x = x
        self._prev_y = y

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
        return time.time() - self.last_strike_time > STRIKE_COOLDOWN

    def strike(self, puck, dx, dy):
        """Send the puck along (dx, dy) if it is in reach and off cooldown."""
        if not self.can_strike():
            return False
        if distance(self.x, self.y, puck.x, puck.y) > self.reach + puck.radius:
            return False

        speed_multiplier = 1.0 + random.uniform(-STRIKE_SPEED_VARIATION, STRIKE_SPEED_VARIATION)
        puck.dx = dx * speed_multiplier
        puck.dy = dy * speed_multiplier
        self.last_strike_time = time.time()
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
        if time.time() - self.last_strike_time < CONTACT_GRACE:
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
        puck.x = self.x + nx * min_dist
        puck.y = self.y + ny * min_dist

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

    def draw(self, screen):
        pygame.draw.circle(screen, self.color, (int(self.x), int(self.y)), self.radius)


class UserPlayer(Player):
    """The human-controlled skater."""

    # Every key that swings the stick, aimed shot included.
    SHOOT_KEYS = (
        pygame.K_i, pygame.K_COMMA, pygame.K_j, pygame.K_l,
        pygame.K_u, pygame.K_o, pygame.K_m, pygame.K_PERIOD,
        pygame.K_k,
    )

    def __init__(self, settings, zone):
        super().__init__(settings, 'user', *home_spot(zone, 'user'), BLUE)
        self.zone = zone
        self.position = 'center'
        self._held_shoot_keys = frozenset()

    @property
    def speed(self):
        return self.settings.user_speed

    def handle_input(self, keys, puck, opponent_goal, scale):
        boosting = keys[pygame.K_SPACE]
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
        self.zone = ZONES[team][position]
        super().__init__(settings, team, *home_spot(self.zone, team),
                         BLUE if team == 'user' else RED)
        self.role = None

    @property
    def speed(self):
        """Every computer skater skates at the same speed, both sides alike.

        Reading it off the team would make the human's team-mates as quick as
        the human, and the two settings do not always round to the same number,
        so one line would simply be faster than the other.
        """
        return self.settings.ai_speed

    def update(self, puck, directive, scale):
        self.role = directive.role
        self.move_toward(*directive.target, self.speed * directive.speed_factor * scale)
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
    def is_user_goalie(self):
        return self.team == 'user'

    def _sync_rect(self):
        self.rect.update(int(self.x), int(self.y), self.width, self.height)

    def update(self, puck, scale):
        self._sync_rect()
        target_y = self.predict_puck_y(puck) - self.height / 2
        self.move_toward(self.x, target_y, self.speed * scale)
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
        self.armed_at = 0.0
        self.winner = None

    def start(self):
        self.ready_at = time.time() + random.uniform(*FACE_OFF_DELAY_RANGE)
        self.armed_at = 0.0
        self.winner = None

    @property
    def armed(self):
        """True once the puck has turned red and presses are being timed."""
        return self.armed_at > 0.0

    def update(self):
        """Arm the contest when the delay elapses; time out in the AI's favour."""
        now = time.time()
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
        reaction = time.time() - self.armed_at if self.armed else -1.0
        self.winner = 'user' if 0.0 < reaction <= FACE_OFF_WINDOW else 'ai'
        return self.winner
