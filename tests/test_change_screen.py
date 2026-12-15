"""Tests for what the line-change screen says a change would do.

Only the reasoning, not the drawing: `comparison` and `option_summary` work
out what is about to happen, and those are the parts that can be wrong in a
way nobody notices. No display is opened — importing `main` pulls in pygame
but nothing here asks it to draw.
"""

import os
import random
import sys

import pytest

os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

import main  # noqa: E402
from config import RATING_NAMES  # noqa: E402
from roster import build_roster  # noqa: E402

FULL = ('center', 'left_defense', 'right_wing', 'right_defense', 'left_wing')


def make_roster(seed=3):
    return build_roster('user', FULL, rng=random.Random(seed))


def options(roster, kind):
    return [o for o in main.change_options(roster) if o[0] == kind]


# --- what is being compared with what --------------------------------------
def test_a_bench_player_is_compared_with_the_one_they_replace():
    roster = make_roster()
    option = options(roster, 'player')[0]
    waiting = option[1]
    incumbent = roster.profile_for(waiting.position)

    coming_on, going_off = main.comparison(roster, option)
    assert coming_on[0] == 'on' and going_off[0] == 'off'
    assert str(waiting.number) in coming_on[1]
    assert str(incumbent.number) in going_off[1]
    # One cell per rating, each the player's own figure.
    assert coming_on[2] == [f"{waiting.rating(n):.0f}" for n in RATING_NAMES]
    assert going_off[2] == [f"{incumbent.rating(n):.0f}" for n in RATING_NAMES]


def test_a_unit_is_compared_with_the_unit_it_would_replace():
    roster = make_roster()
    option = next(o for o in options(roster, 'unit') if not o[1].on_ice
                  and o[1].label == 'LINE')
    coming_on, going_off = main.comparison(roster, option)
    assert coming_on[1] == option[1].name
    assert going_off[1] == 'LINE 1'
    # Averages, so they are shown to a decimal place.
    assert all('.' in cell for cell in coming_on[2] + going_off[2])


def test_a_unit_average_is_the_average_of_its_players():
    roster = make_roster()
    line = roster.units()[1]
    for name in RATING_NAMES:
        expected = sum(p.rating(name) for p in line.players) / len(line.players)
        assert line.rating(name) == pytest.approx(expected)


def test_there_is_nothing_to_compare_with_what_is_already_out():
    roster = make_roster()
    playing = roster.profile_for('center')
    out_unit = next(o for o in options(roster, 'unit') if o[1].on_ice)

    assert main.comparison(roster, ('player', playing)) == (None, None)
    assert main.comparison(roster, out_unit) == (None, None)
    assert main.comparison(roster, None) == (None, None)


def test_the_comparison_follows_a_swap_rather_than_the_depth_chart():
    """Who goes off is read off the ice, not off whichever line was last out."""
    roster = make_roster()
    roster.send_on(roster.forward_lines[2][0])   # line 3's centre, alone

    option = next(o for o in options(roster, 'unit')
                  if o[1].label == 'LINE' and o[1].index == 0)
    _, going_off = main.comparison(roster, option)
    # Line 1's wings are in the unit itself, so only the centre is displaced,
    # and that centre is line 3's.
    assert going_off[1] == 'LINE 3'


def test_a_displaced_group_from_two_lines_is_not_called_a_line():
    roster = make_roster()
    roster.send_on(roster.forward_lines[2][0])   # line 3's centre, alone

    option = next(o for o in options(roster, 'unit')
                  if o[1].label == 'LINE' and o[1].index == 1)
    _, going_off = main.comparison(roster, option)
    assert going_off[1] == 'on ice now'


def test_an_empty_place_has_nobody_to_compare_against():
    roster = make_roster()
    waiting = roster.bench[0]
    del roster.on_ice[waiting.position]

    coming_on, going_off = main.comparison(roster, ('player', waiting))
    assert coming_on is not None
    assert going_off is None


# --- which way round a rating reads ----------------------------------------
def test_a_better_rating_reads_as_better():
    from config import BETTER, WORSE, WHITE
    assert main._verdict("8", "5") == BETTER
    assert main._verdict("5", "8") == WORSE
    assert main._verdict("5", "5") == WHITE
    assert main._verdict("5.3", "5.0") == BETTER   # units compare as averages


# --- the sentence above it -------------------------------------------------
def test_the_summary_names_the_player_and_the_place():
    roster = make_roster()
    waiting = roster.bench[0]
    incumbent = roster.profile_for(waiting.position)
    said = main.option_summary(roster, ('player', waiting))
    assert waiting.name in said and incumbent.name in said
    assert "ENTER" in said


def test_the_summary_says_when_there_is_nothing_to_do():
    roster = make_roster()
    out_unit = next(o for o in options(roster, 'unit') if o[1].on_ice)
    assert "already out" in main.option_summary(roster, out_unit)
    assert "already out" in main.option_summary(
        roster, ('player', roster.profile_for('center')))
    assert main.option_summary(roster, None) == "nothing to change"
