"""Tests for the icing rule in Match._check_icing.

Icing is called when a player shoots from their own half and the puck
crosses the opposing goal line without being touched.  The offending team
gets a defensive-zone face-off.

We build a real Match (spectator, formation=1) so we exercise the actual
code, then directly manipulate puck position and _icing_candidate to cover
each branch without having to simulate full game frames.
"""

import os
import sys

import pytest

os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

import gameclock  # noqa: E402
import main       # noqa: E402
from config import (  # noqa: E402
    AI_GOAL_LINE,
    SCREEN_HEIGHT,
    SCREEN_WIDTH,
    USER_GOAL_LINE,
    ZONE_CIRCLE_OFFSET_X,
    ZONE_CIRCLE_OFFSET_Y,
)
from config import Settings  # noqa: E402


# ---------------------------------------------------------------------------
# Shared fixture
# ---------------------------------------------------------------------------

@pytest.fixture()
def match(monkeypatch):
    """Minimal Match in spectator mode; _restart_play is a no-op."""
    gameclock.reset()
    m = main.Match(Settings(), formation=1, spectator=True)
    monkeypatch.setattr(m, '_restart_play', lambda: None)
    return m


# ---------------------------------------------------------------------------
# No candidate → never icing
# ---------------------------------------------------------------------------

def test_no_candidate_returns_false(match):
    match._icing_candidate = None
    match.puck.x = AI_GOAL_LINE + 1   # puck is past the line
    assert match._check_icing() is False


# ---------------------------------------------------------------------------
# User team icing
# ---------------------------------------------------------------------------

def test_user_icing_triggers_when_puck_reaches_ai_goal_line(match):
    match._icing_candidate = 'user'
    match.puck.x = AI_GOAL_LINE        # exactly on the line
    match.puck.y = SCREEN_HEIGHT / 2
    assert match._check_icing() is True


def test_user_icing_does_not_trigger_before_ai_goal_line(match):
    match._icing_candidate = 'user'
    match.puck.x = AI_GOAL_LINE - 1   # just short of the line
    assert match._check_icing() is False


def test_user_icing_clears_candidate(match):
    match._icing_candidate = 'user'
    match.puck.x = AI_GOAL_LINE
    match.puck.y = SCREEN_HEIGHT / 2
    match._check_icing()
    assert match._icing_candidate is None


def test_user_icing_sets_faceoff_in_user_defensive_zone(match):
    match._icing_candidate = 'user'
    match.puck.x = AI_GOAL_LINE
    match.puck.y = SCREEN_HEIGHT / 4   # upper half
    match._check_icing()
    fx, fy = match._faceoff_pos
    assert fx == pytest.approx(USER_GOAL_LINE + ZONE_CIRCLE_OFFSET_X)
    expected_y = SCREEN_HEIGHT / 2 - ZONE_CIRCLE_OFFSET_Y
    assert fy == pytest.approx(expected_y)


def test_user_icing_faceoff_y_mirrors_puck_side(match):
    """Puck in lower half → face-off at lower zone dot."""
    match._icing_candidate = 'user'
    match.puck.x = AI_GOAL_LINE
    match.puck.y = SCREEN_HEIGHT * 0.75   # lower half
    match._check_icing()
    _, fy = match._faceoff_pos
    expected_y = SCREEN_HEIGHT / 2 + ZONE_CIRCLE_OFFSET_Y
    assert fy == pytest.approx(expected_y)


# ---------------------------------------------------------------------------
# AI team icing
# ---------------------------------------------------------------------------

def test_ai_icing_triggers_when_puck_reaches_user_goal_line(match):
    match._icing_candidate = 'ai'
    match.puck.x = USER_GOAL_LINE      # exactly on the line
    match.puck.y = SCREEN_HEIGHT / 2
    assert match._check_icing() is True


def test_ai_icing_does_not_trigger_before_user_goal_line(match):
    match._icing_candidate = 'ai'
    match.puck.x = USER_GOAL_LINE + 1  # still on user side
    assert match._check_icing() is False


def test_ai_icing_sets_faceoff_in_ai_defensive_zone(match):
    match._icing_candidate = 'ai'
    match.puck.x = USER_GOAL_LINE
    match.puck.y = SCREEN_HEIGHT / 4
    match._check_icing()
    fx, fy = match._faceoff_pos
    assert fx == pytest.approx(AI_GOAL_LINE - ZONE_CIRCLE_OFFSET_X)


# ---------------------------------------------------------------------------
# Icing message timer
# ---------------------------------------------------------------------------

def test_icing_sets_message_timer(match):
    gameclock.reset()
    match._icing_candidate = 'user'
    match.puck.x = AI_GOAL_LINE
    match.puck.y = SCREEN_HEIGHT / 2
    before = gameclock.now()
    match._check_icing()
    assert match._icing_message_until > before


# ---------------------------------------------------------------------------
# Second call with the same candidate does nothing (candidate was cleared)
# ---------------------------------------------------------------------------

def test_icing_is_not_called_twice_in_a_row(match):
    match._icing_candidate = 'user'
    match.puck.x = AI_GOAL_LINE
    match.puck.y = SCREEN_HEIGHT / 2
    assert match._check_icing() is True
    # candidate was cleared; second call must return False
    assert match._check_icing() is False
