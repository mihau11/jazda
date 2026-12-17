"""Hockey Pong: entry point, menus and the main game loop."""

import math
import sys
import time  # the loop's own scheduling only; the game keeps gameclock

import pygame
from pygame._sdl2.video import Window as _SDLWindow, Renderer as _SDLRenderer, Texture as _SDLTexture

import gameclock
import fields as _fields
import hydra
from classes import AIPlayer, FaceOff, Goalkeeper, PlayerOrder, Puck, UserPlayer
from config import (
    AI_GOAL_LINE,
    AI_GOAL_POS,
    AUTO_SUB_THRESHOLDS,
    BLACK,
    BLUE,
    BETTER,
    BLUE_LINE_INSET,
    BOARDS,
    BOARD_THICKNESS,
    CENTER_CIRCLE_RADIUS,
    CORNER_RADIUS,
    CREASE,
    CREASE_RADIUS,
    DARK_GRAY,
    DEFAULT_GAME_SPEED,
    DIM,
    FACE_OFF_SPOT_RADIUS,
    FIXED_STEP,
    FPS_FONT_SIZE,
    FPS_MARGIN,
    GAME_SPEEDS,
    LINE_SPACING,
    LINE_THICKNESS,
    CHANGE_CHECK,
    CHANGE_DESPERATE,
    CHANGE_SAFE_DEPTH,
    MAX_FRAME_WORK,
    MIN_FONT_SIZE,
    NETTING,
    ORANGE,
    POSITION_LABELS,
    POSITION_NAMES,
    PUCK_STALL_SPEED,
    RATING_HEADINGS,
    RATING_NAMES,
    PUCK_STALL_TIMEOUT,
    RED,
    RENDER_FPS_CAP,
    SCREEN_HEIGHT,
    SCREEN_WIDTH,
    SCALE,
    SETTINGS_SPEC,
    SPEED_READOUT_SMOOTHING,
    SPEED_SAMPLE,
    SURROUND,
    USER_GOAL_LINE,
    WORSE,
    USER_GOAL_POS,
    WHITE,
    ZONE_CIRCLE_OFFSET_X,
    ZONE_CIRCLE_OFFSET_Y,
    Settings,
    ZONES,
    setting_text,
)
from rink import GOALS, ice_span
from roster import Unit, build_roster
from eventlog import EventLog
from stats import GameStats
from tactics import TeamBrain
from text import (
    draw_at,
    draw_block,
    draw_centered,
    fit_size,
    get_font,
    scaled_font,
)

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
    "Move: W A S D          Boost: hold SHIFT       SPACE freeze/unfreeze",
    "Shoot: tap I J K L , . U O M      (K aims at the goal)",
    "Face-off: F when the puck turns red",
    "LEFT/RIGHT change game speed        V toggle intent arrows",
    "Pause with P or ESC, then C to change your lines",
)
SPECTATOR_CONTROLS = (
    "Nothing to play: both lines are computer-played",
    "Face-offs settle themselves, so there is no draw to win",
    "LEFT/RIGHT slow the game down or speed it up",
    "SPACE freezes/unfreezes the play",
    "V toggles intent arrows: where each player is headed and what they plan to do",
    "Pause with P or ESC to tune the game as it runs",
    "C shows the blue bench: numbers, ratings and roles",
)

def draw_fps(screen, fps):
    """Draw the frame rate in the top-left corner.

    Its own font size rather than ``fitted_font``: the text changes every
    frame, and that helper caches a size per string.
    """
    font = scaled_font(FPS_FONT_SIZE)
    margin = round(FPS_MARGIN * SCALE)
    screen.blit(font.render(f"{fps:.0f} FPS", True, ORANGE), (margin, margin))


def draw_playback(screen, playback):
    """The observer's readout: top-right, mirroring the frame rate opposite.

    Its own font size rather than ``fitted_font`` for the same reason as the
    frame rate: the text changes as the speed does, and that helper caches a
    size per string.
    """
    font = scaled_font(FPS_FONT_SIZE)
    margin = round(FPS_MARGIN * SCALE)
    surface = font.render(playback.label, True, ORANGE)
    screen.blit(surface, (SCREEN_WIDTH - margin - surface.get_width(), margin))
    if playback.frozen:
        # A still rink and a slow one look alike for the first moment, so the
        # freeze says so on the ice as well as in the corner.
        draw_centered(screen, 34, "SPACE to unfreeze - LEFT/RIGHT change speed",
                      SCREEN_HEIGHT * 0.92, BLACK)


_rink_surface = None


def _build_rink_surface():
    """Render the static rink geometry once onto a Surface for fast blitting."""
    surf = pygame.Surface((SCREEN_WIDTH, SCREEN_HEIGHT))
    surf.fill(SURROUND)
    ice = pygame.Rect(0, 0, SCREEN_WIDTH, SCREEN_HEIGHT)
    corner = int(CORNER_RADIUS)
    pygame.draw.rect(surf, WHITE, ice, border_radius=corner)
    for goal in GOALS:
        _draw_crease(surf, goal)
    lines = (
        (USER_GOAL_LINE, RED), (AI_GOAL_LINE, RED),
        (BLUE_LINE_INSET, BLUE), (SCREEN_WIDTH - BLUE_LINE_INSET, BLUE),
        (SCREEN_WIDTH / 2, RED),
    )
    for x, color in lines:
        top, bottom = ice_span(x)
        pygame.draw.line(surf, color, (x, top), (x, bottom), LINE_THICKNESS)
    _draw_face_off_marks(surf)
    for goal in GOALS:
        _draw_net(surf, goal)
    pygame.draw.rect(surf, BOARDS, ice, width=BOARD_THICKNESS, border_radius=corner)
    return surf


def draw_rink(screen):
    """The ice itself: blit the pre-rendered static surface."""
    global _rink_surface
    if _rink_surface is None:
        _rink_surface = _build_rink_surface()
    screen.blit(_rink_surface, (0, 0))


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
    """Create both line-ups for a formation, and the squads behind them.

    Normally the user takes its side's centre and only its team-mates are
    computer-played. In spectator mode a computer skater takes that centre
    instead and ``None`` comes back in the user's place, so the same formation
    becomes an even bot-versus-bot line-up with nobody on the ice to control.

    The skaters built here are *shirts*: each holds one slot for the whole
    match, and a line change puts a different roster player in it. See
    src/roster.py for why they are never swapped out.
    """
    user_slots = USER_POSITIONS[:max(0, formation - 1)]
    ai_slots = AI_POSITIONS[:max(0, formation - 1)]

    user_player = None if spectator else UserPlayer(settings, ZONES['user']['center'])
    user_mates = [
        AIPlayer(settings, 'user', position)
        for position in (user_slots if spectator else user_slots[1:])
    ]
    ai_players = [AIPlayer(settings, 'ai', position) for position in ai_slots]

    rosters = {'user': build_roster('user', user_slots),
               'ai': build_roster('ai', ai_slots)}
    user_side = ([] if user_player is None else [user_player]) + user_mates
    for side, skaters in (('user', user_side), ('ai', ai_players)):
        fill_shirts(rosters[side], skaters)
    return user_player, user_mates, ai_players, rosters


def fill_shirts(roster, skaters):
    """Point every skater at whoever the roster has in its slot.

    Called after a change as well as at the start, and it is the only place
    the two halves meet: the roster decides who is playing, the skaters on the
    ice are told whose shirt they are now wearing.
    """
    for skater in skaters:
        profile = roster.profile_for(skater.slot)
        if profile is not None:
            skater.profile = profile


def resolve_player_overlaps(players):
    """Separate overlapping skaters so nobody stacks up on a team-mate."""
    if len(players) < 2:
        return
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
        # A new match starts a new clock, so nothing of the last one's timing
        # is still owed to anybody.
        gameclock.reset()
        self.settings = settings
        self.spectator = spectator
        self.puck = Puck(settings)
        self.user_player, self.user_mates, self.ai_players, self.rosters = (
            build_teams(settings, formation, spectator))
        self.user_side = ([] if self.user_player is None else [self.user_player]) + self.user_mates
        self.skaters = self.user_side + self.ai_players
        self.sides = {'user': self.user_side, 'ai': self.ai_players}
        self.goalies = [Goalkeeper(settings, 'user'), Goalkeeper(settings, 'ai')]
        for goalie in self.goalies:
            goalie.profile = self.rosters[goalie.team].goalie
        # One brain per side, each fed its own goal and the one it attacks.
        self.user_brain = TeamBrain(settings, 'user', USER_GOAL_POS, AI_GOAL_POS)
        self.ai_brain = TeamBrain(settings, 'ai', AI_GOAL_POS, USER_GOAL_POS)
        self.face_off = FaceOff(auto=spectator)
        self.state = 'PLAYING'
        self.user_score = 0
        self.ai_score = 0
        self._stalled_since = None
        self._next_change_look = 0.0
        self.game_stats = GameStats()
        self.event_log = EventLog()
        self._play_time = 0.0   # seconds of PLAYING state only (stoppages excluded)
        self._faceoff_pos = None          # (x, y) for next face-off; None = centre
        self._icing_candidate = None      # team whose shot may result in icing
        self._icing_message_until = -1.0  # show "ICING" until this game-clock time

    @property
    def finished(self):
        return self.state == 'GAME_OVER'

    def press_face_off(self):
        # A spectator's key press is not an attempt at the draw, and an early
        # one would otherwise lose a face-off that settles itself anyway.
        if self.state == 'FACE_OFF' and not self.spectator:
            self.face_off.press()

    def restart_face_off(self):
        """Re-arm the contest, so a pause never costs the human the draw.

        The match clock stops with the match, so a pause cannot run the delay
        or the reaction window down by itself. It can still interrupt one
        mid-window, though, and nobody reacts to a puck they were looking away
        from: the draw is dealt fresh instead.
        """
        if self.state == 'FACE_OFF':
            self.face_off.start()

    def update(self, keys, scale):
        if self.state == 'PLAYING':
            self._update_play(keys, scale)
        elif self.state == 'REGROUP':
            self._update_regroup(keys, scale)
        elif self.state == 'FACE_OFF':
            self._update_face_off(keys, scale)
        else:
            return
        self._spend_energy(scale)

    def _consider_change(self):
        """Look at the bench now and then, rather than on every frame."""
        now = gameclock.now()
        if now < self._next_change_look:
            return
        self._next_change_look = now + CHANGE_CHECK
        self._auto_change(on_the_fly=True)
        self._auto_sub_user_mates(on_the_fly=True)

    def _spend_energy(self, scale):
        """Wear the skaters on the ice down, and let the bench recover.

        Run in every state, including the stoppages: a shift is a shift, and
        a side that stood around waiting for a face-off has still been out
        there. Measured against the match clock like every other delay, so a
        slowed-down game tires its players at the same rate per shift rather
        than per second of real time.
        """
        seconds = scale * FIXED_STEP
        for side, skaters in self.sides.items():
            efforts = {skater.slot: skater.effort for skater in skaters}
            self.rosters[side].tick(seconds, efforts)
            for profile in self.rosters[side].on_ice.values():
                self.game_stats.add_toi(profile, seconds)
        for goalie in self.goalies:
            if goalie.profile:
                self.game_stats.add_toi(goalie.profile, seconds)

    def _snap(self):
        """Positions of every skater and goalie at this instant.

        Stored with each event so the snapshot viewer can draw the whole ice.
        Only called at the moments something notable happens, so the cost is
        proportional to events, not to frames.
        """
        positions = [(p.profile, p.team, p.x, p.y)
                     for p in self.skaters if p.profile]
        positions += [(g.profile, g.team, g.rect.centerx, g.rect.centery)
                      for g in self.goalies if g.profile]
        return positions

    def change_lines(self, side):
        """Put the roster's current choice of players into the shirts."""
        fill_shirts(self.rosters[side], self.sides[side])

    def _auto_change(self, on_the_fly=False):
        """The computer sides roll their own lines when the shift is up.

        Your side is yours: it changes when you say so, from the pause
        screen. An opponent that never changed would simply skate itself into
        the ice, which is not an opponent. With nobody playing at all, both
        sides look after themselves.

        At a stoppage anyone may change. During play they go when the play
        allows it, which is what a change on the fly is: with the puck down
        the other end, or at least out of our own zone. A side pinned in its
        own end for long enough changes anyway, because the alternative is a
        line that cannot skate.
        """
        for side in ('user', 'ai'):
            if side == 'user' and self.user_player is not None:
                continue
            roster = self.rosters[side]
            if not roster.needs_change(self.settings.shift_length):
                continue
            if on_the_fly and not self._change_is_on(roster, side):
                continue
            roster.auto_change()
            self.change_lines(side)
        # Individual player subs at stoppages (on-the-fly handled separately).
        if not on_the_fly:
            self._auto_sub_user_mates(on_the_fly=False)

    def _auto_sub_user_mates(self, on_the_fly=False):
        """Replace tired AI team-mates with fresher bench players.

        Only acts when the Auto Sub setting is non-zero and skips positions
        where nobody on the bench is any fresher than whoever is out there.
        The human's own skater is never touched — only the computer-played
        team-mates. During play the same safe-zone check that governs line
        changes applies; at stoppages it is lifted.
        """
        threshold = AUTO_SUB_THRESHOLDS[self.settings.auto_sub]
        if threshold <= 0.0 or not self.user_mates:
            return

        roster = self.rosters['user']
        if on_the_fly and not self._change_is_on(roster, 'user'):
            return

        changed = False
        for player in self.user_mates:
            if player.profile is None:
                continue
            if player.profile.energy >= threshold:
                continue
            # Find the freshest bench player who plays the same position.
            candidates = [p for p in roster.bench
                          if p.position == player.slot]
            if not candidates:
                continue
            freshest = max(candidates, key=lambda p: p.energy)
            if freshest.energy <= player.profile.energy:
                continue   # bench is no fresher; not worth it
            roster.assign(player.slot, freshest)
            changed = True

        if changed:
            self.change_lines('user')

    def _change_is_on(self, roster, side):
        """Whether this side can afford to change with the play running."""
        if min((p.energy for p in roster.on_ice.values()), default=1.0) <= CHANGE_DESPERATE:
            return True
        own_goal = USER_GOAL_POS if side == 'user' else AI_GOAL_POS
        return (math.dist((self.puck.x, self.puck.y), own_goal)
                > SCREEN_WIDTH * CHANGE_SAFE_DEPTH)

    def _restart_play(self):
        """Send everyone back to their zones ahead of a new face-off."""
        self._stalled_since = None
        self.state = 'REGROUP'
        # A stoppage is when a bench changes, and it happens once here rather
        # than every frame of the regroup: a side whose whole roster was
        # spent would otherwise roll its lines over and over.
        self._auto_change()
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
            if self._faceoff_pos is not None:
                self.puck.place(*self._faceoff_pos)
                self.puck.dx = 0.0
                self.puck.dy = 0.0
                self._faceoff_pos = None
            else:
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

    def _execute_order(self, player, puck, scale):
        """Drive ``player`` by its first manual order and pop it when done."""
        order = player.order_queue[0]
        player.role = 'order'
        dest = order.move_to if order.move_to is not None else (player.x, player.y)
        arrived = player.move_toward(*dest, player.speed * scale)
        player.clamp_to_field()
        struck = False
        if order.shoot_aim is not None:
            struck = bool(player.strike_toward(puck, *order.shoot_aim))
        # Advance the queue when the order is fulfilled.
        if order.move_to is not None and arrived:
            player.order_queue.pop(0)
        elif order.move_to is None and struck:
            player.order_queue.pop(0)

    def _update_play(self, keys, scale):
        self._play_time += FIXED_STEP
        limit = self.settings.time_limit * 60
        if limit > 0 and self._play_time >= limit:
            self._play_time = limit
            self._stalled_since = None
            self.state = 'GAME_OVER'
            return
        self._consider_change()
        # Each side reads the play once, then its skaters carry out their part.
        user_plan = self.user_brain.plan(
            self.puck, self.user_side, self.ai_players, self.goalies[1])
        ai_plan = self.ai_brain.plan(
            self.puck, self.ai_players, self.user_side, self.goalies[0])

        pre_strike = {p: p.last_strike_time for p in self.skaters}

        if self.user_player is not None:
            self.user_player.handle_input(keys, self.puck, AI_GOAL_POS, scale)
        for player in self.ai_players:
            if player.order_queue:
                self._execute_order(player, self.puck, scale)
            else:
                player.update(self.puck, ai_plan[player],
                              self.ai_players, self.user_side, scale)
        for player in self.user_mates:
            if player.order_queue:
                self._execute_order(player, self.puck, scale)
            else:
                player.update(self.puck, user_plan[player],
                              self.user_side, self.ai_players, scale)

        # Record shots before puck.move alters the velocity set by strike().
        for player in self.skaters:
            if player.last_strike_time != pre_strike[player] and player.profile:
                opp_goal_x = (AI_GOAL_POS[0] if player.team == 'user'
                               else USER_GOAL_POS[0])
                is_shot = self.puck.dx * (opp_goal_x - player.x) > 0
                self.game_stats.record_shot(player.profile, player.team, is_shot)
                self.event_log.record_strike(
                    player.profile, player.team,
                    player.x, player.y,
                    self.puck.x, self.puck.y, is_shot,
                    self._snap())
                # Icing candidate: shot from shooter's own half of the ice.
                center = SCREEN_WIDTH / 2
                in_own_half = (player.x < center if player.team == 'user'
                               else player.x > center)
                self._icing_candidate = player.team if in_own_half else None

        self.puck.move(scale)
        self.puck.bounce()

        # Skating speed is read before overlap corrections, so only real
        # movement gets transferred to the puck on contact.
        self._sync_velocities(scale)
        resolve_player_overlaps(self.skaters)
        for player in self.skaters:
            player.mark_position()

        for goalie in self.goalies:
            mates, rivals = (
                (self.user_side, self.ai_players) if goalie.team == 'user'
                else (self.ai_players, self.user_side)
            )
            goalie.update(self.puck, scale)
            if goalie.check_block(self.puck, mates, rivals) and goalie.profile:
                self._icing_candidate = None
                self.game_stats.record_save(goalie.profile, goalie.team)
                self.event_log.record_save(
                    goalie.profile, goalie.team,
                    goalie.rect.centerx, goalie.rect.centery,
                    self.puck.x, self.puck.y,
                    self._snap())

        if self._check_goal():
            return
        if self._check_icing():
            return
        self._check_stall()

    def _check_goal(self):
        """A goal is the puck in a net, which it can only reach via the mouth."""
        scored = next((goal for goal in GOALS if goal.scored(self.puck)), None)
        if scored is None:
            return False
        scoring_team = 'ai' if scored.team == 'user' else 'user'
        if scored.team == 'user':
            self.ai_score += 1
        else:
            self.user_score += 1

        on_ice = {side: {s.profile for s in skaters if s.profile}
                  for side, skaters in self.sides.items()}
        for goalie in self.goalies:
            if goalie.profile:
                on_ice[goalie.team].add(goalie.profile)
        self.game_stats.record_goal(scoring_team, on_ice)
        self.event_log.record_goal(scoring_team, self.puck.x, self.puck.y,
                                   self._snap())

        if self.settings.score_limit and max(self.user_score, self.ai_score) >= self.settings.score_limit:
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
            self._stalled_since = gameclock.now()
        elif gameclock.now() - self._stalled_since > PUCK_STALL_TIMEOUT:
            self._restart_play()

    def _check_icing(self):
        """Call icing when an untouched puck shot from behind centre reaches
        the opponent's goal line. The offending team faces off in their own
        defensive zone.

        Returns True when icing is called so the caller can bail out early.
        """
        if self._icing_candidate is None:
            return False
        team = self._icing_candidate
        if team == 'user' and self.puck.x >= AI_GOAL_LINE:
            pass
        elif team == 'ai' and self.puck.x <= USER_GOAL_LINE:
            pass
        else:
            return False

        # Place the next face-off at the defensive-zone dot on the puck's side.
        self._icing_candidate = None
        self._icing_message_until = gameclock.now() + 2.5
        half_y = SCREEN_HEIGHT / 2
        spot_y = (half_y - ZONE_CIRCLE_OFFSET_Y
                  if self.puck.y < half_y
                  else half_y + ZONE_CIRCLE_OFFSET_Y)
        if team == 'user':
            self._faceoff_pos = (USER_GOAL_LINE + ZONE_CIRCLE_OFFSET_X, spot_y)
        else:
            self._faceoff_pos = (AI_GOAL_LINE - ZONE_CIRCLE_OFFSET_X, spot_y)
        self._restart_play()
        return True

    def draw(self, screen):
        draw_rink(screen)
        self.puck.draw(screen)
        self.puck.draw_flash(screen)
        for goalie in self.goalies:
            goalie.draw(screen)
        for player in self.skaters:
            player.draw(screen)

        y = SCREEN_HEIGHT * 0.01
        y += draw_centered(
            screen, 74, f"{self.user_score} - {self.ai_score}", y, BLACK
        ) * LINE_SPACING

        limit = self.settings.time_limit * 60
        if limit > 0:
            remaining = max(0, limit - self._play_time)
            t = int(remaining)
            time_str = f"{t // 60}:{t % 60:02d}"
            color = RED if remaining < 60 else BLACK
        else:
            t = int(self._play_time)
            time_str = f"{t // 60}:{t % 60:02d}"
            color = BLACK
        y += draw_centered(screen, 28, time_str, y, color) * LINE_SPACING

        if self.state == 'FACE_OFF' and not self.spectator:
            hint = "NOW!" if self.face_off.armed else "Press F when the puck turns red"
            draw_centered(screen, 32, hint, y, BLACK)

        if gameclock.now() < self._icing_message_until:
            draw_centered(screen, 38, "ICING", SCREEN_HEIGHT * 0.80, RED)


def show_menu(screen, settings):
    """Formation and mode picker. Returns ``(formation, spectator)`` or 'QUIT'."""
    selected = max(FORMATIONS)
    spectator = False
    while True:
        for event in hydra.events():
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
        for event in hydra.events():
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
            (40, setting_text(row, settings),
             ORANGE if index == selected else WHITE)
            for index, row in enumerate(SETTINGS_SPEC)
        ], center=0.50, gap=1.6)
        draw_block(screen, [
            (40, "UP/DOWN select - LEFT/RIGHT adjust", WHITE),
            (40, "ESC return", WHITE),
        ], center=0.90)
        pygame.display.flip()


# --- the bench -------------------------------------------------------------
# The line-change screen, measured as fractions of the window like every
# other menu. Its rows are the longest lines of text in the game, so the two
# halves of it are stacked rather than set side by side.
CHANGE_FONT = 34
CHANGE_TITLE = 44
CHANGE_TOP = 0.15
CHANGE_ROW = 1.25       # multiple of a line's height between rows
CHANGE_MARGIN = 0.03    # clear of each edge
CHANGE_BOTTOM = 0.73    # where the list has to stop
CHANGE_FOOTER = 0.755   # and where what the change would do begins
ENERGY_CELLS = 5        # blocks in the little energy bar
# Its own floor, below the menus' MIN_FONT_SIZE. Reaching for it means the
# rows have already given up their least useful fields and are still too
# big, which only a very small window manages.
CHANGE_MIN_FONT = 9


def energy_bar(energy):
    """An energy as a short bar plus its percentage."""
    filled = int(round(max(0.0, min(1.0, energy)) * ENERGY_CELLS))
    return f"{'#' * filled}{'.' * (ENERGY_CELLS - filled)} {energy * 100:3.0f}%"


def _ice_row(slot, profile, skater, compact=False):
    """One skater on the ice: who is in the shirt, and what they are doing.

    The last column is the role the team brain is currently giving that
    skater — the only place in the game that read is visible. The shirt you
    are playing yourself has none, because the brain reads you as part of
    the side but never tells you where to go.
    """
    label = POSITION_LABELS.get(slot, slot)
    if profile is None:
        return f"{label:>3}  -- nobody --"
    if skater is None:
        doing = '-'
    elif not skater.ai_controlled:
        doing = 'you'
    else:
        doing = skater.role or '-'
    out = '' if profile.position == slot else '!'
    head = f"{label:>3}{out:1} #{profile.number:<2} "
    if compact:
        return f"{head}{profile.name:<9.9} {energy_bar(profile.energy)} {doing}"
    return (f"{head}{profile.name:<12.12} {profile.style:<11.11} "
            f"{energy_bar(profile.energy)} {profile.shift_seconds:3.0f}s {doing}")


def _unit_row(unit, compact=False):
    """One line or pair, as a thing you can send out in a single press."""
    numbers = " ".join(f"#{p.number}" for p in unit.players)
    if compact:
        return f"{unit.name:<7} {unit.state:<6} {energy_bar(unit.energy)}"
    return (f"{unit.name:<7} {numbers:<15.15} {unit.state:<6} "
            f"{energy_bar(unit.energy)}")


def _player_row(profile, compact=False):
    """One player off the ice, as a thing you can send out in a single press."""
    head = f"{profile.label:>3}  #{profile.number:<2} "
    if compact:
        return f"{head}{profile.name:<9.9} {energy_bar(profile.energy)}"
    return (f"{head}{profile.name:<12.12} {profile.style:<11.11} "
            f"{energy_bar(profile.energy)}")


def _rated_name(thing):
    """How a player or a whole unit is named in the comparison."""
    if hasattr(thing, 'players'):
        return thing.name
    return f"#{thing.number} {thing.name}"


def _rating_cells(thing):
    """One row of ratings, as text.

    A player's rating is a whole number out of ten; a unit's is the average
    of the players in it, so it is shown to a decimal place and is honest
    about being an average.
    """
    whole = not hasattr(thing, 'players')
    return [f"{thing.rating(name):.0f}" if whole else f"{thing.rating(name):.1f}"
            for name in RATING_NAMES]


def _displaced_name(label, displaced):
    """What to call the players a unit would come on for.

    Usually they are a line, and saying so is clearer than listing them.
    After a swap they can be a line and a half, and then the honest answer
    is that they are simply whoever is out there.
    """
    lines = {profile.line for profile in displaced}
    if len(lines) == 1:
        return f"{label} {lines.pop() + 1}"
    return "on ice now"


def comparison(roster, option):
    """The selected change as two rows of ratings: coming on, going off.

    Returns ``(coming_on, going_off)``, each ``(label, name, cells)``, with
    ``going_off`` ``None`` when nothing is being replaced — an empty place,
    or something already on the ice. A unit is compared against whoever
    holds its places at this moment rather than against whichever line was
    last sent out, so the figures still mean something after a swap has
    broken a line up.
    """
    if option is None:
        return None, None
    kind, thing = option
    if kind == 'unit':
        if thing.on_ice:
            return None, None
        displaced = roster.displaced_by(thing)
        going_off = (Unit(thing.label, -1, displaced, len(displaced),
                          _displaced_name(thing.label, displaced))
                     if displaced else None)
    else:
        if roster.is_on_ice(thing):
            return None, None
        going_off = roster.replaces(thing)
    coming_on = ('on', _rated_name(thing), _rating_cells(thing))
    if going_off is None:
        return coming_on, None
    return coming_on, ('off', _rated_name(going_off), _rating_cells(going_off))


def change_options(roster):
    """Everything one press of ENTER could do, in the order it is listed.

    Whole units first, then the players waiting. It is one list so that
    there is one cursor and one key: whatever is under the cursor is what
    happens, and nothing has to be selected somewhere else first.
    """
    return ([('unit', unit) for unit in roster.units()]
            + [('player', profile) for profile in roster.bench])


def apply_option(roster, option):
    """Carry out whichever change the cursor is on."""
    kind, thing = option
    if kind == 'unit':
        roster.apply_unit(thing)
    else:
        roster.send_on(thing)


def option_row(option, compact=False):
    kind, thing = option
    return (_unit_row(thing, compact) if kind == 'unit'
            else _player_row(thing, compact))


def option_summary(roster, option):
    """What pressing ENTER on this would do, in words.

    Said before the press rather than after, which is the whole difference
    between choosing a change and finding out what you chose.
    """
    if option is None:
        return "nothing to change"
    kind, thing = option
    if kind == 'unit':
        if thing.on_ice:
            return f"{thing.name} is already out"
        names = ", ".join(f"#{p.number} {p.name}" for p in thing.players)
        return f"ENTER sends {thing.name} out: {names}"
    going_off = roster.replaces(thing)
    place = POSITION_NAMES.get(thing.position, thing.position)
    if going_off is thing:
        return f"#{thing.number} {thing.name} is already out"
    if going_off is None:
        return f"ENTER sends #{thing.number} {thing.name} out at {place}"
    return (f"ENTER sends #{thing.number} {thing.name} out at {place}, "
            f"for #{going_off.number} {going_off.name}")


def show_change_menu(screen, match):
    """The bench: who is out, who is waiting, and how to change it.

    One list, one cursor, one key. Every row of the lower list is a change
    you could make — a whole line, a whole pair, or one player — and the
    line beneath says what ENTER would do before you press it. A change
    takes effect at once: the shirt on the ice stays where it is and a
    different player steps into it.
    """
    roster = match.rosters['user']
    picked = 0
    while True:
        options = change_options(roster)
        picked = min(picked, max(0, len(options) - 1))

        for event in hydra.events():
            if event.type == pygame.QUIT:
                return False
            if event.type != pygame.KEYDOWN:
                continue
            if event.key in (pygame.K_ESCAPE, pygame.K_c):
                return True
            if event.key == pygame.K_UP:
                picked -= 1
            elif event.key == pygame.K_DOWN:
                picked += 1
            elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                if options:
                    apply_option(roster, options[picked])
                    match.change_lines('user')
            if options:
                picked %= len(options)

        _draw_change_menu(screen, match, roster, options, picked)
        pygame.display.flip()


def _draw_change_menu(screen, match, roster, options, picked):
    screen.fill(DARK_GRAY)
    draw_block(screen, [(CHANGE_TITLE, "LINE CHANGE", ORANGE)], center=0.06)

    left = SCREEN_WIDTH * CHANGE_MARGIN
    room = SCREEN_WIDTH * (1 - 2 * CHANGE_MARGIN)
    by_slot = {skater.slot: skater for skater in match.sides['user']}
    chosen = options[picked] if options else None

    def rows_at(compact):
        ice = [_ice_row(slot, roster.profile_for(slot), by_slot.get(slot), compact)
               for slot in roster.ice_order()]
        return ice, [option_row(option, compact) for option in options]

    # Shrunk to fit like every other block of text, and if the full rows
    # will only fit at a size below what the menus consider legible, they
    # give up their least useful fields instead — less to read beats too
    # small to read.
    headings = ("ON THE ICE   five play: a forward line and a defence pair",
                "CHANGE A WHOLE LINE OR PAIR", "OR SEND ONE PLAYER OUT")
    ice_rows, option_rows = rows_at(False)
    # Three headings and a row for everything else, all of which has to fit
    # between the title and the footer.
    lines = len(ice_rows) + len(option_rows) + len(headings)
    span = SCREEN_HEIGHT * (CHANGE_BOTTOM - CHANGE_TOP)
    size = _change_size(ice_rows + option_rows + list(headings), room, span, lines)
    if size < MIN_FONT_SIZE:
        ice_rows, option_rows = rows_at(True)
        headings = ("ON THE ICE", "LINES AND PAIRS", "PLAYERS")
        size = _change_size(ice_rows + option_rows + list(headings),
                            room, span, lines)
    font = get_font(size)
    step = min(font.get_height() * CHANGE_ROW, span / max(lines, 1))

    y = SCREEN_HEIGHT * CHANGE_TOP
    draw_at(screen, font, " " + headings[0], left, y, ORANGE)
    y += step
    for row in ice_rows or [" nobody"]:
        draw_at(screen, font, " " + row, left, y, WHITE)
        y += step

    # The one list the cursor runs down, under two headings that say what
    # each half of it does. A row for something already on the ice is drawn
    # dim: it is there to tell you so, not to be picked.
    units = sum(1 for kind, _ in options if kind == 'unit')
    draw_at(screen, font, " " + headings[1], left, y, ORANGE)
    y += step
    for index, row in enumerate(option_rows or [" nobody"]):
        if index == units:
            draw_at(screen, font, " " + headings[2], left, y, ORANGE)
            y += step
        lit = bool(option_rows) and index == picked
        if lit:
            color = ORANGE
        elif index < len(options) and _already_out(roster, options[index]):
            color = DIM
        else:
            color = WHITE
        draw_at(screen, font, ('>' if lit else ' ') + row, left, y, color)
        y += step

    y = SCREEN_HEIGHT * CHANGE_FOOTER
    draw_at(screen, font, " " + option_summary(roster, chosen), left, y, ORANGE)
    _draw_comparison(screen, font, left, y + step, step,
                     *comparison(roster, chosen))
    draw_block(screen, [
        (CHANGE_FONT, "UP/DOWN choose - ENTER change - ESC back", WHITE),
    ], center=0.96)


def _draw_comparison(screen, font, left, y, step, coming_on, going_off):
    """The two rows of ratings, in columns, with what the change costs.

    The incoming row is coloured against the outgoing one — green for a
    rating the change gains, red for one it gives up — which is the whole
    point of putting the two next to each other.
    """
    if coming_on is None:
        return
    rows = [row for row in (coming_on, going_off) if row is not None]
    names = max(font.size(f" {label} {name}")[0] for label, name, _ in rows)
    gap = font.size("  ")[0]
    widths = [max(font.size(head)[0],
                  *(font.size(row[2][index])[0] for row in rows))
              for index, head in enumerate(RATING_HEADINGS)]

    def columns():
        x = left + names + gap
        for width in widths:
            yield x, width
            x += width + gap

    for (x, width), head in zip(columns(), RATING_HEADINGS):
        draw_at(screen, font, head, x + width / 2, y, DIM, center=True)

    for row_index, (label, name, cells) in enumerate(rows):
        y += step
        lit = row_index == 0
        draw_at(screen, font, f" {label} {name}", left, y, WHITE if lit else DIM)
        for index, ((x, width), cell) in enumerate(zip(columns(), cells)):
            color = DIM
            if lit:
                color = WHITE if going_off is None else _verdict(
                    cell, going_off[2][index])
            draw_at(screen, font, cell, x + width / 2, y, color, center=True)


def _verdict(mine, theirs):
    """Green if this rating is the better of the two, red if the worse."""
    if float(mine) > float(theirs):
        return BETTER
    if float(mine) < float(theirs):
        return WORSE
    return WHITE


def _already_out(roster, option):
    """Whether this row is describing something that is on the ice now."""
    kind, thing = option
    return thing.on_ice if kind == 'unit' else roster.is_on_ice(thing)


def _change_size(rows, room, span, lines):
    """A font size for the change screen that fits it both ways.

    Wide rows are shrunk by width as everything else is; a long enough
    squad then has to be shrunk again by height, since a window is only so
    tall and this is the screen that fills it.
    """
    size = fit_size(CHANGE_FONT, rows, room, CHANGE_MIN_FONT)
    # Binary-search the height constraint rather than stepping down one by one.
    lo, hi = CHANGE_MIN_FONT, size
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if get_font(mid).get_height() * lines <= span:
            lo = mid
        else:
            hi = mid - 1
    return lo


# --- separate stats window -------------------------------------------------
# A resizable second window showing live per-player stats.  T opens/closes it.

_SW_BG       = ( 28,  32,  42)   # dark navy background
_SW_HDR      = ( 50,  56,  72)   # section heading row tint
_SW_USER_ROW = ( 28,  40,  70)   # bench user-team player rows
_SW_AI_ROW   = ( 60,  28,  28)   # bench AI-team player rows
_SW_USER_ON  = ( 55,  90, 160)   # on-ice user player (highlighted)
_SW_AI_ON    = (140,  52,  52)   # on-ice AI player (highlighted)
_SW_TOTAL    = ( 44,  48,  60)   # totals row tint


def _on_ice_ids(roster):
    """Return set of id() for every player currently on the ice."""
    ids = {id(p) for p in roster.on_ice.values() if p is not None}
    if roster.goalie is not None:
        ids.add(id(roster.goalie))
    return ids

# Same columns as the in-game panel, with an extra SOG% (shot efficiency)
# for skaters and kept SV for goalies.  The window adds team totals rows and
# a live score/time header that the full-screen panel does not have.
_STATS_WIN_COLS = (
    # (header, getter(profile, stat), right_align)
    ('POS',  lambda p, s: p.label,                                        False),
    ('#',    lambda p, s: f"#{p.number}",                                 True),
    ('Name', lambda p, s: p.name[:14],                                    False),
    ('TOI',  lambda p, s: _fmt_toi(s.toi),                               True),
    ('G',    lambda p, s: str(s.goals),                                   True),
    ('A',    lambda p, s: str(s.assists),                                 True),
    ('PTS',  lambda p, s: str(s.points),                                  True),
    ('+/-',  lambda p, s: (f"{s.plus_minus:+d}" if s.plus_minus else "0"), True),
    ('SOG',  lambda p, s: str(s.shots),                                   True),
    ('SV',   lambda p, s: str(s.saves),                                   True),
)


class StatsWindow:
    """Separate resizable pygame.Window that shows live per-player stats."""

    DEFAULT_W  = 740
    DEFAULT_H  = 500
    MIN_FONT   = 8
    IDEAL_FONT = 20

    def __init__(self):
        self._win = _SDLWindow(
            "Stats",
            size=(self.DEFAULT_W, self.DEFAULT_H),
            resizable=True,
        )
        self._renderer = _SDLRenderer(self._win)
        self._surf = None   # CPU surface, recreated only on resize
        self.alive = True

    # ------------------------------------------------------------------
    def handle_event(self, event):
        """Return True when this event belonged to this window."""
        if not self.alive:
            return False
        if event.type == pygame.WINDOWCLOSE:
            win = getattr(event, 'window', None)
            if win is not None and win.id == self._win.id:
                self.close()
                return True
        return False

    def close(self):
        if self.alive:
            self._win.destroy()
            self.alive = False

    # ------------------------------------------------------------------
    def draw(self, match):
        if not self.alive:
            return
        try:
            w, h = self._win.size
            if self._surf is None or self._surf.get_size() != (w, h):
                self._surf = pygame.Surface((w, h))
            self._surf.fill(_SW_BG)
            self._draw_all(self._surf, w, h, match)
            tex = _SDLTexture.from_surface(self._renderer, self._surf)
            self._renderer.clear()
            self._renderer.blit(tex, pygame.Rect(0, 0, w, h))
            self._renderer.present()
        except pygame.error:
            self.alive = False

    # ------------------------------------------------------------------
    def _draw_all(self, surf, w, h, match):
        margin = max(6, w // 80)

        # Score / time header
        hdr_font = get_font(max(self.MIN_FONT, h // 14))
        limit = match.settings.time_limit * 60
        if limit > 0:
            remaining = max(0, limit - match._play_time)
            t = int(remaining)
            time_str = f"{t // 60}:{t % 60:02d}"
        else:
            t = int(match._play_time)
            time_str = f"{t // 60}:{t % 60:02d}"
        hdr_text = f"{match.user_score}  -  {match.ai_score}     {time_str}"
        hdr_surf = hdr_font.render(hdr_text, True, ORANGE)
        surf.blit(hdr_surf, (w // 2 - hdr_surf.get_width() // 2, margin))
        y = margin + hdr_surf.get_height() + margin

        user_rows, ai_rows = match.game_stats.by_team(
            match.rosters['user'], match.rosters['ai'])
        all_rows = user_rows + ai_rows

        if not all_rows:
            msg = get_font(max(self.MIN_FONT, h // 20)).render(
                "No stats yet", True, DIM)
            surf.blit(msg, (w // 2 - msg.get_width() // 2, h // 2))
            return

        user_on_ice = _on_ice_ids(match.rosters['user'])
        ai_on_ice   = _on_ice_ids(match.rosters['ai'])

        team_user = "BLUE TEAM" if match.spectator else "YOUR TEAM"
        team_ai   = "RED TEAM"  if match.spectator else "OPPONENT"

        avail_h = h - y - margin
        col_sep = margin * 2

        # --- try two-column layout -------------------------------------------
        # Each team gets half the width; rows needed = 1 heading + 1 col-hdr +
        # max(user, ai) players + 1 totals row
        half_w = (w - 2 * margin - col_sep) // 2
        max_rows_2col = max(len(user_rows), len(ai_rows), 1)
        lines_2col = 1 + 1 + max_rows_2col + 1
        step_h2 = avail_h / max(lines_2col, 1)
        size2 = max(self.MIN_FONT, min(self.IDEAL_FONT, int(step_h2 * 0.80)))
        while size2 > self.MIN_FONT:
            font2 = get_font(size2)
            ws2, gap2 = self._col_widths(font2, all_rows)
            if sum(ws2) + gap2 * (len(ws2) - 1) <= half_w:
                break
            size2 -= 1
        font2 = get_font(size2)
        ws2, gap2 = self._col_widths(font2, all_rows)
        table_w2 = sum(ws2) + gap2 * (len(ws2) - 1)

        if table_w2 <= half_w:
            line_h2 = max(step_h2, font2.get_height() + 2)
            x_ai = margin + half_w + col_sep
            self._draw_section(surf, font2, y, margin, half_w,
                               line_h2, ws2, gap2,
                               team_user, user_rows,
                               _SW_USER_ROW, _SW_USER_ON, user_on_ice)
            self._draw_section(surf, font2, y, x_ai, half_w,
                               line_h2, ws2, gap2,
                               team_ai, ai_rows,
                               _SW_AI_ROW, _SW_AI_ON, ai_on_ice)
            return

        # --- single-column fallback ------------------------------------------
        total_rows = 2 + 2 + len(all_rows) + 2
        step_h = avail_h / max(total_rows, 1)
        size = max(self.MIN_FONT, min(self.IDEAL_FONT, int(step_h * 0.80)))
        room = w - 2 * margin
        while size > self.MIN_FONT:
            font = get_font(size)
            ws, gap = self._col_widths(font, all_rows)
            if sum(ws) + gap * (len(ws) - 1) <= room:
                break
            size -= 1
        font = get_font(size)
        ws, gap = self._col_widths(font, all_rows)
        line_h = max(step_h, font.get_height() + 2)
        y = self._draw_section(surf, font, y, margin, room,
                               line_h, ws, gap,
                               team_user, user_rows,
                               _SW_USER_ROW, _SW_USER_ON, user_on_ice)
        self._draw_section(surf, font, y, margin, room,
                           line_h, ws, gap,
                           team_ai, ai_rows,
                           _SW_AI_ROW, _SW_AI_ON, ai_on_ice)

    def _col_widths(self, font, all_rows):
        gap = max(4, font.size("  ")[0])
        totals = self._totals(all_rows)
        ws = []
        for i, (hdr, getter, _) in enumerate(_STATS_WIN_COLS):
            cells = [hdr, totals[i]] + [getter(p, s) for p, s in all_rows]
            ws.append(max(font.size(c)[0] for c in cells))
        return ws, gap

    def _draw_section(self, surf, font, y, sec_x, sec_w,
                      line_h, ws, gap,
                      heading, rows, row_tint, on_tint, on_ice_ids):
        # Section heading bar (only covers this section's column)
        pygame.draw.rect(surf, _SW_HDR, (sec_x, int(y), sec_w, int(line_h)))
        h_surf = font.render(heading, True, ORANGE)
        surf.blit(h_surf, (sec_x + 4, int(y + (line_h - h_surf.get_height()) / 2)))
        y += line_h

        if not rows:
            nb = font.render("nobody", True, DIM)
            surf.blit(nb, (sec_x + 4, int(y)))
            return y + line_h * 2

        # Column-header row
        hdrs = [hdr for hdr, _, _ in _STATS_WIN_COLS]
        self._draw_row(surf, font, sec_x, y, ws, gap, hdrs, DIM)
        y += line_h

        # Player rows
        for profile, stat in rows:
            on_ice = id(profile) in on_ice_ids
            tint = on_tint if on_ice else row_tint
            text_col = WHITE if on_ice else DIM
            pygame.draw.rect(surf, tint, (sec_x, int(y), sec_w, int(line_h) - 1))
            cells = [getter(profile, stat) for _, getter, _ in _STATS_WIN_COLS]
            self._draw_row(surf, font, sec_x, y, ws, gap, cells, text_col)
            y += line_h

        # Totals row
        pygame.draw.rect(surf, _SW_TOTAL, (sec_x, int(y), sec_w, int(line_h) - 1))
        self._draw_row(surf, font, sec_x, y, ws, gap, self._totals(rows), ORANGE)
        y += line_h

        return y + 4   # small gap between sections

    def _draw_row(self, surf, font, x, y, ws, gap, cells, color):
        cx = x
        for (_, _, right), cw, cell in zip(_STATS_WIN_COLS, ws, cells):
            cs = font.render(cell, True, color)
            draw_x = cx + cw - cs.get_width() if right else cx
            surf.blit(cs, (int(draw_x), int(y + 1)))
            cx += cw + gap

    @staticmethod
    def _totals(rows):
        total_toi = sum(s.toi    for _, s in rows)
        total_g   = sum(s.goals  for _, s in rows)
        total_a   = sum(s.assists for _, s in rows)
        total_pts = sum(s.points for _, s in rows)
        total_sog = sum(s.shots  for _, s in rows)
        total_sv  = sum(s.saves  for _, s in rows)
        return ['', '', 'TOTALS',
                _fmt_toi(total_toi),
                str(total_g), str(total_a), str(total_pts),
                '',                      # +/- is not meaningful as a sum
                str(total_sog), str(total_sv)]


# --- stats panel -----------------------------------------------------------
STATS_FONT = 28
STATS_TITLE = 44
STATS_TOP = 0.13
STATS_BOTTOM = 0.91
STATS_MARGIN = 0.025
STATS_ROW = 1.25
STATS_MIN_FONT = 9

# Each column: (header, cell-getter, right-align?)
_STAT_COLS = (
    ('POS',  lambda p, s: p.label,                                        False),
    ('#',    lambda p, s: f"#{p.number}",                                 True),
    ('Name', lambda p, s: p.name[:12],                                    False),
    ('TOI',  lambda p, s: _fmt_toi(s.toi),                               True),
    ('G',    lambda p, s: str(s.goals),                                   True),
    ('A',    lambda p, s: str(s.assists),                                 True),
    ('PTS',  lambda p, s: str(s.points),                                  True),
    ('+/-',  lambda p, s: (f"{s.plus_minus:+d}" if s.plus_minus else "0"), True),
    ('SOG',  lambda p, s: str(s.shots),                                   True),
    ('SV',   lambda p, s: str(s.saves),                                   True),
)


def _fmt_toi(seconds):
    m = int(seconds) // 60
    s = int(seconds) % 60
    return f"{m}:{s:02d}"


def _col_layout(font, all_rows):
    """Pixel width for each column and the inter-column gap."""
    gap = font.size("  ")[0]
    widths = []
    for hdr, getter, _ in _STAT_COLS:
        cells = [hdr] + ([getter(p, s) for p, s in all_rows] if all_rows else [])
        widths.append(max(font.size(c)[0] for c in cells))
    return widths, gap


def _draw_col_headers(screen, font, widths, gap, left, y):
    x = left
    for (hdr, _, right), w in zip(_STAT_COLS, widths):
        tx = x + w - font.size(hdr)[0] if right else x
        draw_at(screen, font, hdr, tx, y, DIM)
        x += w + gap


def _draw_stat_row(screen, font, widths, gap, left, y, profile, stat, color=WHITE):
    x = left
    for (_, getter, right), w in zip(_STAT_COLS, widths):
        cell = getter(profile, stat)
        tx = x + w - font.size(cell)[0] if right else x
        draw_at(screen, font, cell, tx, y, color)
        x += w + gap


def _draw_stats_panel(screen, match):
    draw_block(screen, [(STATS_TITLE, "PLAYER STATS", ORANGE)], center=0.06)

    user_rows, ai_rows = match.game_stats.by_team(
        match.rosters['user'], match.rosters['ai'])
    all_rows = user_rows + ai_rows

    if not all_rows:
        draw_centered(screen, 30, "No stats recorded yet",
                      SCREEN_HEIGHT * 0.5, WHITE)
        draw_block(screen, [(STATS_FONT, "ESC or T to close", WHITE)],
                   center=0.95)
        return

    left = SCREEN_WIDTH * STATS_MARGIN
    room = SCREEN_WIDTH * (1 - 2 * STATS_MARGIN)
    span = SCREEN_HEIGHT * (STATS_BOTTOM - STATS_TOP)
    # 2 section headings + 2 column-header rows + player rows
    total_lines = 2 + 2 + len(all_rows)

    # Binary-search for the largest font where the table fits both dimensions.
    lo, hi = STATS_MIN_FONT, STATS_FONT
    while lo < hi:
        mid = (lo + hi + 1) // 2
        font = get_font(mid)
        widths, gap = _col_layout(font, all_rows)
        table_w = sum(widths) + gap * (len(widths) - 1)
        if table_w <= room and font.get_height() * total_lines <= span:
            lo = mid
        else:
            hi = mid - 1
    font = get_font(lo)
    widths, gap = _col_layout(font, all_rows)

    step = min(font.get_height() * STATS_ROW, span / max(total_lines, 1))
    y = SCREEN_HEIGHT * STATS_TOP
    team_user = "BLUE TEAM" if match.spectator else "YOUR TEAM"
    team_ai   = "RED TEAM"  if match.spectator else "OPPONENT"

    draw_at(screen, font, team_user, left, y, ORANGE)
    y += step
    if user_rows:
        _draw_col_headers(screen, font, widths, gap, left, y)
        y += step
        for profile, stat in user_rows:
            _draw_stat_row(screen, font, widths, gap, left, y, profile, stat)
            y += step
    else:
        draw_at(screen, font, "nobody", left, y, DIM)
        y += step * 2

    draw_at(screen, font, team_ai, left, y, ORANGE)
    y += step
    if ai_rows:
        _draw_col_headers(screen, font, widths, gap, left, y)
        y += step
        for profile, stat in ai_rows:
            _draw_stat_row(screen, font, widths, gap, left, y, profile, stat)
            y += step
    else:
        draw_at(screen, font, "nobody", left, y, DIM)

    draw_block(screen, [(STATS_FONT, "ESC or T to close", WHITE)], center=0.96)


def show_stats_panel(screen, match):
    """Full-screen stats table. Returns False if the window was closed."""
    while True:
        for event in hydra.events():
            if event.type == pygame.QUIT:
                return False
            if event.type == pygame.KEYDOWN:
                if event.key in (pygame.K_ESCAPE, pygame.K_t,
                                 pygame.K_RETURN, pygame.K_KP_ENTER):
                    return True
        screen.fill(DARK_GRAY)
        _draw_stats_panel(screen, match)
        pygame.display.flip()


# --- event log panel -------------------------------------------------------
_EV_KINDS = {
    'shot':     ('SHOT',  ORANGE),
    'pass':     ('PASS',  WHITE),
    'turnover': ('TURN',  RED),
    'blocked':  ('BLCK',  BLUE),
    'save':     ('SAVE',  BLUE),
    'goal':     ('GOAL',  ORANGE),
}
_EV_FONT   = 20
_EV_TITLE  = 44
_EV_TOP    = 0.13
_EV_BOTTOM = 0.92
_EV_MARGIN = 0.025
_EV_ROW    = 1.3


def _ev_line(ev):
    """One line of text describing a game event."""
    t = int(ev.clock)
    clock = f"{t // 60}:{t % 60:02d}"
    label, _ = _EV_KINDS.get(ev.kind, (ev.kind[:4].upper(), WHITE))
    team = "BLU" if ev.team == 'user' else "RED"
    actor = f"#{ev.actor.number} {ev.actor.name[:11]}" if ev.actor else "---"
    pos = f"({ev.ax},{ev.ay})"
    line = f"{clock}  {label:<4}  {team}  {actor:<14} {pos:<12}"
    if ev.receiver is not None:
        recv = f"#{ev.receiver.number} {ev.receiver.name[:11]}"
        rpos = f"({ev.rx},{ev.ry})"
        line += f"→  {recv:<14} {rpos}"
    return line


def show_event_log(screen, match):
    """Scrollable, selectable event log. Returns False if the window was closed."""
    events = list(reversed(match.event_log.events))   # newest first
    cursor = 0   # highlighted row (index into events)
    scroll = 0   # first visible row

    while True:
        for ev in hydra.events():
            if ev.type == pygame.QUIT:
                return False
            if ev.type != pygame.KEYDOWN:
                continue
            if ev.key in (pygame.K_ESCAPE, pygame.K_e):
                return True
            if ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER) and events:
                result = show_event_snapshot(screen, match, events, cursor)
                if result is False:
                    return False
                cursor = result
            if ev.key == pygame.K_UP:
                cursor = max(0, cursor - 1)
            elif ev.key == pygame.K_DOWN:
                cursor = min(max(0, len(events) - 1), cursor + 1)
            elif ev.key == pygame.K_PAGEUP:
                cursor = max(0, cursor - 10)
            elif ev.key == pygame.K_PAGEDOWN:
                cursor = min(max(0, len(events) - 1), cursor + 10)

        screen.fill(DARK_GRAY)
        draw_block(screen, [(_EV_TITLE, "EVENT LOG", ORANGE)], center=0.06)

        if not events:
            draw_centered(screen, 30, "No events recorded yet",
                          SCREEN_HEIGHT * 0.5, WHITE)
        else:
            font = get_font(_EV_FONT)
            step = font.get_height() * _EV_ROW
            left = SCREEN_WIDTH * _EV_MARGIN
            top = SCREEN_HEIGHT * _EV_TOP
            bottom = SCREEN_HEIGHT * _EV_BOTTOM
            visible = max(1, int((bottom - top) / step))

            # Keep cursor in the viewport.
            if cursor < scroll:
                scroll = cursor
            elif cursor >= scroll + visible:
                scroll = cursor - visible + 1

            y = top
            for idx, game_ev in enumerate(events[scroll:scroll + visible]):
                row_idx = scroll + idx
                _, base_color = _EV_KINDS.get(game_ev.kind, (None, WHITE))
                selected = row_idx == cursor
                color = ORANGE if selected else base_color
                prefix = '>' if selected else ' '
                draw_at(screen, font, prefix + _ev_line(game_ev), left, y, color)
                y += step

            total = len(events)
            shown_to = min(scroll + visible, total)
            draw_centered(screen, 20,
                          f"showing {scroll + 1}–{shown_to} of {total}",
                          bottom + (SCREEN_HEIGHT - bottom) * 0.3, DIM)

        draw_block(screen, [(_EV_FONT,
                             "UP/DOWN/PgUp/PgDn  ENTER view on ice  ESC or E close",
                             WHITE)], center=0.97)
        pygame.display.flip()


# --- event snapshot (positions on the rink) --------------------------------

def _draw_arrow(screen, color, x1, y1, x2, y2, width=3, head=14):
    """Solid arrow from (x1,y1) to (x2,y2) with a filled triangle head."""
    pygame.draw.line(screen, color, (int(x1), int(y1)), (int(x2), int(y2)), width)
    angle = math.atan2(y2 - y1, x2 - x1)
    tip = (int(x2), int(y2))
    left_pt = (int(x2 - head * math.cos(angle - math.pi / 6)),
               int(y2 - head * math.sin(angle - math.pi / 6)))
    right_pt = (int(x2 - head * math.cos(angle + math.pi / 6)),
                int(y2 - head * math.sin(angle + math.pi / 6)))
    pygame.draw.polygon(screen, color, [tip, left_pt, right_pt])


def _draw_arrow_on(surf, color, x1, y1, x2, y2, width=3, head=14):
    """Arrow on any Surface; color may include an alpha component."""
    if math.hypot(x2 - x1, y2 - y1) < 2:
        return
    pygame.draw.line(surf, color, (int(x1), int(y1)), (int(x2), int(y2)), width)
    angle = math.atan2(y2 - y1, x2 - x1)
    tip = (int(x2), int(y2))
    left_pt = (int(x2 - head * math.cos(angle - math.pi / 6)),
               int(y2 - head * math.sin(angle - math.pi / 6)))
    right_pt = (int(x2 - head * math.cos(angle + math.pi / 6)),
                int(y2 - head * math.sin(angle + math.pi / 6)))
    pygame.draw.polygon(surf, color, [tip, left_pt, right_pt])


_ARROW_SURF = None
_FIELD_SURF = None

# Colour palette for the field overlay.
_COL_ATTRACT = (80,  220, 100)   # green  – pull toward
_COL_REPEL   = (220,  80,  80)   # red    – push away
_COL_NET     = (255, 200,   0)   # gold   – resultant vector
_COL_TARGET  = (80,  200, 255)   # cyan   – slot destination

# How many pixels a force of magnitude 1.0 becomes on screen.
# Keep this proportional to SCALE so it looks right at any resolution.
_FORCE_ARROW_SCALE = SCALE * 18


def draw_field_overlay(screen, match, field_player):
    """Potential-field visualisation for one selected AI skater.

    For every force source (target slot, each team-mate, each opponent, puck):
      - A translucent ring shows the bubble radius at the source position.
        Green = attraction, red = repulsion.  Bright when the player is inside
        the bubble (force is active), dim when outside.
      - A thin arrow from the player shows the direction and relative magnitude
        of that one contribution.
    A thick gold arrow shows the net move_direction result.
    A small label names the selected player and their current role.
    """
    global _FIELD_SURF
    if _FIELD_SURF is None:
        _FIELD_SURF = pygame.Surface((SCREEN_WIDTH, SCREEN_HEIGHT), pygame.SRCALPHA)
    _FIELD_SURF.fill((0, 0, 0, 0))

    all_directives = {**match.user_brain.directives, **match.ai_brain.directives}
    directive = all_directives.get(field_player)
    if directive is None:
        return

    if field_player in match.ai_players:
        teammates, opponents = match.ai_players, match.user_side
    else:
        teammates, opponents = match.user_side, match.ai_players

    sources = _fields.field_debug(
        field_player, directive.target, match.puck, teammates, opponents, directive.role)

    px, py = field_player.x, field_player.y

    # --- bubble rings at each source ---
    for src in sources:
        if src.bubble <= 0:
            continue
        dist = math.hypot(src.sx - px, src.sy - py)
        inside = dist < src.bubble
        alpha  = 160 if inside else 45
        col    = _COL_ATTRACT if src.kind == 'attract' else _COL_REPEL
        pygame.draw.circle(_FIELD_SURF, (*col, alpha),
                           (int(src.sx), int(src.sy)), max(2, int(src.bubble)), 1)

    screen.blit(_FIELD_SURF, (0, 0))

    # --- target-slot cross-hair ---
    tx, ty = directive.target
    r = max(3, int(SCALE * 3))
    pygame.draw.line(screen, _COL_TARGET,
                     (int(tx) - r, int(ty)), (int(tx) + r, int(ty)), 1)
    pygame.draw.line(screen, _COL_TARGET,
                     (int(tx), int(ty) - r), (int(tx), int(ty) + r), 1)

    # --- per-source component arrows from player ---
    for src in sources:
        mag = math.hypot(src.fdx, src.fdy)
        if mag < 1e-6:
            continue
        length = mag * _FORCE_ARROW_SCALE
        ex = px + src.fdx / mag * length
        ey = py + src.fdy / mag * length
        col = _COL_TARGET if src.label == 'target' else (
              _COL_ATTRACT if src.kind == 'attract' else _COL_REPEL)
        _draw_arrow(screen, col, px, py, ex, ey, width=1, head=max(3, int(SCALE * 3)))

    # --- net direction arrow (thick gold) ---
    ndx, ndy = _fields.move_direction(
        field_player, directive.target, match.puck, teammates, opponents, directive.role)
    if abs(ndx) > 1e-6 or abs(ndy) > 1e-6:
        net_len = SCALE * 28
        _draw_arrow(screen, _COL_NET,
                    px, py, px + ndx * net_len, py + ndy * net_len,
                    width=2, head=max(5, int(SCALE * 5)))

    # --- selection ring around player ---
    pygame.draw.circle(screen, _COL_NET,
                       (int(px), int(py)), field_player.radius + 4, 2)

    # --- label: slot + role ---
    font = get_font(max(10, int(SCALE * 9)))
    label = f"{field_player.slot}  [{directive.role}]"
    surf  = font.render(label, True, _COL_NET)
    ly    = int(py) - field_player.radius - surf.get_height() - 2
    screen.blit(surf, (int(px) - surf.get_width() // 2, ly))

    # --- legend (bottom-right corner) ---
    lfont  = get_font(max(9, int(SCALE * 8)))
    margin = int(SCALE * 6)
    items  = [(_COL_TARGET, "target slot"),
              (_COL_ATTRACT, "attraction"),
              (_COL_REPEL,   "repulsion"),
              (_COL_NET,     "net direction")]
    lh = lfont.get_height() + 2
    ly = SCREEN_HEIGHT - margin - lh * len(items)
    for col, text in items:
        s = lfont.render(f"■ {text}", True, col)
        screen.blit(s, (SCREEN_WIDTH - s.get_width() - margin, ly))
        ly += lh


def draw_intent_arrows(screen, match):
    """Transparent overlay: movement targets and puck-action aims for every AI skater.

    Dim team-coloured arrows show where each skater is skating; a bright arrow
    on the chaser shows where it intends to put the puck (orange = shoot,
    cyan = pass, light grey = carry or dump).
    """
    global _ARROW_SURF
    if _ARROW_SURF is None:
        _ARROW_SURF = pygame.Surface((SCREEN_WIDTH, SCREEN_HEIGHT), pygame.SRCALPHA)
    _ARROW_SURF.fill((0, 0, 0, 0))

    all_directives = {**match.user_brain.directives, **match.ai_brain.directives}
    for player, directive in all_directives.items():
        move_color = (80, 110, 230, 150) if player.team == 'user' else (230, 80, 80, 150)
        tx, ty = directive.target
        _draw_arrow_on(_ARROW_SURF, move_color,
                       player.x, player.y, tx, ty, width=2, head=10)

        if directive.aim is not None:
            ax, ay = directive.aim
            if directive.action == 'shoot':
                aim_color = (*ORANGE, 230)
            elif directive.action == 'pass':
                aim_color = (80, 220, 255, 230)
            else:
                aim_color = (210, 210, 210, 180)
            _draw_arrow_on(_ARROW_SURF, aim_color,
                           player.x, player.y, ax, ay, width=3, head=14)

    screen.blit(_ARROW_SURF, (0, 0))


_ORDER_COLOR_USER = (100, 180, 255)
_ORDER_COLOR_AI   = (255, 140,  80)
_ORDER_DEST_R = 8


def _pick_ai_player(skaters, mx, my, threshold):
    """Nearest AI-controlled skater within ``threshold`` pixels, or None."""
    best, best_d = None, threshold
    for s in skaters:
        if not s.ai_controlled:
            continue
        d = math.hypot(s.x - mx, s.y - my)
        if d < best_d:
            best, best_d = s, d
    return best


def draw_order_overlay(screen, match, selected):
    """Order queues + selection ring drawn during freeze.

    Each ordered player shows: a line from their position to the first
    destination, further chained destinations, and a short arrow from every
    destination that has a shoot aim.
    """
    for player in match.skaters:
        if not player.ai_controlled or not player.order_queue:
            continue
        color = _ORDER_COLOR_USER if player.team == 'user' else _ORDER_COLOR_AI
        px, py = player.x, player.y
        for order in player.order_queue:
            mx, my = order.move_to if order.move_to is not None else (px, py)
            if order.move_to is not None:
                pygame.draw.line(screen, color,
                                 (int(px), int(py)), (int(mx), int(my)), 2)
            pygame.draw.circle(screen, color, (int(mx), int(my)), _ORDER_DEST_R, 2)
            if order.shoot_aim is not None:
                ax, ay = order.shoot_aim
                dist = math.hypot(ax - mx, ay - my)
                if dist > 1:
                    cap = min(dist, 70)
                    ex = mx + (ax - mx) / dist * cap
                    ey = my + (ay - my) / dist * cap
                    _draw_arrow(screen, ORANGE, mx, my, ex, ey, width=2, head=10)
            px, py = mx, my

    if selected is not None:
        pygame.draw.circle(screen, ORANGE,
                           (int(selected.x), int(selected.y)),
                           selected.radius + 6, 3)

    draw_centered(screen, 18,
                  "ORDERS: left-click=select/move  right-click=set shot aim"
                  "  Shift+left=queue  X=clear",
                  SCREEN_HEIGHT * 0.95, WHITE)


def _draw_snapshot_marker(screen, x, y, radius, circle_color, number, label,
                           label_above=True):
    """Filled circle with jersey number and a name tag above or below."""
    ix, iy = int(x), int(y)
    pygame.draw.circle(screen, circle_color, (ix, iy), radius)
    pygame.draw.circle(screen, WHITE, (ix, iy), radius, 2)   # thin outline

    num_font = get_font(max(10, radius - 2))
    num_surf = num_font.render(str(number), True, WHITE)
    screen.blit(num_surf, (ix - num_surf.get_width() // 2,
                           iy - num_surf.get_height() // 2))

    tag_font = get_font(16)
    tag_surf = tag_font.render(label, True, WHITE)
    tw, th = tag_surf.get_size()
    pad = 3
    tx = ix - tw // 2
    ty = (iy - radius - th - pad * 2 - 4) if label_above else (iy + radius + 4)
    pygame.draw.rect(screen, DARK_GRAY, (tx - pad, ty - pad, tw + pad * 2, th + pad * 2))
    screen.blit(tag_surf, (tx, ty))


def _draw_event_snapshot(screen, match, ev):
    """Render the rink with every player's position at the moment of the event."""
    draw_rink(screen)

    puck_r = match.settings.puck_radius
    player_r = match.settings.player_radius

    actor_color = BLUE if ev.team == 'user' else RED
    recv_color  = (RED if ev.team == 'user' else BLUE) \
                  if ev.kind in ('turnover', 'blocked') else actor_color

    actor_id = id(ev.actor) if ev.actor else None
    recv_id  = id(ev.receiver) if ev.receiver else None

    # Background players (everyone not directly involved in this event).
    num_font = get_font(max(10, player_r - 2))
    for profile, team, x, y in ev.positions:
        pid = id(profile)
        if pid == actor_id or pid == recv_id:
            continue
        color = BLUE if team == 'user' else RED
        ix, iy = int(x), int(y)
        pygame.draw.circle(screen, color, (ix, iy), player_r)
        num_surf = num_font.render(str(profile.number), True, WHITE)
        screen.blit(num_surf, (ix - num_surf.get_width() // 2,
                               iy - num_surf.get_height() // 2))

    # Arrow behind the highlighted markers.
    if ev.receiver is not None:
        _draw_arrow(screen, ORANGE, ev.ax, ev.ay, ev.rx, ev.ry)
    elif ev.kind == 'shot':
        gx, gy = AI_GOAL_POS if ev.team == 'user' else USER_GOAL_POS
        dist = math.hypot(gx - ev.ax, gy - ev.ay)
        if dist > 0:
            arrow_len = min(220, dist)
            _draw_arrow(screen, ORANGE,
                        ev.ax, ev.ay,
                        ev.ax + (gx - ev.ax) / dist * arrow_len,
                        ev.ay + (gy - ev.ay) / dist * arrow_len)

    # Puck.
    if math.hypot(ev.puck_x - ev.ax, ev.puck_y - ev.ay) > player_r:
        pygame.draw.circle(screen, BLACK, (ev.puck_x, ev.puck_y), puck_r)

    # Highlighted markers for the directly involved players.
    if ev.receiver is not None and ev.rx is not None:
        _draw_snapshot_marker(screen, ev.rx, ev.ry, player_r, recv_color,
                               ev.receiver.number, ev.receiver.name,
                               label_above=False)
    if ev.actor is not None:
        _draw_snapshot_marker(screen, ev.ax, ev.ay, player_r, actor_color,
                               ev.actor.number, ev.actor.name,
                               label_above=True)

    # Info bar (hint text is drawn by the caller on top of this).
    info_font = get_font(20)
    info_surf = info_font.render(_ev_line(ev), True, ORANGE)
    bar_h = info_surf.get_height() + 14
    pygame.draw.rect(screen, DARK_GRAY, (0, SCREEN_HEIGHT - bar_h, SCREEN_WIDTH, bar_h))
    screen.blit(info_surf, (8, SCREEN_HEIGHT - bar_h + 7))


def show_event_snapshot(screen, match, events, start):
    """Display one event's rink snapshot with LEFT/RIGHT navigation.

    Returns the index the user was on when they left, or False if the window
    was closed. The caller uses the returned index to keep the log cursor in sync.
    """
    idx = start
    while True:
        for ui_ev in hydra.events():
            if ui_ev.type == pygame.QUIT:
                return False
            if ui_ev.type == pygame.KEYDOWN:
                if ui_ev.key in (pygame.K_ESCAPE, pygame.K_RETURN,
                                 pygame.K_KP_ENTER, pygame.K_e):
                    return idx
                if ui_ev.key in (pygame.K_LEFT, pygame.K_UP):
                    idx = max(0, idx - 1)
                elif ui_ev.key in (pygame.K_RIGHT, pygame.K_DOWN):
                    idx = min(len(events) - 1, idx + 1)
        _draw_event_snapshot(screen, match, events[idx])
        # Navigation hint replaces "ESC / ENTER  back to log"
        info_font = get_font(20)
        hint = f"◄ ► navigate ({idx + 1}/{len(events)})   ESC / ENTER  back"
        hint_surf = info_font.render(hint, True, WHITE)
        bar_h = hint_surf.get_height() + 14
        screen.blit(hint_surf, (SCREEN_WIDTH - hint_surf.get_width() - 8,
                                SCREEN_HEIGHT - bar_h + 7))
        pygame.display.flip()


def _game_over_highlights(match):
    """Up to three standout-player lines shown on the game-over screen."""
    user_rows, ai_rows = match.game_stats.by_team(
        match.rosters['user'], match.rosters['ai'])
    if not user_rows and not ai_rows:
        return []
    user_ids = {id(p) for p, _ in user_rows}
    tagged = [(p, s, 'BLU' if id(p) in user_ids else 'RED')
              for p, s in user_rows + ai_rows]
    lines = []

    scorer_p = None
    scorers = [t for t in tagged if t[1].points > 0]
    if scorers:
        p, s, team = max(scorers, key=lambda t: (t[1].points, t[1].goals))
        lines.append(f"Top scorer  {team} #{p.number} {p.name}  "
                     f"{s.goals}G {s.assists}A")
        scorer_p = p

    goalies = [t for t in tagged if t[1].saves > 0]
    if goalies:
        p, s, team = max(goalies, key=lambda t: t[1].saves)
        lines.append(f"Best goalie  {team} #{p.number} {p.name}  {s.saves} SV")

    shooters = [t for t in tagged if t[1].shots > 0]
    if shooters:
        p, s, team = max(shooters, key=lambda t: t[1].shots)
        if p is not scorer_p:
            lines.append(f"Most shots  {team} #{p.number} {p.name}  {s.shots} SOG")

    return lines[:3]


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
    draw_block(screen, [
        (40, "P resume - C lines - V arrows - G field - S settings - T stats window - E log - M menu", ORANGE),
    ], center=0.82)


def draw_game_over_overlay(screen, match):
    draw_overlay(screen, 215)
    if match.user_score == match.ai_score:
        winner = "DRAW"
    elif match.spectator:
        winner = "BLUE WINS" if match.user_score > match.ai_score else "RED WINS"
    else:
        winner = "YOU WIN" if match.user_score > match.ai_score else "AI WINS"
    draw_block(screen, [
        (110, winner, ORANGE),
        (45, f"Final score {match.user_score} - {match.ai_score}", ORANGE),
    ], center=0.28, gap=1.4)
    highlights = _game_over_highlights(match)
    if highlights:
        draw_block(screen, [(28, line, WHITE) for line in highlights],
                   center=0.55, gap=1.5)
    draw_block(screen, [(45, "ENTER for the menu - T stats window - E log - ESC to quit", ORANGE)],
               center=0.82)


class Playback:
    """How fast an observed match runs, and whether it is running at all.

    Speed is a multiplier on the real time the loop hands the simulation, not
    a change to any of the numbers in it: a half-speed game is the same game
    watched for twice as long, and a frozen one is simply handed no time.
    """

    def __init__(self):
        self.index = GAME_SPEEDS.index(DEFAULT_GAME_SPEED)
        self.frozen = False
        self.actual = None   # speed the machine is managing, smoothed
        self._ran = 0.0      # play run, and real time spent on it, since the
        self._over = 0.0     # last reading was taken

    @property
    def multiplier(self):
        """The speed set, whether or not play is frozen at the moment."""
        return GAME_SPEEDS[self.index]

    @property
    def speed(self):
        """Simulation seconds bought by a real second: none while frozen."""
        return 0.0 if self.frozen else self.multiplier

    @property
    def falling_behind(self):
        """True when the machine cannot run the game as fast as it is asked.

        The ladder goes far past what any machine can step through, which is
        the point: the speed is a request, and this is how the loop answers.
        """
        return self.actual is not None and self.actual < self.multiplier * 0.85

    @property
    def label(self):
        # Frozen still shows the speed, since it can be set before resuming.
        rate = f"{self.multiplier:g}x"
        if self.frozen:
            return f"PAUSED {rate}"
        if self.falling_behind:
            return f"{rate} (running {self.actual:.3g}x)"
        return rate

    @property
    def _window(self):
        """How much real time one reading is taken over.

        At least SPEED_SAMPLE, and always long enough that several steps are
        due in it: at a hundredth speed a step falls only every second and a
        half, and a window shorter than that would read a game running
        perfectly well as one running at nothing at all.
        """
        return max(SPEED_SAMPLE, 4 * FIXED_STEP / self.multiplier)

    def measure(self, ran, elapsed):
        """Take in ``ran`` seconds of play run in ``elapsed`` of real time.

        Readings are accumulated rather than taken frame by frame: most frames
        of a fast loop run no step at all, and one frame is no evidence.
        """
        if self.frozen or elapsed <= 0.0:
            return
        self._ran += ran
        self._over += elapsed
        if self._over < self._window:
            return
        rate = self._ran / self._over
        self.actual = (rate if self.actual is None else
                       self.actual + (rate - self.actual) * SPEED_READOUT_SMOOTHING)
        self._ran = self._over = 0.0

    def slower(self):
        self._set(self.index - 1)

    def faster(self):
        self._set(self.index + 1)

    def _set(self, index):
        index = max(0, min(len(GAME_SPEEDS) - 1, index))
        if index != self.index:
            # What the machine managed at the old speed says nothing about the
            # new one, so the readout starts again rather than carrying it.
            self.index = index
            self.actual = None
            self._ran = self._over = 0.0

    def toggle_freeze(self):
        """Freeze play, or let it go again from exactly where it stood."""
        self.frozen = not self.frozen


def advance(match, keys, owed):
    """Run whole fixed steps out of ``owed`` seconds.

    Returns ``(owed_remaining, steps_run, deadline_hit)``.

    One step per reference frame of simulation time owed. Stepping the
    simulation rather than stretching a single update by the frame time is
    what keeps the game running at the same speed whatever the frame rate is,
    and keeps every step small enough that the puck cannot tunnel through a
    player. The remainder is carried into the next frame, so none of the time
    the loop does run is lost or invented.

    What the loop cannot do is run more play than there is time to run it in.
    A frame gives the simulation ``MAX_FRAME_WORK`` of real time — the one
    place in this file that reads a real clock, because it is scheduling the
    loop rather than timing the game — and drops whatever is still owed when
    that runs out. A window drag, a breakpoint and a speed beyond the
    machine's reach are then all the same thing, handled the same way: the
    window keeps answering, and the match runs as fast as it can be run.
    """
    deadline = time.perf_counter() + MAX_FRAME_WORK
    steps = 0
    while owed >= FIXED_STEP:
        gameclock.tick(FIXED_STEP)
        match.update(keys, 1.0)
        owed -= FIXED_STEP
        steps += 1
        if time.perf_counter() >= deadline:
            return 0.0, steps, True
    return owed, steps, False


def game_loop(screen, settings, formation, spectator=False):
    """Play one match. Returns 'QUIT' or 'MENU'."""
    clock = pygame.time.Clock()
    match = Match(settings, formation, spectator)
    # Only the observer gets to run the clock: there is nobody on the ice to
    # play the game out of time with.
    playback = Playback()
    paused = False
    show_arrows = False
    show_field  = False   # G: potential-field visualisation mode
    field_player = None   # which player's field is being shown
    order_sel = None   # AI player currently selected for freeze ordering
    stats_win = None   # separate stats window; None when closed
    owed = 0.0  # simulation time the loop still has to run, in seconds

    # --- perf tracking ---
    _pt_frames   = 0       # render frames since last print
    _pt_sim_ms   = 0.0     # accumulated simulate wall time (ms)
    _pt_render_ms= 0.0     # accumulated render wall time (ms)
    _pt_frame_ms = 0.0     # accumulated total frame time (ms)
    _pt_steps    = 0       # total simulation steps
    _pt_drops    = 0       # frames where the deadline was hit
    _pt_next     = time.perf_counter() + 1.0   # when to print next

    while True:
        frame_time = clock.tick(RENDER_FPS_CAP) / 1000.0
        _pt_frame_ms += frame_time * 1000.0
        _pt_frames   += 1

        for event in hydra.events():
            if event.type == pygame.QUIT:
                if stats_win is not None:
                    stats_win.close()
                return 'QUIT'
            if stats_win is not None and stats_win.handle_event(event):
                continue

            # Freeze-mode order editor — mouse input only while frozen.
            if (event.type == pygame.MOUSEBUTTONDOWN
                    and playback.frozen and not paused and not match.finished):
                mx, my = event.pos
                threshold = match.settings.player_radius * 2.5
                if event.button == 1:   # left-click: select player or set move order
                    hit = _pick_ai_player(match.skaters, mx, my, threshold)
                    if hit is not None:
                        order_sel = hit
                    elif order_sel is not None:
                        order = PlayerOrder((mx, my))
                        if pygame.key.get_mods() & pygame.KMOD_SHIFT:
                            order_sel.order_queue.append(order)
                        else:
                            order_sel.order_queue = [order]
                elif event.button == 3:  # right-click: set shoot aim on last order
                    if order_sel is not None:
                        if order_sel.order_queue:
                            order_sel.order_queue[-1].shoot_aim = (mx, my)
                        else:
                            # No move order yet — shoot from current position.
                            order_sel.order_queue = [PlayerOrder(None, (mx, my))]
                elif event.button == 2:  # middle-click: clear this player's orders
                    if order_sel is not None:
                        order_sel.order_queue.clear()

            # Field-mode player selection: left-click picks the nearest AI skater.
            if (event.type == pygame.MOUSEBUTTONDOWN
                    and show_field and event.button == 1
                    and not (playback.frozen and not paused and not match.finished)):
                mx, my = event.pos
                candidates = match.skaters  # both sides are interesting
                if candidates:
                    nearest = min(candidates,
                                  key=lambda s: math.hypot(s.x - mx, s.y - my))
                    field_player = nearest

            if event.type != pygame.KEYDOWN:
                continue

            if match.finished:
                if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_m):
                    if stats_win is not None:
                        stats_win.close()
                    return 'MENU'
                if event.key in (pygame.K_ESCAPE, pygame.K_q):
                    if stats_win is not None:
                        stats_win.close()
                    return 'QUIT'
                if event.key == pygame.K_e:
                    if not show_event_log(screen, match):
                        return 'QUIT'
            elif event.key in (pygame.K_p, pygame.K_ESCAPE):
                paused = not paused
                if not paused:
                    match.restart_face_off()
            elif paused and event.key == pygame.K_m:
                if stats_win is not None:
                    stats_win.close()
                return 'MENU'
            elif paused and event.key == pygame.K_s:
                if not show_settings_menu(screen, settings):
                    return 'QUIT'
            elif paused and event.key == pygame.K_c:
                if not show_change_menu(screen, match):
                    return 'QUIT'
            elif paused and event.key == pygame.K_e:
                if not show_event_log(screen, match):
                    return 'QUIT'
            elif not paused and not match.finished and event.key == pygame.K_SPACE:
                playback.toggle_freeze()
            elif playback.frozen and not paused and event.key == pygame.K_x:
                if order_sel is not None:
                    order_sel.order_queue.clear()
            elif not paused and event.key == pygame.K_f:
                match.press_face_off()
            elif not match.finished and event.key == pygame.K_LEFT:
                playback.slower()
            elif not match.finished and event.key == pygame.K_RIGHT:
                playback.faster()

            if event.key == pygame.K_v:
                show_arrows = not show_arrows
            if event.key == pygame.K_g:
                show_field = not show_field
                if show_field and field_player is None and match.skaters:
                    # Auto-select first AI skater so the mode is immediately useful.
                    field_player = next(
                        (s for s in match.skaters if s.ai_controlled), match.skaters[0])
            if event.key == pygame.K_t:
                if stats_win is None or not stats_win.alive:
                    stats_win = StatsWindow()
                else:
                    stats_win.close()
                    stats_win = None

        if paused:
            owed = 0.0
        else:
            speed = 1.0 if playback is None else playback.speed
            ran = gameclock.now()
            _t0 = time.perf_counter()
            owed, _steps, _hit = advance(match, pygame.key.get_pressed(),
                                         owed + frame_time * speed)
            _pt_sim_ms += (time.perf_counter() - _t0) * 1000.0
            _pt_steps  += _steps
            if _hit:
                _pt_drops += 1
            if playback is not None:
                playback.measure(gameclock.now() - ran, frame_time)

        _t0 = time.perf_counter()
        match.draw(screen)
        if show_field and not match.finished and field_player is not None:
            draw_field_overlay(screen, match, field_player)
        if show_arrows and not match.finished:
            draw_intent_arrows(screen, match)
        if playback.frozen and not paused and not match.finished:
            draw_order_overlay(screen, match, order_sel)
        if match.finished:
            draw_game_over_overlay(screen, match)
        elif paused:
            draw_pause_overlay(screen, spectator)
        else:
            draw_playback(screen, playback)
        draw_fps(screen, clock.get_fps())
        pygame.display.flip()
        _pt_render_ms += (time.perf_counter() - _t0) * 1000.0
        if stats_win is not None:
            if stats_win.alive:
                stats_win.draw(match)
            else:
                stats_win = None

        now_t = time.perf_counter()
        if now_t >= _pt_next and _pt_frames > 0:
            fps_avg   = _pt_frames / max(now_t - (_pt_next - 1.0), 1e-9)
            frm_avg   = _pt_frame_ms / _pt_frames
            sim_avg   = _pt_sim_ms   / _pt_frames
            rnd_avg   = _pt_render_ms / _pt_frames
            idle_avg  = max(0.0, frm_avg - sim_avg - rnd_avg)
            spf       = (_pt_sim_ms / _pt_steps) if _pt_steps else 0.0
            drop_flag = f"  \033[31mDROP×{_pt_drops}\033[0m" if _pt_drops else ""
            print(
                f"[perf]  {fps_avg:4.0f} fps"
                f"  │  frame {frm_avg:5.1f}ms"
                f"  │  sim {sim_avg:5.1f}ms"
                f" ({_pt_steps}steps, {spf:.2f}ms/step)"
                f"  │  render {rnd_avg:4.1f}ms"
                f"  │  idle {idle_avg:4.1f}ms"
                + drop_flag
            )
            _pt_frames = _pt_steps = _pt_drops = 0
            _pt_sim_ms = _pt_render_ms = _pt_frame_ms = 0.0
            _pt_next = now_t + 1.0


def main():
    # Before pygame.init(), so SDL leaves Alt+F4 to the game (see hydra).
    hydra.arm()
    pygame.init()
    screen = pygame.display.set_mode((SCREEN_WIDTH, SCREEN_HEIGHT))
    pygame.display.set_caption(hydra.caption("Hockey Pong"))
    hydra.place()  # a clone sits beside its parent, not behind it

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
