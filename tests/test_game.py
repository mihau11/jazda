"""Headless unit tests for the Hockey Pong simulation.

Run with:  python -m unittest discover -s tests
"""

import math
import os
import sys
import unittest
from collections import defaultdict
from unittest import mock

os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src'))

import pygame  # noqa: E402

import config  # noqa: E402
from classes import (  # noqa: E402
    AIPlayer, FaceOff, Goalkeeper, Puck, UserPlayer, home_spot,
)
from config import (  # noqa: E402
    FACE_OFF_WINDOW,
    FIXED_STEP,
    GOAL_DEPTH,
    GOAL_Y_START,
    MAX_CATCH_UP_TIME,
    PUCK_FRICTION,
    REFERENCE_FPS,
    SCREEN_HEIGHT,
    SCREEN_WIDTH,
    Settings,
    ZONES,
)
from main import Match, advance, build_teams, resolve_player_overlaps  # noqa: E402


class FakeClock:
    """Controllable stand-in for time.time()."""

    def __init__(self, now=1000.0):
        self.now = now

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


def pressed(*keys):
    """Build a key-state mapping shaped like pygame.key.get_pressed()."""
    state = defaultdict(int)
    for key in keys:
        state[key] = 1
    return state


class SettingsTest(unittest.TestCase):
    def test_adjust_clamps_to_range(self):
        settings = Settings()
        low, high = config.SETTINGS_RANGES['puck_speed']

        for _ in range(100):
            settings.adjust('puck_speed', 1)
        self.assertEqual(settings.puck_speed, high)

        for _ in range(100):
            settings.adjust('puck_speed', -1)
        self.assertEqual(settings.puck_speed, low)

    def test_objects_follow_settings_changes_live(self):
        settings = Settings()
        puck = Puck(settings)
        player = UserPlayer(settings, ZONES['user']['left_attack'])
        goalie = Goalkeeper(settings, 'user')

        settings.puck_radius = 7
        settings.player_radius = 33
        settings.goalkeeper_height = 90

        self.assertEqual(puck.radius, 7)
        self.assertEqual(player.radius, 33)
        self.assertEqual(goalie.height, 90)


class PuckTest(unittest.TestCase):
    def setUp(self):
        self.settings = Settings()
        self.puck = Puck(self.settings)

    def test_launch_uses_configured_speed(self):
        for _ in range(50):
            self.puck.launch()
            self.assertAlmostEqual(self.puck.speed_magnitude(), self.settings.puck_speed, places=6)

    def test_friction_is_frame_rate_independent(self):
        self.puck.dx, self.puck.dy = 10.0, 4.0
        self.puck.move(0.5)
        self.puck.move(0.5)
        halved = (self.puck.dx, self.puck.dy)

        other = Puck(self.settings)
        other.dx, other.dy = 10.0, 4.0
        other.move(1.0)

        self.assertAlmostEqual(halved[0], other.dx, places=9)
        self.assertAlmostEqual(halved[1], other.dy, places=9)
        self.assertAlmostEqual(other.dx, 10.0 * PUCK_FRICTION, places=9)

    def test_bounce_clamps_and_reflects_on_every_wall(self):
        self.puck.x, self.puck.y = SCREEN_WIDTH / 2, -30.0
        self.puck.dy = -8.0
        self.puck.bounce()
        self.assertEqual(self.puck.y, self.puck.radius)
        self.assertGreater(self.puck.dy, 0)

        self.puck.y = SCREEN_HEIGHT + 30.0
        self.puck.dy = 8.0
        self.puck.bounce()
        self.assertEqual(self.puck.y, SCREEN_HEIGHT - self.puck.radius)
        self.assertLess(self.puck.dy, 0)

        # Outside the goal mouth the side walls bounce the puck back...
        self.puck.x, self.puck.y = -20.0, GOAL_Y_START / 2
        self.puck.dx = -8.0
        self.puck.bounce()
        self.assertEqual(self.puck.x, self.puck.radius)
        self.assertGreater(self.puck.dx, 0)

        # ...but inside the mouth it is allowed through to score.
        self.puck.x, self.puck.y = 2.0, SCREEN_HEIGHT / 2
        self.puck.dx = -8.0
        self.puck.bounce()
        self.assertEqual(self.puck.x, 2.0)
        self.assertEqual(self.puck.dx, -8.0)

    def test_aim_at_points_toward_target(self):
        self.puck.x, self.puck.y = 100.0, 100.0
        self.puck.aim_at(200.0, 100.0, speed=12.0)
        self.assertAlmostEqual(self.puck.dx, 12.0, places=6)
        self.assertAlmostEqual(self.puck.dy, 0.0, places=6)


class StrikeTest(unittest.TestCase):
    def setUp(self):
        self.settings = Settings()
        self.puck = Puck(self.settings)
        self.player = UserPlayer(self.settings, ZONES['user']['left_attack'])
        self.clock = FakeClock()
        patcher = mock.patch('classes.time.time', self.clock)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_strike_requires_reach(self):
        self.puck.x, self.puck.y = self.player.x, self.player.y
        self.assertTrue(self.player.strike(self.puck, 10, 0))

        self.clock.advance(config.STRIKE_COOLDOWN + 0.1)
        self.puck.x = self.player.x + self.player.reach + self.puck.radius + 5
        self.assertFalse(self.player.strike(self.puck, 10, 0))

    def test_strike_respects_cooldown(self):
        self.puck.x, self.puck.y = self.player.x, self.player.y
        self.assertTrue(self.player.strike(self.puck, 10, 0))
        self.assertFalse(self.player.strike(self.puck, 10, 0))

        self.clock.advance(config.STRIKE_COOLDOWN + 0.01)
        self.assertTrue(self.player.strike(self.puck, 10, 0))

    def test_strike_scales_with_puck_speed_setting(self):
        self.settings.puck_speed = 20
        self.puck.x, self.puck.y = self.player.x + 10, self.player.y
        self.assertTrue(self.player.strike_toward(self.puck, self.player.x + 500, self.player.y))
        # Within the +/-20% strike variation of the configured speed.
        self.assertGreater(self.puck.dx, 20 * (1 - config.STRIKE_SPEED_VARIATION) - 1e-9)

    def test_user_input_moves_and_shoots(self):
        start_x = self.player.x
        self.player.handle_input(pressed(pygame.K_d), self.puck, config.AI_GOAL_POS, 1.0)
        self.assertAlmostEqual(self.player.x, start_x + self.settings.user_speed, places=6)

        self.puck.x, self.puck.y = self.player.x, self.player.y
        self.player.handle_input(pressed(pygame.K_i), self.puck, config.AI_GOAL_POS, 1.0)
        self.assertLess(self.puck.dy, 0)
        self.assertAlmostEqual(self.puck.dx, 0.0, places=6)

    def test_a_held_shoot_key_swings_only_once(self):
        out_of_reach = self.player.x + self.player.reach + self.puck.radius + 5
        self.puck.x, self.puck.y = out_of_reach, self.player.y
        self.puck.dx = self.puck.dy = 0.0

        # A press with the puck out of reach misses, and holding the key does
        # not swing again once the puck comes within reach.
        held = pressed(pygame.K_i)
        self.player.handle_input(held, self.puck, config.AI_GOAL_POS, 1.0)
        self.puck.x = self.player.x
        self.clock.advance(config.STRIKE_COOLDOWN + 0.1)
        self.player.handle_input(held, self.puck, config.AI_GOAL_POS, 1.0)
        self.assertAlmostEqual(self.puck.dy, 0.0, places=6)

        # Releasing and pressing again strikes.
        self.player.handle_input(pressed(), self.puck, config.AI_GOAL_POS, 1.0)
        self.player.handle_input(held, self.puck, config.AI_GOAL_POS, 1.0)
        self.assertLess(self.puck.dy, 0)

    def test_a_key_held_through_a_face_off_is_not_a_fresh_press(self):
        held = pressed(pygame.K_i)
        self.player.track_keys(held)
        self.puck.x, self.puck.y = self.player.x, self.player.y
        self.puck.dx = self.puck.dy = 0.0

        self.player.handle_input(held, self.puck, config.AI_GOAL_POS, 1.0)
        self.assertAlmostEqual(self.puck.dy, 0.0, places=6)

    def test_boost_doubles_movement(self):
        start_x = self.player.x
        self.player.handle_input(
            pressed(pygame.K_d, pygame.K_SPACE), self.puck, config.AI_GOAL_POS, 1.0
        )
        expected = self.settings.user_speed * config.PLAYER_BOOST_MULTIPLIER
        self.assertAlmostEqual(self.player.x, start_x + expected, places=6)


class PuckCollisionTest(unittest.TestCase):
    def setUp(self):
        self.settings = Settings()
        self.puck = Puck(self.settings)
        self.player = UserPlayer(self.settings, ZONES['user']['left_attack'])

    def test_puck_bounces_off_a_skater(self):
        self.puck.x = self.player.x + (self.player.radius + self.puck.radius) * 0.5
        self.puck.y = self.player.y
        self.puck.dx, self.puck.dy = -10.0, 0.0

        self.assertTrue(self.player.collide_with_puck(self.puck))
        separation = math.hypot(self.puck.x - self.player.x, self.puck.y - self.player.y)
        self.assertAlmostEqual(separation, self.player.radius + self.puck.radius, places=6)
        self.assertGreater(self.puck.dx, 0)  # sent back the way it came

    def test_a_striker_does_not_block_its_own_shot(self):
        clock = FakeClock()
        with mock.patch('classes.time.time', clock):
            self.puck.x, self.puck.y = self.player.x, self.player.y
            self.player.strike(self.puck, 10, 0)
            self.puck.x = self.player.x + (self.player.radius + self.puck.radius) * 0.5
            self.assertFalse(self.player.collide_with_puck(self.puck))

            clock.advance(config.CONTACT_GRACE + 0.01)
            self.assertTrue(self.player.collide_with_puck(self.puck))

    def test_overlapping_skaters_are_separated(self):
        first = AIPlayer(self.settings, 'ai', 'left_attack')
        second = AIPlayer(self.settings, 'ai', 'right_attack')
        # Centre ice, so the separation is not swallowed by the field clamp.
        first.x, first.y = SCREEN_WIDTH / 2, SCREEN_HEIGHT / 2
        second.x, second.y = SCREEN_WIDTH / 2, SCREEN_HEIGHT / 2

        resolve_player_overlaps([first, second])
        separation = math.hypot(first.x - second.x, first.y - second.y)
        self.assertAlmostEqual(separation, first.radius + second.radius, places=6)


class AIPlayerTest(unittest.TestCase):
    def setUp(self):
        self.settings = Settings()
        self.puck = Puck(self.settings)
        self.player = AIPlayer(self.settings, 'ai', 'left_attack')

    def test_position_is_required(self):
        with self.assertRaises(KeyError):
            AIPlayer(self.settings, 'ai', 'no_such_zone')

    def test_holds_zone_when_puck_is_elsewhere(self):
        self.puck.x, self.puck.y = SCREEN_WIDTH - 50, SCREEN_HEIGHT - 50
        target = self.player.get_target_position(self.puck, [self.player])
        self.assertEqual(target, home_spot(self.player.zone, self.player.team))

    def _spot_inside_zone(self):
        """A point well inside this player's zone, whatever the window size."""
        zone_x, zone_y, zone_w, zone_h = self.player.zone
        return zone_x + zone_w * 0.25, zone_y + zone_h * 0.25

    def test_chases_puck_inside_its_own_zone(self):
        self.puck.x, self.puck.y = self._spot_inside_zone()
        target = self.player.get_target_position(self.puck, [self.player])
        self.assertEqual(target, (self.puck.x, self.puck.y))

    def test_defers_to_a_teammate_already_on_the_puck(self):
        mate = AIPlayer(self.settings, 'ai', 'right_attack')
        self.puck.x, self.puck.y = self._spot_inside_zone()
        mate.x, mate.y = self.puck.x, self.puck.y
        target = self.player.get_target_position(self.puck, [self.player, mate])
        self.assertNotEqual(target, (self.puck.x, self.puck.y))

    def test_movement_does_not_overshoot_its_target(self):
        spot = self._spot_inside_zone()
        # A huge step must land exactly on the target rather than oscillate.
        self.player.move_toward(*spot, 10_000)
        self.assertEqual((self.player.x, self.player.y), spot)

    def test_shoots_at_goal_when_it_is_the_closest_option(self):
        self.player.x, self.player.y = SCREEN_WIDTH / 2, SCREEN_HEIGHT / 2
        self.puck.x, self.puck.y = self.player.x + self.player.radius, self.player.y
        self.player.handle_striking(self.puck, config.USER_GOAL_POS, [self.player])
        self.assertLess(self.puck.dx, 0)  # toward the left-hand goal


class GoalkeeperTest(unittest.TestCase):
    def setUp(self):
        self.settings = Settings()
        self.puck = Puck(self.settings)
        self.user_goalie = Goalkeeper(self.settings, 'user')
        self.ai_goalie = Goalkeeper(self.settings, 'ai')

    def test_goalies_start_in_their_creases(self):
        self.assertLess(self.user_goalie.x, SCREEN_WIDTH / 2)
        self.assertGreater(self.ai_goalie.x, SCREEN_WIDTH / 2)

    def test_block_clears_the_puck_away_from_the_goal(self):
        self.puck.x = self.user_goalie.rect.centerx
        self.puck.y = self.user_goalie.rect.centery
        self.puck.dx, self.puck.dy = -10.0, 0.0

        self.assertTrue(self.user_goalie.check_block(self.puck))
        self.assertGreater(self.puck.dx, 0)
        # Pushed clear of the body, so it cannot be blocked twice in a row.
        self.assertGreaterEqual(self.puck.x, self.user_goalie.rect.right)
        self.assertFalse(self.user_goalie.check_block(self.puck))

    def test_ai_goalie_clears_toward_the_other_end(self):
        self.puck.x = self.ai_goalie.rect.centerx
        self.puck.y = self.ai_goalie.rect.centery
        self.assertTrue(self.ai_goalie.check_block(self.puck))
        self.assertLess(self.puck.dx, 0)

    def test_prediction_ignores_a_puck_moving_away(self):
        start_y = SCREEN_HEIGHT * 0.25
        self.puck.x, self.puck.y = SCREEN_WIDTH / 2, start_y
        self.puck.dx, self.puck.dy = 10.0, 5.0
        self.assertEqual(self.user_goalie.predict_puck_y(self.puck), start_y)

    def test_prediction_follows_a_puck_coming_in(self):
        start_y = SCREEN_HEIGHT * 0.25
        self.puck.x, self.puck.y = SCREEN_WIDTH / 2, start_y
        # Friction caps the total vertical drift at dy / (1 - friction). Hold it
        # to 40% of the rink so the puck cannot reach a wall and bounce back,
        # whatever the window size.
        self.puck.dx = -10.0
        self.puck.dy = SCREEN_HEIGHT * 0.4 * (1 - PUCK_FRICTION)
        predicted = self.user_goalie.predict_puck_y(self.puck)
        self.assertGreater(predicted, start_y)
        self.assertLess(predicted, SCREEN_HEIGHT)

    def test_tracking_stays_inside_the_goal_mouth(self):
        self.puck.x, self.puck.y = 100, 0
        self.puck.dx, self.puck.dy = -10.0, 0.0
        for _ in range(200):
            self.user_goalie.update(self.puck, 1.0)
        self.assertGreaterEqual(self.user_goalie.y, config.GOAL_Y_START)
        self.assertLessEqual(
            self.user_goalie.y + self.user_goalie.height, config.GOAL_Y_END
        )


class FaceOffTest(unittest.TestCase):
    def setUp(self):
        self.clock = FakeClock()
        patcher = mock.patch('classes.time.time', self.clock)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.face_off = FaceOff()

    def _arm(self):
        self.face_off.start()
        self.clock.advance(config.FACE_OFF_DELAY_RANGE[1] + 0.01)
        self.face_off.update()

    def test_press_inside_the_window_is_won_by_the_user(self):
        self._arm()
        self.clock.advance(FACE_OFF_WINDOW / 2)
        self.assertEqual(self.face_off.press(), 'user')

    def test_press_before_the_puck_turns_red_is_lost(self):
        self.face_off.start()
        self.assertEqual(self.face_off.press(), 'ai')

    def test_timeout_is_won_by_the_ai(self):
        self._arm()
        self.clock.advance(FACE_OFF_WINDOW + 0.01)
        self.assertEqual(self.face_off.update(), 'ai')

    def test_a_new_face_off_does_not_inherit_the_previous_one(self):
        # Regression: a resolved face-off used to leave its timestamp behind,
        # which made every later draw expire instantly in the AI's favour.
        self._arm()
        self.clock.advance(FACE_OFF_WINDOW / 2)
        self.assertEqual(self.face_off.press(), 'user')

        self.face_off.start()
        self.assertIsNone(self.face_off.winner)
        self.assertFalse(self.face_off.armed)
        self.clock.advance(config.FACE_OFF_DELAY_RANGE[0] / 2)
        self.assertIsNone(self.face_off.update())


class FormationTest(unittest.TestCase):
    def setUp(self):
        self.settings = Settings()

    def test_roster_sizes_per_formation(self):
        expected = {1: (0, 0), 2: (0, 1), 3: (1, 2), 4: (2, 3)}
        for formation, (mates, opponents) in expected.items():
            _, user_mates, ai_players = build_teams(self.settings, formation)
            self.assertEqual(len(user_mates), mates, formation)
            self.assertEqual(len(ai_players), opponents, formation)

    def test_every_skater_starts_in_its_own_zone(self):
        _, user_mates, ai_players = build_teams(self.settings, 4)
        for player in user_mates + ai_players:
            zone_x, zone_y, zone_w, zone_h = player.zone
            self.assertTrue(zone_x <= player.x <= zone_x + zone_w)
            self.assertTrue(zone_y <= player.y <= zone_y + zone_h)


class MatchTest(unittest.TestCase):
    def setUp(self):
        self.settings = Settings()
        self.match = Match(self.settings, 4)

    def test_goal_in_the_ai_net_scores_for_the_user(self):
        self.match.puck.x = SCREEN_WIDTH - GOAL_DEPTH
        self.match.puck.y = SCREEN_HEIGHT / 2
        self.assertTrue(self.match._check_goal())
        self.assertEqual((self.match.user_score, self.match.ai_score), (1, 0))
        self.assertEqual(self.match.state, 'REGROUP')

    def test_goal_in_the_user_net_scores_for_the_ai(self):
        self.match.puck.x = GOAL_DEPTH
        self.match.puck.y = SCREEN_HEIGHT / 2
        self.assertTrue(self.match._check_goal())
        self.assertEqual((self.match.user_score, self.match.ai_score), (0, 1))

    def test_a_shot_wide_of_the_mouth_is_not_a_goal(self):
        self.match.puck.x = GOAL_DEPTH
        self.match.puck.y = GOAL_Y_START / 2  # above the mouth
        self.assertFalse(self.match._check_goal())
        self.assertEqual((self.match.user_score, self.match.ai_score), (0, 0))

    def test_score_limit_ends_the_match(self):
        self.settings.score_limit = 1
        self.match.puck.x = SCREEN_WIDTH - GOAL_DEPTH
        self.match.puck.y = SCREEN_HEIGHT / 2
        self.match._check_goal()
        self.assertTrue(self.match.finished)

    def test_a_stalled_puck_triggers_a_new_face_off(self):
        clock = FakeClock()
        with mock.patch('main.time.time', clock):
            self.match.puck.dx = self.match.puck.dy = 0.0
            self.match._check_stall()
            self.assertEqual(self.match.state, 'PLAYING')
            clock.advance(config.PUCK_STALL_TIMEOUT + 0.1)
            self.match._check_stall()
            self.assertEqual(self.match.state, 'REGROUP')

    def test_regroup_moves_every_player_home_then_faces_off(self):
        self.match.state = 'REGROUP'
        for player in self.match.skaters:
            player.x, player.y = 600.0, 400.0

        for _ in range(2000):
            if self.match.state != 'REGROUP':
                break
            self.match.update(pressed(), 1.0)

        self.assertEqual(self.match.state, 'FACE_OFF')
        for player in self.match.skaters:
            expected_x, expected_y = home_spot(player.zone, player.team)
            self.assertAlmostEqual(player.x, expected_x, places=3)
            self.assertAlmostEqual(player.y, expected_y, places=3)

    def test_opposing_players_do_not_start_stacked(self):
        # The two teams' zones mirror each other, so their centres coincide;
        # each team's home spot has to be offset to keep them apart.
        for first in self.match.user_side:
            for second in self.match.ai_players:
                self.assertGreater(
                    math.dist((first.x, first.y), (second.x, second.y)),
                    first.radius + second.radius,
                    f"{first.team}/{first.position} overlaps "
                    f"{second.team}/{second.position}",
                )

    def test_regroup_does_not_leave_a_stale_velocity_spike(self):
        # Regression: skater velocity feeds the puck a shove on contact. If the
        # position from before a regroup were kept, the first frame of restarted
        # play would read the whole trip home as one frame of movement.
        clock = FakeClock()
        with mock.patch('main.time.time', clock), mock.patch('classes.time.time', clock):
            # Let the skaters chase the puck away from their zone centres first.
            for _ in range(300):
                self.match.update(pressed(pygame.K_d), 1.0)
                clock.advance(1 / 60)
            drift = max(
                math.dist((p.x, p.y), home_spot(p.zone, p.team))
                for p in self.match.skaters
            )
            self.assertGreater(
                drift, min(SCREEN_WIDTH, SCREEN_HEIGHT) * 0.05,
                "test needs displaced skaters to be meaningful",
            )

            self.match.puck.x = SCREEN_WIDTH - GOAL_DEPTH
            self.match.puck.y = SCREEN_HEIGHT / 2
            self.match._check_goal()
            self.assertEqual(self.match.state, 'REGROUP')

            # Keep going a few frames past the restart: the spike would appear
            # on the first frame of play, after the face-off frame.
            played = 0
            for _ in range(5000):
                self.match.update(pressed(), 1.0)
                clock.advance(1 / 60)
                for player in self.match.skaters:
                    self.assertLessEqual(
                        math.hypot(player.vx, player.vy), player.speed * 2 + 1e-6,
                        f"{player.position} spiked to ({player.vx:.1f}, {player.vy:.1f})",
                    )
                if self.match.state == 'PLAYING':
                    played += 1
                    if played >= 3:
                        break
        self.assertGreaterEqual(played, 3, "play never restarted")

    def test_a_full_playing_frame_runs_without_error(self):
        for _ in range(600):
            self.match.update(pressed(pygame.K_d, pygame.K_k), 1.0)
        self.assertIn(self.match.state, ('PLAYING', 'REGROUP', 'FACE_OFF', 'GAME_OVER'))
        for player in self.match.skaters:
            self.assertGreaterEqual(player.x, 0)
            self.assertLessEqual(player.x, SCREEN_WIDTH)
            self.assertGreaterEqual(player.y, 0)
            self.assertLessEqual(player.y, SCREEN_HEIGHT)


class FixedStepLoopTest(unittest.TestCase):
    """Elapsed real time must buy the same simulation at any frame rate."""

    class StepCounter:
        """Stands in for a Match, recording how often it is stepped."""

        def __init__(self):
            self.steps = 0
            self.scales = set()

        def update(self, keys, scale):
            self.steps += 1
            self.scales.add(scale)

    def run_one_second(self, fps):
        match = self.StepCounter()
        owed = 0.0
        for _ in range(fps):
            owed = advance(match, pressed(), owed + 1.0 / fps)
        return match

    def test_a_second_of_play_is_the_same_at_any_frame_rate(self):
        # Regression: capping the per-frame time step threw the excess away, so
        # anything below the cap's frame rate ran the game in slow motion.
        for fps in (15, 30, 60, 144, 600):
            match = self.run_one_second(fps)
            self.assertAlmostEqual(
                match.steps, REFERENCE_FPS, delta=1, msg=f"at {fps} FPS",
            )
            self.assertEqual(match.scales, {1.0}, "steps must be whole frames")

    def test_time_shorter_than_a_step_is_carried_not_dropped(self):
        match = self.StepCounter()
        owed = advance(match, pressed(), FIXED_STEP * 0.6)
        self.assertEqual(match.steps, 0)
        advance(match, pressed(), owed + FIXED_STEP * 0.6)
        self.assertEqual(match.steps, 1)

    def test_a_long_hitch_is_dropped_rather_than_replayed(self):
        match = self.StepCounter()
        advance(match, pressed(), 30.0)
        self.assertLessEqual(match.steps, math.ceil(MAX_CATCH_UP_TIME / FIXED_STEP))


if __name__ == '__main__':
    unittest.main()
