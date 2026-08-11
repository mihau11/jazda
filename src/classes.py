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
    GOALKEEPER_INSET,
    GOALKEEPER_SPEED_FACTOR,
    GOALKEEPER_STRIKE_FACTOR,
    GOALKEEPER_WIDTH,
    GOAL_Y_END,
    GOAL_Y_START,
    HOME_OFFSET,
    PASS_SPEED_FACTOR,
    PLAYER_BOOST_MULTIPLIER,
    PLAYER_PUSH_FACTOR,
    PREDICTION_STEPS,
    PUCK_FRICTION,
    PUCK_RESTITUTION,
    RED,
    RETURN_SPEED_FACTOR,
    SCREEN_HEIGHT,
    SCREEN_WIDTH,
    STRIKE_COOLDOWN,
    STRIKE_DISTANCE,
    STRIKE_SPEED_VARIATION,
    ZONES,
)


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
        """Keep the puck inside the rink, apart from the two goal mouths."""
        radius = self.radius

        if self.y - radius <= 0:
            self.y = radius
            self.dy = abs(self.dy)
        elif self.y + radius >= SCREEN_HEIGHT:
            self.y = SCREEN_HEIGHT - radius
            self.dy = -abs(self.dy)

        in_goal_mouth = GOAL_Y_START < self.y < GOAL_Y_END

        if self.x - radius <= 0 and not in_goal_mouth:
            self.x = radius
            self.dx = abs(self.dx)
        elif self.x + radius >= SCREEN_WIDTH and not in_goal_mouth:
            self.x = SCREEN_WIDTH - radius
            self.dx = -abs(self.dx)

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
        self.x = max(self.radius, min(self.x, SCREEN_WIDTH - self.radius))
        self.y = max(self.radius, min(self.y, SCREEN_HEIGHT - self.radius))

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
        self.position = 'left_attack'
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
    """A zone-playing computer skater."""

    def __init__(self, settings, team, position):
        self.position = position
        self.zone = ZONES[team][position]
        super().__init__(settings, team, *home_spot(self.zone, team),
                         BLUE if team == 'user' else RED)

    @property
    def speed(self):
        return self.settings.team_speed(self.team)

    def update(self, puck, target_goal, teammates, scale):
        target_x, target_y = self.get_target_position(puck, teammates)
        self.move_toward(target_x, target_y, self.speed * scale)
        self.clamp_to_field()
        self.handle_striking(puck, target_goal, teammates)

    def get_target_position(self, puck, teammates):
        """Chase the puck only inside our own zone, and only if nobody closer."""
        teammate_on_puck = any(
            distance(mate.x, mate.y, puck.x, puck.y) <= mate.reach + puck.radius
            for mate in teammates
            if mate is not self
        )

        zone_x, zone_y, zone_w, zone_h = self.zone
        puck_in_zone = (
            zone_x < puck.x < zone_x + zone_w and zone_y < puck.y < zone_y + zone_h
        )
        if teammate_on_puck or not puck_in_zone:
            return home_spot(self.zone, self.team)
        return puck.x, puck.y

    def handle_striking(self, puck, target_goal, teammates):
        my_puck_dist = distance(self.x, self.y, puck.x, puck.y)
        if my_puck_dist > self.reach + puck.radius:
            return

        others = [mate for mate in teammates if mate is not self]
        closest_to_puck = all(
            my_puck_dist <= distance(mate.x, mate.y, puck.x, puck.y) for mate in others
        )
        if not closest_to_puck:
            return

        goal_x, goal_y = target_goal
        my_goal_dist = distance(self.x, self.y, goal_x, goal_y)
        best_mate = min(
            others,
            key=lambda mate: distance(mate.x, mate.y, goal_x, goal_y),
            default=None,
        )

        if best_mate is not None and distance(best_mate.x, best_mate.y, goal_x, goal_y) < my_goal_dist:
            self.strike_toward(puck, best_mate.x, best_mate.y, PASS_SPEED_FACTOR)
        else:
            self.strike_toward(puck, goal_x, goal_y)


class Goalkeeper(Player):
    """A goalie that tracks the puck's predicted arrival and clears it away."""

    def __init__(self, settings, team):
        if team == 'user':
            x = GOALKEEPER_INSET
        else:
            x = SCREEN_WIDTH - GOALKEEPER_WIDTH - GOALKEEPER_INSET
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
        return self.settings.team_speed(self.team) * GOALKEEPER_SPEED_FACTOR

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
        """Simulate the puck forward, with friction and wall bounces."""
        goal_line = self.rect.centerx
        x, y = puck.x, puck.y
        dx, dy = puck.dx, puck.dy
        if (goal_line - x) * dx <= 0:
            return puck.y  # not coming our way

        radius = puck.radius
        heading = 1 if dx > 0 else -1
        for _ in range(PREDICTION_STEPS):
            if (goal_line - x) * heading <= 0:
                break
            x += dx
            y += dy
            dx *= PUCK_FRICTION
            dy *= PUCK_FRICTION
            if y - radius <= 0:
                y = radius
                dy = abs(dy)
            elif y + radius >= SCREEN_HEIGHT:
                y = SCREEN_HEIGHT - radius
                dy = -abs(dy)
            if abs(dx) < 0.01:
                break
        return y

    def check_block(self, puck):
        """Clear the puck at an angle toward the nearer side wall."""
        self._sync_rect()
        puck_rect = pygame.Rect(
            int(puck.x - puck.radius), int(puck.y - puck.radius),
            puck.radius * 2, puck.radius * 2,
        )
        if not self.rect.colliderect(puck_rect):
            return False

        # Clear toward mid-ice: the user goalie shoots right, the AI one left.
        base_angle = 0.0 if self.is_user_goalie else math.pi
        closer_to_top = puck.y < SCREEN_HEIGHT - puck.y
        offset = math.radians(GOALKEEPER_CLEAR_ANGLE if closer_to_top else -GOALKEEPER_CLEAR_ANGLE)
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
    """

    def __init__(self):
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
