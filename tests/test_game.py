"""Headless unit tests for the Hockey Pong simulation.

Run with:  python -m unittest discover -s tests
"""

import itertools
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
    AIPlayer, FaceOff, Goalkeeper, Puck, UserPlayer, home_spot, lane_is_clear,
    simulate_puck,
)
from config import (  # noqa: E402
    CORNER_RADIUS,
    FACE_OFF_WINDOW,
    FIXED_STEP,
    GOAL_Y_START,
    MAX_CATCH_UP_TIME,
    PUCK_FRICTION,
    REFERENCE_FPS,
    SCREEN_HEIGHT,
    SCREEN_WIDTH,
    Settings,
    ZONES,
)
from rink import GOALS, confine, ice_span  # noqa: E402
from main import (  # noqa: E402
    FORMATIONS, SPECTATOR_FORMATIONS, Match, advance, build_teams,
    resolve_player_overlaps,
)
from tactics import Directive, TeamBrain, intercept  # noqa: E402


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

    def test_every_computer_skater_moves_at_the_same_speed(self):
        settings = Settings()
        settings.user_speed = settings.ai_speed * 3  # only the human is quicker
        skaters = [AIPlayer(settings, team, 'left_wing') for team in ('user', 'ai')]
        goalies = [Goalkeeper(settings, team) for team in ('user', 'ai')]

        self.assertEqual({player.speed for player in skaters}, {settings.ai_speed})
        self.assertEqual(len({goalie.speed for goalie in goalies}), 1)
        self.assertEqual(
            UserPlayer(settings, ZONES['user']['center']).speed, settings.user_speed)

    def test_objects_follow_settings_changes_live(self):
        settings = Settings()
        puck = Puck(settings)
        player = UserPlayer(settings, ZONES['user']['center'])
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
        # Mid-ice, where the straight boards are.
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

        # The end boards are solid now: level with a goal mouth, the puck runs
        # in behind the net rather than out of the rink.
        self.puck.x, self.puck.y = -20.0, SCREEN_HEIGHT / 2
        self.puck.dx = -8.0
        self.puck.bounce()
        self.assertEqual(self.puck.x, self.puck.radius)
        self.assertGreater(self.puck.dx, 0)

    def test_a_rounded_corner_turns_the_puck_along_the_boards(self):
        # Driven straight into the corner, out beyond the arc.
        self.puck.x, self.puck.y = 4.0, 4.0
        self.puck.dx, self.puck.dy = -6.0, -6.0
        self.assertFalse(self.puck.bounce())

        inside = math.dist((self.puck.x, self.puck.y), (CORNER_RADIUS, CORNER_RADIUS))
        self.assertAlmostEqual(inside, CORNER_RADIUS - self.puck.radius, places=6)
        # Sent back out toward the middle of the ice, not squarely reversed.
        self.assertGreater(self.puck.dx, 0)
        self.assertGreater(self.puck.dy, 0)

    def test_the_corners_are_not_reachable_ice(self):
        for corner in ((0, 0), (SCREEN_WIDTH, 0), (0, SCREEN_HEIGHT),
                       (SCREEN_WIDTH, SCREEN_HEIGHT)):
            spot = confine(*corner, self.puck.radius)
            self.assertGreater(math.dist(spot, corner), 0.0, corner)

        # Along the middle of the boards there is no corner to cut.
        self.assertEqual(confine(SCREEN_WIDTH / 2, -5.0, 0.0), (SCREEN_WIDTH / 2, 0.0))

    def test_the_ice_narrows_toward_the_ends(self):
        middle_top, middle_bottom = ice_span(SCREEN_WIDTH / 2)
        self.assertEqual((middle_top, middle_bottom), (0.0, float(SCREEN_HEIGHT)))

        end_top, end_bottom = ice_span(1.0)
        self.assertGreater(end_top, 0.0)
        self.assertLess(end_bottom, SCREEN_HEIGHT)
        self.assertAlmostEqual(end_top, SCREEN_HEIGHT - end_bottom, places=6)

    def test_aim_at_points_toward_target(self):
        self.puck.x, self.puck.y = 100.0, 100.0
        self.puck.aim_at(200.0, 100.0, speed=12.0)
        self.assertAlmostEqual(self.puck.dx, 12.0, places=6)
        self.assertAlmostEqual(self.puck.dy, 0.0, places=6)


class StrikeTest(unittest.TestCase):
    def setUp(self):
        self.settings = Settings()
        self.puck = Puck(self.settings)
        self.player = UserPlayer(self.settings, ZONES['user']['center'])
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
        self.player = UserPlayer(self.settings, ZONES['user']['center'])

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
        first = AIPlayer(self.settings, 'ai', 'left_wing')
        second = AIPlayer(self.settings, 'ai', 'right_wing')
        # Centre ice, so the separation is not swallowed by the field clamp.
        first.x, first.y = SCREEN_WIDTH / 2, SCREEN_HEIGHT / 2
        second.x, second.y = SCREEN_WIDTH / 2, SCREEN_HEIGHT / 2

        resolve_player_overlaps([first, second])
        separation = math.hypot(first.x - second.x, first.y - second.y)
        self.assertAlmostEqual(separation, first.radius + second.radius, places=6)


class AIPlayerTest(unittest.TestCase):
    """The skater itself only carries out the directive it is handed."""

    def setUp(self):
        self.settings = Settings()
        self.puck = Puck(self.settings)
        self.player = AIPlayer(self.settings, 'ai', 'left_wing')

    def test_position_is_required(self):
        with self.assertRaises(KeyError):
            AIPlayer(self.settings, 'ai', 'no_such_zone')

    def _spot_inside_zone(self):
        """A point well inside this player's zone, whatever the window size."""
        zone_x, zone_y, zone_w, zone_h = self.player.zone
        return zone_x + zone_w * 0.25, zone_y + zone_h * 0.25

    def test_movement_does_not_overshoot_its_target(self):
        spot = self._spot_inside_zone()
        # A huge step must land exactly on the target rather than oscillate.
        self.player.move_toward(*spot, 10_000)
        self.assertEqual((self.player.x, self.player.y), spot)

    def test_skates_to_the_target_it_is_given(self):
        spot = self._spot_inside_zone()
        self.player.update(self.puck, Directive('support', spot), 1.0)
        travelled = math.dist(
            (self.player.x, self.player.y), home_spot(self.player.zone, 'ai'))
        self.assertAlmostEqual(travelled, self.player.speed, places=6)
        self.assertEqual(self.player.role, 'support')

    def test_a_directive_without_an_aim_leaves_the_puck_alone(self):
        self.puck.x, self.puck.y = self.player.x, self.player.y
        self.puck.dx = self.puck.dy = 0.0
        self.player.update(self.puck, Directive('rear_guard', (self.player.x, self.player.y)), 1.0)
        self.assertEqual((self.puck.dx, self.puck.dy), (0.0, 0.0))

    def test_an_aim_strikes_the_puck_toward_it(self):
        self.player.x, self.player.y = SCREEN_WIDTH / 2, SCREEN_HEIGHT / 2
        self.puck.x, self.puck.y = self.player.x + self.player.radius, self.player.y
        target = (self.player.x, self.player.y)  # already there, so it only strikes
        self.player.update(self.puck, Directive('chase', target, aim=config.USER_GOAL_POS), 1.0)
        self.assertLess(self.puck.dx, 0)  # toward the left-hand goal


class PuckPathTest(unittest.TestCase):
    def setUp(self):
        self.settings = Settings()
        self.puck = Puck(self.settings)

    def test_the_path_matches_actually_moving_the_puck(self):
        self.puck.x, self.puck.y = SCREEN_WIDTH / 2, SCREEN_HEIGHT / 2
        self.puck.dx, self.puck.dy = -6.0, 3.0
        path = list(simulate_puck(self.puck, 30))

        actual = Puck(self.settings, self.puck.x, self.puck.y)
        actual.dx, actual.dy = self.puck.dx, self.puck.dy
        for frame, x, y in path:
            actual.move(1.0)
            actual.bounce()
            self.assertAlmostEqual(actual.x, x, places=6, msg=f"frame {frame}")
            self.assertAlmostEqual(actual.y, y, places=6, msg=f"frame {frame}")

    def test_the_path_stays_on_the_rink(self):
        self.puck.x, self.puck.y = SCREEN_WIDTH * 0.75, SCREEN_HEIGHT * 0.1
        self.puck.dx, self.puck.dy = 9.0, -9.0
        for _, x, y in simulate_puck(self.puck, 200):
            self.assertGreaterEqual(y, 0)
            self.assertLessEqual(y, SCREEN_HEIGHT)
            # Only the goal mouths let the puck past an end wall.
            if not config.GOAL_Y_START < y < config.GOAL_Y_END:
                self.assertGreaterEqual(x, 0)
                self.assertLessEqual(x, SCREEN_WIDTH)

    def test_a_skater_cuts_the_puck_off_instead_of_trailing_it(self):
        self.puck.x, self.puck.y = SCREEN_WIDTH * 0.2, SCREEN_HEIGHT / 2
        self.puck.dx, self.puck.dy = 8.0, 0.0
        chaser = AIPlayer(self.settings, 'ai', 'left_wing')
        chaser.x, chaser.y = SCREEN_WIDTH * 0.5, SCREEN_HEIGHT / 2 + 40

        frames, x, y = intercept(chaser, self.puck)
        self.assertGreater(frames, 0)
        # Ahead of the puck, not at it: that is the whole point of intercepting.
        self.assertGreater(x, self.puck.x)
        # And reachable in the time the puck takes to get there.
        gap = math.dist((chaser.x, chaser.y), (x, y)) - (chaser.reach + self.puck.radius)
        self.assertLessEqual(gap, chaser.speed * frames + 1e-6)

    def test_a_lane_is_blocked_by_somebody_standing_in_it(self):
        blocker = AIPlayer(self.settings, 'ai', 'left_wing')
        blocker.x, blocker.y = 100.0, 100.0
        width = config.PASS_LANE_WIDTH
        self.assertFalse(lane_is_clear(0.0, 100.0, 200.0, 100.0, [blocker], width))
        # Off to the side of the lane, and beyond its far end: neither blocks.
        blocker.y = 100.0 + width + blocker.radius + 1
        self.assertTrue(lane_is_clear(0.0, 100.0, 200.0, 100.0, [blocker], width))
        blocker.x, blocker.y = 300.0, 100.0
        self.assertTrue(lane_is_clear(0.0, 100.0, 200.0, 100.0, [blocker], width))


class NetTest(unittest.TestCase):
    """A net is open across its mouth and solid everywhere else."""

    def setUp(self):
        self.settings = Settings()
        self.puck = Puck(self.settings)
        self.user_goal, self.ai_goal = GOALS

    def _aim_into(self, goal, from_x):
        self.puck.x, self.puck.y = from_x, (goal.y_start + goal.y_end) / 2
        self.puck.dx = math.copysign(8.0, goal.line_x - from_x)
        self.puck.dy = 0.0

    def test_the_goals_stand_off_the_end_boards(self):
        self.assertGreater(self.user_goal.line_x, 0)
        self.assertLess(self.ai_goal.line_x, SCREEN_WIDTH)
        # And there is ice left behind each of them to play in.
        self.assertGreater(self.user_goal.back_x, 0)
        self.assertLess(self.ai_goal.back_x, SCREEN_WIDTH)

    def test_a_puck_across_the_line_ends_up_in_the_net(self):
        self._aim_into(self.user_goal, self.user_goal.line_x + 30)
        for _ in range(20):
            self.puck.move(1.0)
            if self.puck.bounce():
                break
        self.assertTrue(self.user_goal.scored(self.puck))

    def test_the_back_of_the_net_keeps_the_puck_out(self):
        # Coming the other way, from the ice behind the goal.
        goal = self.user_goal
        self.puck.x = goal.back_x + goal.depth_dir * 20
        self.puck.y = (goal.y_start + goal.y_end) / 2
        self.puck.dx, self.puck.dy = -8.0 * goal.depth_dir * -1, 0.0
        self.puck.dx = math.copysign(8.0, goal.line_x - self.puck.x)

        for _ in range(30):
            self.puck.move(1.0)
            self.puck.bounce()
            self.assertFalse(goal.scored(self.puck), "scored from behind the net")

    def test_a_post_turns_a_shot_away(self):
        goal = self.ai_goal
        self.puck.x = goal.line_x - 30
        self.puck.y = goal.y_start - self.puck.radius / 2   # just wide
        self.puck.dx, self.puck.dy = 8.0, 0.0
        for _ in range(20):
            self.puck.move(1.0)
            self.puck.bounce()
        self.assertFalse(goal.scored(self.puck))
        self.assertLess(self.puck.dx, 0)  # sent back out

    def test_a_skater_cannot_stand_in_the_net(self):
        goal = self.ai_goal
        player = AIPlayer(self.settings, 'ai', 'left_wing')
        player.x = (goal.line_x + goal.back_x) / 2
        player.y = (goal.y_start + goal.y_end) / 2
        player.clamp_to_field()
        self.assertFalse(goal.holds(player.x, player.y))

    def test_the_prediction_agrees_the_puck_is_in(self):
        goal = self.ai_goal
        self.puck.x = goal.line_x - 60
        self.puck.y = (goal.y_start + goal.y_end) / 2
        self.puck.dx, self.puck.dy = 9.0, 0.0
        path = list(simulate_puck(self.puck, 120))
        self.assertTrue(goal.holds(*path[-1][1:]), path[-1])


class TeamBrainTest(unittest.TestCase):
    """The side-wide decisions: possession, roles and what to do with the puck."""

    def setUp(self):
        self.settings = Settings()
        self.settings.ai_skill = 10  # no aiming error, so aims are exact
        self.puck = Puck(self.settings)
        self.puck.dx = self.puck.dy = 0.0
        # The AI side defends the right-hand goal and attacks the left one.
        self.brain = TeamBrain(self.settings, 'ai', config.AI_GOAL_POS, config.USER_GOAL_POS)
        self.clock = FakeClock()
        patcher = mock.patch('tactics.time.time', self.clock)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _side(self, count=3):
        players = [AIPlayer(self.settings, 'ai', position)
                   for position in ('left_wing', 'right_wing', 'left_defense', 'center', 'right_defense')[:count]]
        return players

    def _opponent(self, x, y):
        rival = AIPlayer(self.settings, 'user', 'left_wing')
        rival.x, rival.y = x, y
        return rival

    def test_exactly_one_skater_is_sent_after_the_puck(self):
        side = self._side()
        self.puck.x, self.puck.y = SCREEN_WIDTH / 2, SCREEN_HEIGHT / 2
        plan = self.brain.plan(self.puck, side, [])
        roles = [plan[player].role for player in side]
        self.assertEqual(roles.count('chase'), 1)
        self.assertEqual(len(set(roles)), len(roles), roles)

    def test_only_the_chaser_is_allowed_to_touch_the_puck(self):
        side = self._side()
        self.puck.x, self.puck.y = SCREEN_WIDTH / 2, SCREEN_HEIGHT / 2
        plan = self.brain.plan(self.puck, side, [])
        aimed = [player for player in side if plan[player].aim is not None]
        self.assertEqual(len(aimed), 1)
        self.assertEqual(plan[aimed[0]].role, 'chase')
        # An order to play the puck always says both what and where.
        for directive in plan.values():
            self.assertEqual(directive.action is None, directive.aim is None)

    def test_a_full_line_plays_a_pair_at_the_back(self):
        side = self._side(5)
        self.puck.x, self.puck.y = SCREEN_WIDTH / 2, SCREEN_HEIGHT * 0.3
        plan = self.brain.plan(self.puck, side, [])
        roles = [plan[player].role for player in side]
        self.assertEqual(roles.count('rear_guard'), 1, roles)
        self.assertEqual(roles.count('partner'), 1, roles)

        # The pair splits the ice rather than standing on one spot.
        back = [plan[p].target for p in side if plan[p].role in ('rear_guard', 'partner')]
        self.assertGreater(abs(back[0][1] - back[1][1]), self.puck.radius * 2)

    def _assert_orders_are_spread(self, side, plan):
        """No two skaters may be sent to within a body's width of each other."""
        width = side[0].radius * 2
        for first, second in itertools.combinations(side, 2):
            self.assertGreater(
                math.dist(plan[first].target, plan[second].target), width,
                f"{plan[first].role} and {plan[second].role} share a spot",
            )

    def test_no_two_skaters_are_sent_to_the_same_spot(self):
        side = self._side(5)
        self.puck.x, self.puck.y = SCREEN_WIDTH * 0.4, SCREEN_HEIGHT / 2
        self._assert_orders_are_spread(side, self.brain.plan(self.puck, side, []))

    def test_orders_stay_spread_while_defending(self):
        # Defending is where they used to queue up: the block, the backcheck,
        # the rear guard and the partner are all measured along the one line
        # from the puck back to the net.
        side = self._side(5)
        carrier = self._opponent(SCREEN_WIDTH * 0.7, SCREEN_HEIGHT / 2)
        danger = self._opponent(SCREEN_WIDTH * 0.8, SCREEN_HEIGHT * 0.55)
        self.puck.x, self.puck.y = carrier.x, carrier.y
        for offset, player in enumerate(side):
            player.x = SCREEN_WIDTH * (0.55 + 0.07 * offset)
            player.y = SCREEN_HEIGHT * (0.35 + 0.08 * offset)

        plan = self._settle_into_defence(side, [carrier, danger])
        roles = sorted(plan[player].role for player in side)
        self.assertIn('block', roles)
        self._assert_orders_are_spread(side, plan)

    def test_the_backchecker_comes_back_beside_the_blocked_lane(self):
        side = self._side(5)
        carrier = self._opponent(SCREEN_WIDTH * 0.6, SCREEN_HEIGHT * 0.7)
        self.puck.x, self.puck.y = carrier.x, carrier.y
        for offset, player in enumerate(side):
            player.x = SCREEN_WIDTH * (0.15 + 0.05 * offset)
            player.y = SCREEN_HEIGHT * (0.3 + 0.1 * offset)

        plan = self._settle_into_defence(side, [carrier])
        lanes = {plan[p].role: plan[p].target for p in side}
        if 'backcheck' not in lanes or 'block' not in lanes:
            self.skipTest("this arrangement produced no backcheck to compare")
        # Beside the lane, not queued along it.
        self.assertGreater(abs(lanes['backcheck'][1] - lanes['block'][1]),
                           side[0].radius)

    def test_somebody_always_stays_behind_the_puck(self):
        side = self._side()
        # Everybody caught up the ice, well past the puck.
        self.puck.x, self.puck.y = SCREEN_WIDTH * 0.9, SCREEN_HEIGHT / 2
        for offset, player in enumerate(side):
            player.x, player.y = SCREEN_WIDTH * 0.1, SCREEN_HEIGHT * (0.2 + 0.2 * offset)

        plan = self.brain.plan(self.puck, side, [])
        rear = [player for player in side if plan[player].role == 'rear_guard']
        self.assertEqual(len(rear), 1)
        # Its slot is between the puck and the goal the AI defends.
        target_x = plan[rear[0]].target[0]
        self.assertGreater(target_x, self.puck.x)

    def test_the_chaser_is_not_swapped_on_a_near_tie(self):
        side = self._side(2)
        self.puck.x, self.puck.y = SCREEN_WIDTH / 2, SCREEN_HEIGHT / 2
        side[0].x, side[0].y = self.puck.x - 60, self.puck.y
        side[1].x, side[1].y = self.puck.x + 61, self.puck.y

        first = self.brain.plan(self.puck, side, [])
        chaser = next(p for p in side if first[p].role == 'chase')

        # Hand the other skater a hair's advantage, well past the role lock.
        side[1].x = self.puck.x + 59
        self.clock.advance(config.ROLE_LOCK + 1.0)
        again = self.brain.plan(self.puck, side, [])
        self.assertEqual(next(p for p in side if again[p].role == 'chase'), chaser)

    def test_a_clearly_quicker_skater_takes_the_puck_over(self):
        side = self._side(2)
        self.puck.x, self.puck.y = SCREEN_WIDTH / 2, SCREEN_HEIGHT / 2
        side[0].x, side[0].y = self.puck.x - 30, self.puck.y
        side[1].x, side[1].y = self.puck.x + 150, self.puck.y

        first = self.brain.plan(self.puck, side, [])
        self.assertEqual(first[side[0]].role, 'chase')

        # Now the other one is right on top of it.
        side[0].x = self.puck.x + 170
        side[1].x = self.puck.x + 5
        self.clock.advance(config.ROLE_LOCK + 1.0)
        again = self.brain.plan(self.puck, side, [])
        self.assertEqual(again[side[1]].role, 'chase')

    def test_possession_needs_to_settle_before_the_phase_changes(self):
        side = self._side()
        rival = self._opponent(self.puck.x, self.puck.y)
        self.puck.x, self.puck.y = SCREEN_WIDTH / 2, SCREEN_HEIGHT / 2
        rival.x, rival.y = self.puck.x, self.puck.y

        self.brain.plan(self.puck, side, [rival])
        self.assertEqual(self.brain.phase, 'LOOSE')  # not on the first read

        for _ in range(3):
            self.clock.advance(config.PHASE_HYSTERESIS)
            self.brain.plan(self.puck, side, [rival])
        self.assertEqual(self.brain.phase, 'DEFEND')

    def _settle_into_defence(self, side, opponents):
        for _ in range(4):
            self.clock.advance(config.PHASE_HYSTERESIS)
            plan = self.brain.plan(self.puck, side, opponents)
        self.assertEqual(self.brain.phase, 'DEFEND')
        return plan

    def test_defending_marks_opponents_on_the_goal_side(self):
        side = self._side()
        carrier = self._opponent(SCREEN_WIDTH * 0.55, SCREEN_HEIGHT / 2)
        danger = self._opponent(SCREEN_WIDTH * 0.75, SCREEN_HEIGHT * 0.3)
        self.puck.x, self.puck.y = carrier.x, carrier.y
        # Everybody is back in their own end, so they can pick a man up.
        for offset, player in enumerate(side):
            player.x = SCREEN_WIDTH * 0.8
            player.y = SCREEN_HEIGHT * (0.3 + 0.2 * offset)

        plan = self._settle_into_defence(side, [carrier, danger])
        markers = [player for player in side if plan[player].role == 'mark']
        self.assertTrue(markers)
        for marker in markers:
            # Standing between its man and the goal the AI defends.
            self.assertGreater(plan[marker].target[0], danger.x)

    def test_a_defender_takes_the_shooting_lane_away(self):
        side = self._side()
        carrier = self._opponent(SCREEN_WIDTH * 0.55, SCREEN_HEIGHT * 0.4)
        self.puck.x, self.puck.y = carrier.x, carrier.y
        for offset, player in enumerate(side):
            player.x = SCREEN_WIDTH * 0.8
            player.y = SCREEN_HEIGHT * (0.3 + 0.2 * offset)

        plan = self._settle_into_defence(side, [carrier])
        blockers = [player for player in side if plan[player].role == 'block']
        self.assertEqual(len(blockers), 1)

        # On the line from the puck to the goal it is defending, in between.
        target = plan[blockers[0]].target
        lane = math.dist((self.puck.x, self.puck.y), config.AI_GOAL_POS)
        self.assertAlmostEqual(
            math.dist((self.puck.x, self.puck.y), target)
            + math.dist(target, config.AI_GOAL_POS), lane, delta=lane * 0.1)

    def test_defending_leaves_one_forward_up_ice(self):
        side = self._side(5)
        carrier = self._opponent(SCREEN_WIDTH * 0.6, SCREEN_HEIGHT / 2)
        danger = self._opponent(SCREEN_WIDTH * 0.75, SCREEN_HEIGHT * 0.4)
        self.puck.x, self.puck.y = carrier.x, carrier.y
        for offset, player in enumerate(side):
            player.x = SCREEN_WIDTH * (0.5 + 0.08 * offset)
            player.y = SCREEN_HEIGHT * (0.2 + 0.15 * offset)

        plan = self._settle_into_defence(side, [carrier, danger])
        high = [player for player in side if plan[player].role == 'high']
        self.assertEqual(len(high), 1, [plan[p].role for p in side])
        # Waiting up ice, toward the goal the side attacks, not back at its own.
        self.assertLess(plan[high[0]].target[0], self.puck.x)

    def test_a_skater_caught_up_ice_backchecks_instead_of_chasing_a_man(self):
        side = self._side()
        carrier = self._opponent(SCREEN_WIDTH * 0.5, SCREEN_HEIGHT / 2)
        danger = self._opponent(SCREEN_WIDTH * 0.8, SCREEN_HEIGHT * 0.5)
        self.puck.x, self.puck.y = carrier.x, carrier.y
        # The whole line is stranded in the attacking end, behind the play.
        for offset, player in enumerate(side):
            player.x = SCREEN_WIDTH * 0.1
            player.y = SCREEN_HEIGHT * (0.3 + 0.2 * offset)

        plan = self._settle_into_defence(side, [carrier, danger])
        backcheckers = [p for p in side if plan[p].role == 'backcheck']
        self.assertTrue(backcheckers)
        for player in backcheckers:
            # Heading for the middle between puck and net, not out to a man.
            target = plan[player].target
            self.assertLess(math.dist(target, config.AI_GOAL_POS),
                            math.dist((self.puck.x, self.puck.y), config.AI_GOAL_POS))
            self.assertGreater(target[0], player.x)

    def test_a_shot_is_aimed_at_the_gap_the_goalie_leaves(self):
        shooter = self._side(1)[0]
        shooter.x, shooter.y = SCREEN_WIDTH * 0.3, SCREEN_HEIGHT / 2
        self.puck.x, self.puck.y = shooter.x, shooter.y
        goalie = Goalkeeper(self.settings, 'user')
        goalie.y = config.GOAL_Y_START  # hugging the top of the mouth
        goalie._sync_rect()

        action, aim, _ = self.brain._puck_decision(shooter, self.puck, [shooter], [], goalie)
        self.assertEqual(action, 'shoot')
        self.assertGreater(aim[1], goalie.y + goalie.height)  # under the goalie

    def test_a_blocked_lane_is_not_shot_into(self):
        shooter = self._side(1)[0]
        shooter.x, shooter.y = SCREEN_WIDTH * 0.3, SCREEN_HEIGHT / 2
        self.puck.x, self.puck.y = shooter.x, shooter.y
        goalie = Goalkeeper(self.settings, 'user')

        aim = self.brain._shot_aim(shooter, [], goalie)
        self.assertIsNotNone(aim, "shot should be on with nobody in the way")
        blocker = self._opponent((shooter.x + aim[0]) / 2, (shooter.y + aim[1]) / 2)
        self.assertIsNone(self.brain._shot_aim(shooter, [blocker], goalie))

    def test_a_pass_is_only_played_through_a_clear_lane(self):
        carrier, mate = self._side(2)
        carrier.x, carrier.y = SCREEN_WIDTH * 0.8, SCREEN_HEIGHT / 2
        mate.x, mate.y = SCREEN_WIDTH * 0.4, SCREEN_HEIGHT / 2
        self.puck.x, self.puck.y = carrier.x, carrier.y

        self.assertIsNotNone(self.brain._pass_aim(carrier, [carrier, mate], []))
        blocker = self._opponent((carrier.x + mate.x) / 2, SCREEN_HEIGHT / 2)
        self.assertIsNone(self.brain._pass_aim(carrier, [carrier, mate], [blocker]))

    def test_a_pass_leads_a_moving_receiver(self):
        carrier, mate = self._side(2)
        carrier.x, carrier.y = SCREEN_WIDTH * 0.8, SCREEN_HEIGHT / 2
        mate.x, mate.y = SCREEN_WIDTH * 0.5, SCREEN_HEIGHT / 2
        mate.vy = 4.0  # skating down the ice

        aim = self.brain._pass_aim(carrier, [carrier, mate], [])
        self.assertIsNotNone(aim)
        self.assertGreater(aim[1], mate.y)  # ahead of them, not at them

    def test_a_pass_backwards_is_not_worth_making(self):
        carrier, mate = self._side(2)
        carrier.x, carrier.y = SCREEN_WIDTH * 0.3, SCREEN_HEIGHT / 2   # near the goal
        mate.x, mate.y = SCREEN_WIDTH * 0.9, SCREEN_HEIGHT / 2         # right back
        self.assertIsNone(self.brain._pass_aim(carrier, [carrier, mate], []))

    def test_an_unpressured_carrier_nudges_the_puck_up_ice(self):
        carrier = self._side(1)[0]
        carrier.x, carrier.y = SCREEN_WIDTH * 0.9, SCREEN_HEIGHT / 2
        self.puck.x, self.puck.y = carrier.x, carrier.y

        action, aim, power = self.brain._puck_decision(
            carrier, self.puck, [carrier], [], None)
        self.assertEqual(action, 'carry')
        self.assertLess(power, 1.0)          # a nudge, not a shot
        self.assertLess(aim[0], self.puck.x)  # toward the goal it attacks

    def test_pressure_sends_the_puck_deep_instead(self):
        carrier = self._side(1)[0]
        carrier.x, carrier.y = SCREEN_WIDTH * 0.9, SCREEN_HEIGHT * 0.2
        self.puck.x, self.puck.y = carrier.x, carrier.y
        checker = self._opponent(carrier.x + 5, carrier.y + 5)

        action, aim, _ = self.brain._puck_decision(
            carrier, self.puck, [carrier], [checker], None)
        self.assertEqual(action, 'dump')
        self.assertLess(aim[0], SCREEN_WIDTH / 2)  # into the attacking end

    def test_decisions_are_reused_between_reads_of_the_ice(self):
        side = self._side()
        self.puck.x, self.puck.y = SCREEN_WIDTH / 2, SCREEN_HEIGHT / 2
        first = self.brain.plan(self.puck, side, [])
        self.assertIs(self.brain.plan(self.puck, side, []), first)

        self.clock.advance(self.brain.reaction_delay + 0.01)
        self.assertIsNot(self.brain.plan(self.puck, side, []), first)

    def test_a_weaker_side_thinks_more_slowly_and_aims_worse(self):
        self.settings.ai_skill = 1
        slow, sloppy, careless = (self.brain.reaction_delay, self.brain.aim_noise,
                                  self.brain.mistake_chance)
        self.settings.ai_skill = 10
        self.assertLess(self.brain.reaction_delay, slow)
        self.assertLess(self.brain.aim_noise, sloppy)
        self.assertLess(self.brain.mistake_chance, careless)
        self.assertEqual(self.brain.mistake_chance, 0.0)  # the best never do

    def test_a_weak_side_settles_for_the_second_best_play(self):
        carrier, mate = self._side(2)
        # A shot is on, and a pass up ice is on behind it.
        carrier.x, carrier.y = SCREEN_WIDTH * 0.4, SCREEN_HEIGHT / 2
        mate.x, mate.y = SCREEN_WIDTH * 0.2, SCREEN_HEIGHT / 2
        self.puck.x, self.puck.y = carrier.x, carrier.y
        goalie = Goalkeeper(self.settings, 'user')

        options = self.brain._options(carrier, self.puck, [carrier, mate], [], goalie)
        self.assertGreater(len(options), 1, "test needs a fallback play to exist")
        self.assertEqual(options[0][0], 'shoot')

        self.settings.ai_skill = 1
        with mock.patch('tactics.random.random', return_value=0.0):
            action, _, _ = self.brain._puck_decision(
                carrier, self.puck, [carrier, mate], [], goalie)
        self.assertEqual(action, options[1][0])

        self.settings.ai_skill = 10
        with mock.patch('tactics.random.random', return_value=0.0):
            action, _, _ = self.brain._puck_decision(
                carrier, self.puck, [carrier, mate], [], goalie)
        self.assertEqual(action, 'shoot')

    def test_the_side_that_last_played_the_puck_is_the_attacking_one(self):
        side = self._side(2)
        rival = self._opponent(SCREEN_WIDTH / 2, SCREEN_HEIGHT / 2)
        # The puck is far away and nobody is near it, but we just shot it.
        self.puck.x, self.puck.y = SCREEN_WIDTH * 0.1, SCREEN_HEIGHT * 0.9
        side[0].last_strike_time = self.clock.now

        for _ in range(3):
            self.clock.advance(config.PHASE_HYSTERESIS)
            self.brain.plan(self.puck, side, [rival])
        self.assertEqual(self.brain.phase, 'ATTACK')

        # Their touch is now the more recent one, so we are defending.
        rival.last_strike_time = self.clock.now
        for _ in range(3):
            self.clock.advance(config.PHASE_HYSTERESIS)
            self.brain.plan(self.puck, side, [rival])
        self.assertEqual(self.brain.phase, 'DEFEND')

    def test_a_touch_is_forgotten_once_it_is_old(self):
        side = self._side(2)
        side[0].last_strike_time = self.clock.now
        self.puck.x, self.puck.y = SCREEN_WIDTH * 0.1, SCREEN_HEIGHT * 0.9
        for player in side:  # nobody anywhere near the puck
            player.x, player.y = SCREEN_WIDTH * 0.9, SCREEN_HEIGHT * 0.1

        self.clock.advance(config.POSSESSION_MEMORY + config.PHASE_HYSTERESIS * 4)
        for _ in range(3):
            self.clock.advance(config.PHASE_HYSTERESIS)
            self.brain.plan(self.puck, side, [])
        self.assertEqual(self.brain.phase, 'LOOSE')

    def test_a_side_of_only_the_human_gets_no_directives(self):
        user = UserPlayer(self.settings, ZONES['user']['center'])
        self.assertEqual(self.brain.plan(self.puck, [user], []), {})

    def test_the_human_is_read_as_a_team_mate_not_commanded(self):
        user = UserPlayer(self.settings, ZONES['user']['center'])
        mate = AIPlayer(self.settings, 'user', 'right_wing')
        brain = TeamBrain(self.settings, 'user', config.USER_GOAL_POS, config.AI_GOAL_POS)
        # The user is right on the puck, so the mate should support, not chase.
        self.puck.x, self.puck.y = user.x, user.y
        plan = brain.plan(self.puck, [user, mate], [])
        self.assertEqual(list(plan), [mate])
        self.assertNotEqual(plan[mate].role, 'chase')

    def test_a_team_mate_covers_for_a_human_who_is_not_going(self):
        user = UserPlayer(self.settings, ZONES['user']['center'])
        mate = AIPlayer(self.settings, 'user', 'right_wing')
        brain = TeamBrain(self.settings, 'user', config.USER_GOAL_POS, config.AI_GOAL_POS)
        # The user is nearest the puck but standing still, so somebody has to
        # go. Out of reach, or the user simply has the puck and rightly keeps it.
        reach = user.reach + self.puck.radius
        self.puck.x, self.puck.y = user.x + reach * 1.5, user.y
        mate.x, mate.y = user.x + reach * 4, user.y
        user.vx = user.vy = 0.0
        self.assertEqual(brain.plan(self.puck, [user, mate], [])[mate].role, 'chase')

        # Skating at it themselves, the user takes it back over.
        brain.reset()
        user.vx = 4.0
        self.assertNotEqual(brain.plan(self.puck, [user, mate], [])[mate].role, 'chase')

    def test_the_job_of_covering_the_net_never_falls_to_the_human(self):
        user = UserPlayer(self.settings, ZONES['user']['center'])
        mate = AIPlayer(self.settings, 'user', 'right_wing')
        brain = TeamBrain(self.settings, 'user', config.USER_GOAL_POS, config.AI_GOAL_POS)
        # The user is the deepest player and the mate is on the puck.
        self.puck.x, self.puck.y = SCREEN_WIDTH * 0.9, SCREEN_HEIGHT / 2
        user.x, user.y = SCREEN_WIDTH * 0.05, SCREEN_HEIGHT / 2
        mate.x, mate.y = self.puck.x, self.puck.y

        plan = brain.plan(self.puck, [user, mate], [])
        self.assertEqual(brain.roles.get(user), None)
        self.assertIn(plan[mate].role, ('chase', 'rear_guard'))

    def test_a_checked_carrier_gives_it_to_a_team_mate_in_space(self):
        carrier, mate = self._side(2)
        # Deep in the corner with a checker on us: no shot, no pass up ice.
        carrier.x, carrier.y = SCREEN_WIDTH * 0.95, SCREEN_HEIGHT * 0.9
        mate.x, mate.y = SCREEN_WIDTH * 0.95, SCREEN_HEIGHT * 0.1
        self.puck.x, self.puck.y = carrier.x, carrier.y
        checker = self._opponent(carrier.x - 8, carrier.y - 8)

        action, aim, _ = self.brain._puck_decision(
            carrier, self.puck, [carrier, mate], [checker], None)
        self.assertEqual(action, 'pass')
        self.assertLess(abs(aim[1] - mate.y), abs(aim[1] - carrier.y))

    def test_a_carrier_with_nobody_to_pass_to_sends_it_deep(self):
        carrier = self._side(1)[0]
        carrier.x, carrier.y = SCREEN_WIDTH * 0.95, SCREEN_HEIGHT * 0.9
        self.puck.x, self.puck.y = carrier.x, carrier.y
        checker = self._opponent(carrier.x - 8, carrier.y - 8)

        action, _, _ = self.brain._puck_decision(
            carrier, self.puck, [carrier], [checker], None)
        self.assertEqual(action, 'dump')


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

    def test_a_save_is_played_out_to_an_open_team_mate(self):
        self.puck.x = self.user_goalie.rect.centerx
        self.puck.y = self.user_goalie.rect.centery
        mate = AIPlayer(self.settings, 'user', 'right_wing')
        # Well up ice and below the goalie, with nobody in the lane.
        mate.x = self.user_goalie.x + config.OUTLET_MIN_RANGE + 20
        mate.y = SCREEN_HEIGHT * 0.9

        self.assertTrue(self.user_goalie.check_block(self.puck, [mate], []))
        self.assertGreater(self.puck.dx, 0)   # out of the crease
        self.assertGreater(self.puck.dy, 0)   # and down toward the team-mate

    def test_a_covered_team_mate_is_not_passed_to(self):
        self.puck.x = self.user_goalie.rect.centerx
        self.puck.y = self.user_goalie.rect.centery
        mate = AIPlayer(self.settings, 'user', 'right_wing')
        mate.x = self.user_goalie.x + config.OUTLET_MIN_RANGE + 20
        mate.y = SCREEN_HEIGHT * 0.9
        rival = AIPlayer(self.settings, 'ai', 'left_wing')
        rival.x = (self.user_goalie.rect.centerx + mate.x) / 2
        rival.y = (self.user_goalie.rect.centery + mate.y) / 2

        self.assertIsNone(self.user_goalie._find_outlet([mate], [rival]))

    def test_a_team_mate_on_top_of_the_crease_is_no_outlet(self):
        mate = AIPlayer(self.settings, 'user', 'right_wing')
        mate.x = self.user_goalie.x + config.OUTLET_MIN_RANGE / 2
        mate.y = self.user_goalie.rect.centery
        self.assertIsNone(self.user_goalie._find_outlet([mate], []))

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
        expected = {1: (0, 0), 2: (0, 1), 3: (1, 2), 4: (2, 3), 5: (3, 4), 6: (4, 5)}
        for formation, (mates, opponents) in expected.items():
            _, user_mates, ai_players = build_teams(self.settings, formation)
            self.assertEqual(len(user_mates), mates, formation)
            self.assertEqual(len(ai_players), opponents, formation)

    def test_every_skater_starts_in_its_own_zone(self):
        user_player, user_mates, ai_players = build_teams(self.settings, max(FORMATIONS))
        for player in [user_player] + user_mates + ai_players:
            zone_x, zone_y, zone_w, zone_h = player.zone
            self.assertTrue(zone_x <= player.x <= zone_x + zone_w, player.position)
            self.assertTrue(zone_y <= player.y <= zone_y + zone_h, player.position)

    def test_a_full_line_fields_every_position_once(self):
        user_player, user_mates, ai_players = build_teams(self.settings, max(FORMATIONS))
        for side in ([user_player] + user_mates, ai_players):
            positions = [player.position for player in side]
            self.assertEqual(sorted(positions), sorted(ZONES['ai']), positions)


class SpectatorModeTest(unittest.TestCase):
    """Observer mode: the same formations with nobody on the sticks."""

    def setUp(self):
        self.settings = Settings()

    def test_every_formation_is_named(self):
        self.assertEqual(sorted(SPECTATOR_FORMATIONS), sorted(FORMATIONS))

    def test_both_sides_field_the_same_number_of_computer_skaters(self):
        for formation in FORMATIONS:
            user_player, user_mates, ai_players = build_teams(
                self.settings, formation, spectator=True)
            self.assertIsNone(user_player, formation)
            self.assertEqual(len(user_mates), len(ai_players), formation)
            self.assertEqual(len(ai_players), formation - 1, formation)

    def test_every_skater_is_computer_controlled(self):
        match = Match(self.settings, max(FORMATIONS), spectator=True)
        self.assertTrue(match.skaters)
        self.assertTrue(all(player.ai_controlled for player in match.skaters))
        self.assertEqual(len(match.user_side), len(match.ai_players))

    def test_a_full_line_each_way_fields_every_position_once(self):
        _, user_mates, ai_players = build_teams(
            self.settings, max(FORMATIONS), spectator=True)
        for side in (user_mates, ai_players):
            positions = [player.position for player in side]
            self.assertEqual(sorted(positions), sorted(ZONES['ai']), positions)

    def test_goalies_only_leaves_nobody_on_the_ice(self):
        match = Match(self.settings, min(FORMATIONS), spectator=True)
        self.assertEqual(match.skaters, [])
        self.assertEqual(len(match.goalies), 2)

    def test_face_offs_settle_themselves_for_either_side(self):
        # Without a human to react, timing out would hand every draw to the AI.
        clock = FakeClock()
        winners = set()
        with mock.patch('classes.time.time', clock):
            for _ in range(200):
                face_off = FaceOff(auto=True)
                face_off.start()
                clock.advance(config.FACE_OFF_DELAY_RANGE[1] + 0.01)
                winner = face_off.update()
                self.assertIn(winner, ('user', 'ai'))
                winners.add(winner)
        self.assertEqual(winners, {'user', 'ai'})

    def test_a_key_press_cannot_lose_the_draw(self):
        match = Match(self.settings, max(FORMATIONS), spectator=True)
        match.state = 'FACE_OFF'
        match.face_off.start()
        match.press_face_off()
        self.assertIsNone(match.face_off.winner)

    def test_play_restarts_without_any_input(self):
        # The face-off was the one thing the human had to do. With nobody there,
        # a goal has to carry the match all the way back to live play by itself,
        # or an observed match would stop at the first one scored.
        clock = FakeClock()
        with mock.patch('main.time.time', clock), \
                mock.patch('classes.time.time', clock), \
                mock.patch('tactics.time.time', clock):
            match = Match(self.settings, max(FORMATIONS), spectator=True)
            left, top, right, bottom = GOALS[1].bounds
            match.puck.x, match.puck.y = (left + right) / 2, (top + bottom) / 2
            self.assertTrue(match._check_goal())
            self.assertEqual(match.state, 'REGROUP')

            states = set()
            for _ in range(4000):
                match.update(pressed(), 1.0)
                clock.advance(FIXED_STEP)
                states.add(match.state)
                if match.state == 'PLAYING' and 'FACE_OFF' in states:
                    break

            self.assertEqual(states, {'FACE_OFF', 'PLAYING'})
            # The draw is won by somebody and the puck is played to them.
            self.assertGreater(match.puck.speed_magnitude(), 0.0)

    def test_both_sides_play_the_puck_without_any_input(self):
        clock = FakeClock()
        with mock.patch('main.time.time', clock), \
                mock.patch('classes.time.time', clock), \
                mock.patch('tactics.time.time', clock):
            match = Match(self.settings, max(FORMATIONS), spectator=True)
            start = {player: (player.x, player.y) for player in match.skaters}
            drift = dict.fromkeys(match.skaters, 0.0)
            match.update(pressed(), 1.0)
            # Neither brain is idle: both sides read the play and hand out orders.
            for brain in (match.user_brain, match.ai_brain):
                self.assertTrue(brain.directives, brain.team)

            for _ in range(600):
                match.update(pressed(), 1.0)
                clock.advance(FIXED_STEP)
                for player in match.skaters:
                    drift[player] = max(
                        drift[player],
                        math.dist((player.x, player.y), start[player]),
                    )
                # A goal or a stall sends everybody home again, which is a
                # different thing from the play this test is about.
                if match.state != 'PLAYING':
                    break

            for player in match.skaters:
                self.assertGreater(
                    drift[player], player.radius,
                    f"{player.team}/{player.position} never left its spot",
                )
                self.assertIsNotNone(player.role, player.position)


class MatchTest(unittest.TestCase):
    def setUp(self):
        self.settings = Settings()
        # The biggest formation, so a full line each way is what gets exercised.
        self.match = Match(self.settings, max(FORMATIONS))

    def _put_puck_in(self, goal):
        """Drop the puck inside a net, as a scoring shot leaves it."""
        left, top, right, bottom = goal.bounds
        self.match.puck.x = (left + right) / 2
        self.match.puck.y = (top + bottom) / 2

    def test_goal_in_the_ai_net_scores_for_the_user(self):
        self._put_puck_in(GOALS[1])
        self.assertTrue(self.match._check_goal())
        self.assertEqual((self.match.user_score, self.match.ai_score), (1, 0))
        self.assertEqual(self.match.state, 'REGROUP')

    def test_goal_in_the_user_net_scores_for_the_ai(self):
        self._put_puck_in(GOALS[0])
        self.assertTrue(self.match._check_goal())
        self.assertEqual((self.match.user_score, self.match.ai_score), (0, 1))

    def test_a_shot_wide_of_the_mouth_is_not_a_goal(self):
        goal = GOALS[0]
        self.match.puck.x = goal.line_x
        self.match.puck.y = goal.y_start - 5  # just above the mouth
        self.assertFalse(self.match._check_goal())
        self.assertEqual((self.match.user_score, self.match.ai_score), (0, 0))

    def test_the_ice_behind_a_net_is_not_a_goal(self):
        goal = GOALS[0]
        self.match.puck.x = goal.back_x + goal.depth_dir * 5  # behind the net
        self.match.puck.y = SCREEN_HEIGHT / 2
        self.assertFalse(self.match._check_goal())

    def test_score_limit_ends_the_match(self):
        self.settings.score_limit = 1
        self._put_puck_in(GOALS[1])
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
            # Strand every skater a long way from home, which is what a regroup
            # has to undo. Setting it rather than playing for it keeps the test
            # about the regroup instead of about where a live puck happened to go.
            for offset, player in enumerate(self.match.skaters):
                player.x = SCREEN_WIDTH * (0.2 + 0.05 * offset)
                player.y = SCREEN_HEIGHT * 0.85
                player.clamp_to_field()
                player.mark_position()
            self.match.update(pressed(), 1.0)
            drift = max(
                math.dist((p.x, p.y), home_spot(p.zone, p.team))
                for p in self.match.skaters
            )
            self.assertGreater(
                drift, min(SCREEN_WIDTH, SCREEN_HEIGHT) * 0.05,
                "test needs displaced skaters to be meaningful",
            )

            self._put_puck_in(GOALS[1])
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
