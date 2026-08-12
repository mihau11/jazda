"""Hockey Pong: entry point, menus and the main game loop."""

import math
import sys
import time

import pygame

from classes import AIPlayer, FaceOff, Goalkeeper, Puck, UserPlayer
from config import (
    AI_GOAL_LINE,
    AI_GOAL_POS,
    BLACK,
    BLUE,
    BLUE_LINE_INSET,
    BOARDS,
    BOARD_THICKNESS,
    CENTER_CIRCLE_RADIUS,
    CORNER_RADIUS,
    CREASE,
    CREASE_RADIUS,
    DARK_GRAY,
    FACE_OFF_SPOT_RADIUS,
    FIXED_STEP,
    FPS_FONT_SIZE,
    FPS_MARGIN,
    LINE_SPACING,
    LINE_THICKNESS,
    MAX_CATCH_UP_TIME,
    MIN_FONT_SIZE,
    NETTING,
    ORANGE,
    PUCK_STALL_SPEED,
    PUCK_STALL_TIMEOUT,
    RED,
    RENDER_FPS_CAP,
    SCREEN_HEIGHT,
    SCREEN_WIDTH,
    SCALE,
    SETTINGS_SPEC,
    SURROUND,
    TEXT_MARGIN,
    USER_GOAL_LINE,
    USER_GOAL_POS,
    WHITE,
    ZONE_CIRCLE_OFFSET_X,
    ZONE_CIRCLE_OFFSET_Y,
    Settings,
    ZONES,
)
from rink import GOALS, ice_span
from tactics import TeamBrain

# Formation N fields the user plus (N - 2) AI team-mates against (N - 1) AI
# skaters; formation 1 is goalies only and 6 is a full line each way.
FORMATIONS = {
    1: "Goalkeepers and User Player",
    2: "User vs 1 AI Player",
    3: "User + 1 AI vs 2 AI Players",
    4: "User + 2 AI vs 3 AI Players",
    5: "User + 3 AI vs 4 AI Players",
    6: "Full lines: User + 4 AI vs 5 AI",
}
# The same formations with the user's centre played by a computer skater too,
# which makes every one of them an even match with nobody on the sticks.
SPECTATOR_FORMATIONS = {
    1: "Goalkeepers only",
    2: "1 AI vs 1 AI",
    3: "2 AI vs 2 AI",
    4: "3 AI vs 3 AI",
    5: "4 AI vs 4 AI",
    6: "Full lines: 5 AI vs 5 AI",
}
# The user takes the centre, so its team-mates fill in around it. Both lists
# alternate defence and forward, which keeps the smaller formations balanced
# instead of fielding three forwards and nobody at the back.
USER_AI_POSITIONS = ('left_defense', 'right_wing', 'right_defense', 'left_wing')
USER_POSITIONS = ('center',) + USER_AI_POSITIONS
AI_POSITIONS = ('center', 'right_defense', 'left_wing', 'left_defense', 'right_wing')

CONTROLS = (
    "Move: W A S D          Boost: hold SPACE",
    "Shoot: tap I J K L , . U O M      (K aims at the goal)",
    "Face-off: SPACE when the puck turns red",
)
SPECTATOR_CONTROLS = (
    "Nothing to play: both lines are computer-played",
    "Face-offs settle themselves, so there is no draw to win",
    "Pause with P or ESC to tune the game as it runs",
)

_FONT_CACHE = {}
_FITTED_SIZES = {}


def get_font(size):
    """Fonts are cached; building them per frame is needless work."""
    if size not in _FONT_CACHE:
        _FONT_CACHE[size] = pygame.font.Font(None, size)
    return _FONT_CACHE[size]


def fitted_font(size, text):
    """Scale a design font size to the window, shrinking it to fit the width."""
    key = (size, text)
    if key not in _FITTED_SIZES:
        font_size = max(MIN_FONT_SIZE, round(size * SCALE))
        limit = SCREEN_WIDTH * (1 - 2 * TEXT_MARGIN)
        while font_size > MIN_FONT_SIZE and get_font(font_size).size(text)[0] > limit:
            font_size -= 1
        _FITTED_SIZES[key] = font_size
    return get_font(_FITTED_SIZES[key])


def draw_centered(screen, size, text, y, color=ORANGE):
    """Draw text centred horizontally at y. Returns the height it occupied."""
    surface = fitted_font(size, text).render(text, True, color)
    screen.blit(surface, (SCREEN_WIDTH // 2 - surface.get_width() // 2, int(y)))
    return surface.get_height()


def draw_block(screen, rows, center, gap=LINE_SPACING):
    """Draw rows of (size, text, color) as one vertically centred block.

    Blocks are positioned by their centre, given as a fraction of the window
    height, and stacked by measured text height. A window that is taller than
    the reference shape then gains margins instead of gaps in odd places.
    """
    surfaces = [fitted_font(size, text).render(text, True, color)
                for size, text, color in rows]
    total = sum(surface.get_height() for surface in surfaces) * gap
    y = SCREEN_HEIGHT * center - total / 2
    for surface in surfaces:
        screen.blit(surface, (SCREEN_WIDTH // 2 - surface.get_width() // 2, int(y)))
        y += surface.get_height() * gap
    return y


def draw_fps(screen, fps):
    """Draw the frame rate in the top-left corner.

    Its own font size rather than ``fitted_font``: the text changes every
    frame, and that helper caches a size per string.
    """
    font = get_font(max(MIN_FONT_SIZE, round(FPS_FONT_SIZE * SCALE)))
    margin = round(FPS_MARGIN * SCALE)
    screen.blit(font.render(f"{fps:.0f} FPS", True, ORANGE), (margin, margin))


def draw_rink(screen):
    """The ice itself: rounded boards, zone lines, circles, creases and nets."""
    screen.fill(SURROUND)
    ice = pygame.Rect(0, 0, SCREEN_WIDTH, SCREEN_HEIGHT)
    corner = int(CORNER_RADIUS)
    pygame.draw.rect(screen, WHITE, ice, border_radius=corner)

    for goal in GOALS:
        _draw_crease(screen, goal)

    # Every line stops where the ice does, so none of them runs over a
    # rounded corner and out onto the surround.
    lines = (
        (USER_GOAL_LINE, RED), (AI_GOAL_LINE, RED),
        (BLUE_LINE_INSET, BLUE), (SCREEN_WIDTH - BLUE_LINE_INSET, BLUE),
        (SCREEN_WIDTH / 2, RED),
    )
    for x, color in lines:
        top, bottom = ice_span(x)
        pygame.draw.line(screen, color, (x, top), (x, bottom), LINE_THICKNESS)

    _draw_face_off_marks(screen)
    for goal in GOALS:
        _draw_net(screen, goal)
    pygame.draw.rect(screen, BOARDS, ice, width=BOARD_THICKNESS, border_radius=corner)


def _draw_crease(screen, goal):
    """The half-circle in front of a goal, cut off at the goal line."""
    center_x, center_y = goal.center
    ice_side = min(center_x, center_x + goal.depth_dir * -CREASE_RADIUS)
    clip = pygame.Rect(int(ice_side), 0, int(CREASE_RADIUS), SCREEN_HEIGHT)
    screen.set_clip(clip)
    pygame.draw.circle(screen, CREASE, (int(center_x), int(center_y)), int(CREASE_RADIUS))
    pygame.draw.circle(screen, BLUE, (int(center_x), int(center_y)),
                       int(CREASE_RADIUS), LINE_THICKNESS)
    screen.set_clip(None)


def _draw_face_off_marks(screen):
    """The centre circle and the four end-zone circles, each with its spot."""
    middle = (SCREEN_WIDTH // 2, SCREEN_HEIGHT // 2)
    pygame.draw.circle(screen, BLUE, middle, int(CENTER_CIRCLE_RADIUS), LINE_THICKNESS)
    pygame.draw.circle(screen, RED, middle, FACE_OFF_SPOT_RADIUS)

    for goal_line, inward in ((USER_GOAL_LINE, 1), (AI_GOAL_LINE, -1)):
        x = int(goal_line + inward * ZONE_CIRCLE_OFFSET_X)
        for side in (-1, 1):
            y = int(SCREEN_HEIGHT / 2 + side * ZONE_CIRCLE_OFFSET_Y)
            pygame.draw.circle(screen, RED, (x, y), int(CENTER_CIRCLE_RADIUS),
                               LINE_THICKNESS)
            pygame.draw.circle(screen, RED, (x, y), FACE_OFF_SPOT_RADIUS)


def _draw_net(screen, goal):
    """A net standing on its goal line: mesh inside, and open at the mouth.

    The frame is drawn on three sides only, since the fourth is the opening the
    puck goes through — the same opening the physics leaves free.
    """
    left, top, right, bottom = goal.bounds
    frame = pygame.Rect(int(left), int(top), int(right - left), int(bottom - top))
    pygame.draw.rect(screen, NETTING, frame)

    mouth_x = int(goal.line_x)
    back_x = int(goal.back_x)
    for start, end in (((mouth_x, frame.top), (back_x, frame.top)),
                       ((mouth_x, frame.bottom), (back_x, frame.bottom)),
                       ((back_x, frame.top), (back_x, frame.bottom))):
        pygame.draw.line(screen, RED, start, end, LINE_THICKNESS)

    # The posts: short stubs marking where the mouth ends.
    post = max(LINE_THICKNESS, int(FACE_OFF_SPOT_RADIUS))
    for y in (frame.top, frame.bottom):
        pygame.draw.circle(screen, RED, (mouth_x, y), post // 2 + 1)


def build_teams(settings, formation, spectator=False):
    """Create both line-ups for a formation.

    Normally the user takes its side's centre and only its team-mates are
    computer-played. In spectator mode a computer skater takes that centre
    instead and ``None`` comes back in the user's place, so the same formation
    becomes an even bot-versus-bot line-up with nobody on the ice to control.
    """
    user_positions = USER_POSITIONS[:max(0, formation - 1)]
    user_player = None if spectator else UserPlayer(settings, ZONES['user']['center'])
    user_mates = [
        AIPlayer(settings, 'user', position)
        for position in (user_positions if spectator else user_positions[1:])
    ]
    ai_players = [
        AIPlayer(settings, 'ai', position)
        for position in AI_POSITIONS[:max(0, formation - 1)]
    ]
    return user_player, user_mates, ai_players


def resolve_player_overlaps(players):
    """Separate overlapping skaters so nobody stacks up on a team-mate."""
    for index, first in enumerate(players):
        for second in players[index + 1:]:
            dx = first.x - second.x
            dy = first.y - second.y
            dist = math.hypot(dx, dy)
            min_dist = first.radius + second.radius
            if dist >= min_dist:
                continue

            # Identical positions have no normal; any axis will do.
            nx, ny = (1.0, 0.0) if dist == 0 else (dx / dist, dy / dist)
            shift = (min_dist - dist) / 2
            first.x += nx * shift
            first.y += ny * shift
            second.x -= nx * shift
            second.y -= ny * shift
            first.clamp_to_field()
            second.clamp_to_field()


class Match:
    """One game: rosters, score, puck and the state machine driving them.

    States: PLAYING -> REGROUP -> FACE_OFF -> PLAYING, ending in GAME_OVER
    once a team reaches the score limit.

    In spectator mode there is no human skater: both sides are run by their
    brains and the face-offs settle themselves, so the match plays itself out
    with nothing to control.
    """

    def __init__(self, settings, formation, spectator=False):
        self.settings = settings
        self.spectator = spectator
        self.puck = Puck(settings)
        self.user_player, self.user_mates, self.ai_players = build_teams(
            settings, formation, spectator)
        self.user_side = ([] if self.user_player is None else [self.user_player]) + self.user_mates
        self.skaters = self.user_side + self.ai_players
        self.goalies = [Goalkeeper(settings, 'user'), Goalkeeper(settings, 'ai')]
        # One brain per side, each fed its own goal and the one it attacks.
        self.user_brain = TeamBrain(settings, 'user', USER_GOAL_POS, AI_GOAL_POS)
        self.ai_brain = TeamBrain(settings, 'ai', AI_GOAL_POS, USER_GOAL_POS)
        self.face_off = FaceOff(auto=spectator)
        self.state = 'PLAYING'
        self.user_score = 0
        self.ai_score = 0
        self._stalled_since = None

    @property
    def finished(self):
        return self.state == 'GAME_OVER'

    def press_face_off(self):
        # A spectator's key press is not an attempt at the draw, and an early
        # one would otherwise lose a face-off that settles itself anyway.
        if self.state == 'FACE_OFF' and not self.spectator:
            self.face_off.press()

    def restart_face_off(self):
        """Re-arm the contest, e.g. after a pause ate the reaction window."""
        if self.state == 'FACE_OFF':
            self.face_off.start()

    def update(self, keys, scale):
        step = {
            'REGROUP': self._update_regroup,
            'FACE_OFF': self._update_face_off,
            'PLAYING': self._update_play,
        }.get(self.state)
        if step is not None:
            step(keys, scale)

    def _restart_play(self):
        """Send everyone back to their zones ahead of a new face-off."""
        self._stalled_since = None
        self.state = 'REGROUP'
        # Nobody is chasing anything during a stoppage, and the read of the ice
        # that ends one play must not be the first read of the next.
        self.user_brain.reset()
        self.ai_brain.reset()

    def _sync_velocities(self, scale):
        """Refresh skater velocities.

        Run in every state: if a skater's last known position were left over
        from before a regroup, the first playing frame would read that jump as
        an enormous velocity and fire the puck across the rink.
        """
        for player in self.skaters:
            player.sync_velocity(scale)

    def _update_regroup(self, keys, scale):
        # `all()` would short-circuit and freeze the players behind the first
        # one still skating, so evaluate every player every frame.
        home = [player.return_to_zone(scale) for player in self.skaters]
        for goalie in self.goalies:
            goalie.return_to_zone(scale)
        self._sync_velocities(scale)
        self._track_keys(keys)
        if all(home):
            self.puck.reset()
            self.face_off.start()
            self.state = 'FACE_OFF'

    def _update_face_off(self, keys, scale):
        self.puck.color = RED if self.face_off.armed else BLACK
        self._sync_velocities(scale)
        self._track_keys(keys)
        winner = self.face_off.update()
        if not winner:
            return
        target = self._draw_receiver(winner)
        self.puck.color = BLACK
        self.puck.aim_at(target.x, target.y)
        self._stalled_since = None
        self.state = 'PLAYING'

    def _track_keys(self, keys):
        """Follow the human's shoot keys while play is stopped, if there is one."""
        if self.user_player is not None:
            self.user_player.track_keys(keys)

    def _draw_receiver(self, winner):
        """The skater a won face-off is drawn back to.

        A human takes its own draw. A computer side gives it to its deepest
        player, as a real centre does: back to safety and out from there,
        rather than forward into the crowd around the puck.
        """
        if winner == 'user' and self.user_player is not None:
            return self.user_player
        players, goal, goalie = (
            (self.user_side, USER_GOAL_POS, self.goalies[0]) if winner == 'user'
            else (self.ai_players, AI_GOAL_POS, self.goalies[1])
        )
        if not players:
            return goalie
        return min(players,
                   key=lambda player: math.dist((player.x, player.y), goal))

    def _update_play(self, keys, scale):
        # Each side reads the play once, then its skaters carry out their part.
        user_plan = self.user_brain.plan(
            self.puck, self.user_side, self.ai_players, self.goalies[1])
        ai_plan = self.ai_brain.plan(
            self.puck, self.ai_players, self.user_side, self.goalies[0])

        if self.user_player is not None:
            self.user_player.handle_input(keys, self.puck, AI_GOAL_POS, scale)
        for player in self.ai_players:
            player.update(self.puck, ai_plan[player], scale)
        for player in self.user_mates:
            player.update(self.puck, user_plan[player], scale)

        self.puck.move(scale)
        self.puck.bounce()

        # Skating speed is read before overlap corrections, so only real
        # movement gets transferred to the puck on contact.
        self._sync_velocities(scale)
        resolve_player_overlaps(self.skaters)
        for player in self.skaters:
            player.mark_position()
            player.collide_with_puck(self.puck)

        for goalie in self.goalies:
            mates, rivals = (
                (self.user_side, self.ai_players) if goalie.team == 'user'
                else (self.ai_players, self.user_side)
            )
            goalie.update(self.puck, scale)
            goalie.check_block(self.puck, mates, rivals)

        if self._check_goal():
            return
        self._check_stall()

    def _check_goal(self):
        """A goal is the puck in a net, which it can only reach via the mouth."""
        scored = next((goal for goal in GOALS if goal.scored(self.puck)), None)
        if scored is None:
            return False
        if scored.team == 'user':
            self.ai_score += 1
        else:
            self.user_score += 1

        if max(self.user_score, self.ai_score) >= self.settings.score_limit:
            self._stalled_since = None
            self.state = 'GAME_OVER'
        else:
            self._restart_play()
        return True

    def _check_stall(self):
        """A puck killed off by friction would deadlock the match forever."""
        if self.puck.speed_magnitude() >= PUCK_STALL_SPEED:
            self._stalled_since = None
        elif self._stalled_since is None:
            self._stalled_since = time.time()
        elif time.time() - self._stalled_since > PUCK_STALL_TIMEOUT:
            self._restart_play()

    def draw(self, screen):
        draw_rink(screen)
        self.puck.draw(screen)
        for goalie in self.goalies:
            goalie.draw(screen)
        for player in self.skaters:
            player.draw(screen)

        y = SCREEN_HEIGHT * 0.01
        y += draw_centered(
            screen, 74, f"{self.user_score} - {self.ai_score}", y, BLACK
        ) * LINE_SPACING
        if self.state == 'FACE_OFF' and not self.spectator:
            hint = "NOW!" if self.face_off.armed else "Press SPACE when the puck turns red"
            draw_centered(screen, 32, hint, y, BLACK)


def show_menu(screen, settings):
    """Formation and mode picker. Returns ``(formation, spectator)`` or 'QUIT'."""
    selected = max(FORMATIONS)
    spectator = False
    while True:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                return 'QUIT'
            if event.type != pygame.KEYDOWN:
                continue
            if event.key in (pygame.K_ESCAPE, pygame.K_q):
                return 'QUIT'
            if event.key == pygame.K_LEFT:
                selected = max(min(FORMATIONS), selected - 1)
            elif event.key == pygame.K_RIGHT:
                selected = min(max(FORMATIONS), selected + 1)
            elif event.key in (pygame.K_UP, pygame.K_DOWN, pygame.K_o):
                spectator = not spectator
            elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                return selected, spectator
            elif event.key == pygame.K_s:
                if not show_settings_menu(screen, settings):
                    return 'QUIT'

        labels = SPECTATOR_FORMATIONS if spectator else FORMATIONS
        mode = ("OBSERVER - watch bots play"
                if spectator else "PLAYER - you at centre")
        screen.fill(DARK_GRAY)
        draw_block(screen, [
            (200, str(selected), ORANGE),
            (40, labels[selected], ORANGE),
        ], center=0.30)
        draw_block(screen, [(38, mode, ORANGE)], center=0.50)
        draw_block(screen, [
            (30, line, WHITE)
            for line in (SPECTATOR_CONTROLS if spectator else CONTROLS)
        ], center=0.65)
        draw_block(screen, [
            (35, "LEFT/RIGHT choose - UP/DOWN mode - ENTER start", WHITE),
            (35, "S settings - ESC quit", WHITE),
        ], center=0.88)
        pygame.display.flip()


def show_settings_menu(screen, settings):
    """Edit settings in place. Returns False if the window was closed."""
    selected = 0
    while True:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                return False
            if event.type != pygame.KEYDOWN:
                continue
            if event.key in (pygame.K_ESCAPE, pygame.K_RETURN, pygame.K_KP_ENTER):
                return True
            if event.key == pygame.K_UP:
                selected = (selected - 1) % len(SETTINGS_SPEC)
            elif event.key == pygame.K_DOWN:
                selected = (selected + 1) % len(SETTINGS_SPEC)
            elif event.key == pygame.K_LEFT:
                settings.adjust(SETTINGS_SPEC[selected][1], -1)
            elif event.key == pygame.K_RIGHT:
                settings.adjust(SETTINGS_SPEC[selected][1], 1)

        screen.fill(DARK_GRAY)
        draw_block(screen, [(60, "SETTINGS", ORANGE)], center=0.10)
        draw_block(screen, [
            (40, f"{label}: {getattr(settings, attribute)}",
             ORANGE if index == selected else WHITE)
            for index, (label, attribute, _) in enumerate(SETTINGS_SPEC)
        ], center=0.50, gap=1.6)
        draw_block(screen, [
            (40, "UP/DOWN select - LEFT/RIGHT adjust", WHITE),
            (40, "ESC return", WHITE),
        ], center=0.90)
        pygame.display.flip()


def draw_overlay(screen, alpha):
    overlay = pygame.Surface((SCREEN_WIDTH, SCREEN_HEIGHT), pygame.SRCALPHA)
    overlay.fill((*DARK_GRAY, alpha))
    screen.blit(overlay, (0, 0))


def draw_pause_overlay(screen, spectator=False):
    draw_overlay(screen, 190)
    draw_block(screen, [(100, "PAUSED", ORANGE)], center=0.20)
    draw_block(screen, [
        (40, line, WHITE)
        for line in (SPECTATOR_CONTROLS if spectator else CONTROLS)
    ], center=0.50, gap=1.5)
    draw_block(screen, [(40, "P resume - S settings - M menu", ORANGE)], center=0.82)


def draw_game_over_overlay(screen, match):
    draw_overlay(screen, 215)
    if match.spectator:
        # Nobody's win to claim, so the sides are named by the colour on the ice.
        winner = "BLUE WINS" if match.user_score > match.ai_score else "RED WINS"
    else:
        winner = "YOU WIN" if match.user_score > match.ai_score else "AI WINS"
    draw_block(screen, [
        (110, winner, ORANGE),
        (45, f"Final score {match.user_score} - {match.ai_score}", ORANGE),
    ], center=0.42, gap=1.4)
    draw_block(screen, [(45, "ENTER for the menu - ESC to quit", ORANGE)], center=0.75)


def advance(match, keys, owed):
    """Run whole fixed steps out of ``owed`` seconds; return what is left over.

    One step per reference frame of elapsed time. Stepping the simulation
    rather than stretching a single update by the frame time is what keeps the
    game running at the same speed whatever the frame rate is, and keeps every
    step small enough that the puck cannot tunnel through a player. The
    remainder is carried into the next frame, so no time is lost or invented.
    """
    owed = min(owed, MAX_CATCH_UP_TIME)
    while owed >= FIXED_STEP:
        match.update(keys, 1.0)
        owed -= FIXED_STEP
    return owed


def game_loop(screen, settings, formation, spectator=False):
    """Play one match. Returns 'QUIT' or 'MENU'."""
    clock = pygame.time.Clock()
    match = Match(settings, formation, spectator)
    paused = False
    owed = 0.0  # simulation time the loop still has to run, in seconds

    while True:
        frame_time = clock.tick(RENDER_FPS_CAP) / 1000.0

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                return 'QUIT'
            if event.type != pygame.KEYDOWN:
                continue

            if match.finished:
                if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_m):
                    return 'MENU'
                if event.key in (pygame.K_ESCAPE, pygame.K_q):
                    return 'QUIT'
            elif event.key in (pygame.K_p, pygame.K_ESCAPE):
                paused = not paused
                if not paused:
                    match.restart_face_off()
            elif paused and event.key == pygame.K_m:
                return 'MENU'
            elif paused and event.key == pygame.K_s:
                if not show_settings_menu(screen, settings):
                    return 'QUIT'
            elif not paused and event.key == pygame.K_SPACE:
                match.press_face_off()

        if paused:
            # A pause owes the simulation nothing; resuming must not fast-forward.
            owed = 0.0
        else:
            owed = advance(match, pygame.key.get_pressed(), owed + frame_time)

        # The world first, overlays on top, a single flip per frame.
        match.draw(screen)
        if match.finished:
            draw_game_over_overlay(screen, match)
        elif paused:
            draw_pause_overlay(screen, spectator)
        # Last, so an overlay does not dim the readout.
        draw_fps(screen, clock.get_fps())
        pygame.display.flip()


def main():
    pygame.init()
    screen = pygame.display.set_mode((SCREEN_WIDTH, SCREEN_HEIGHT))
    pygame.display.set_caption("Hockey Pong")

    settings = Settings()
    try:
        while True:
            choice = show_menu(screen, settings)
            if choice == 'QUIT':
                break
            formation, spectator = choice
            if game_loop(screen, settings, formation, spectator) == 'QUIT':
                break
    finally:
        pygame.quit()
    return 0


if __name__ == '__main__':
    sys.exit(main())
