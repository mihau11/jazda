"""Tests for the Alt+F4 joke.

The point of ``src/hydra.py`` is that one key stops closing the game and
starts cloning it instead, so what is worth pinning down is that the key is
caught before anything else sees it, that every other way out still gets
through, and that the clones stop coming -- a joke that fills the desktop
until the machine gives up is not a joke.  No real process is ever started
here: ``subprocess.Popen`` is swapped for a list of the commands asked for.
"""

import os
import sys

import pytest

os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

import pygame  # noqa: E402

import hydra  # noqa: E402


@pytest.fixture
def spawned(monkeypatch):
    """A window to post into, and the clone commands collected not run."""
    pygame.init()
    pygame.display.set_mode((64, 64))
    calls = []
    monkeypatch.setattr(hydra.subprocess, 'Popen',
                        lambda command, **kwargs: calls.append((command, kwargs)))
    monkeypatch.setattr(hydra, 'HEAD', 0)
    monkeypatch.setattr(hydra, '_splits', 0)
    monkeypatch.setattr(hydra, '_hint_set', True)
    monkeypatch.setattr(hydra, 'DISABLED', False)
    pygame.event.clear()
    yield calls
    pygame.event.clear()
    pygame.quit()


def press(key, mod=0):
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=key, mod=mod))


# --- catching the key ------------------------------------------------------
def test_alt_f4_clones_and_is_swallowed(spawned):
    """The game never hears the key, and one more game starts."""
    press(pygame.K_F4, pygame.KMOD_LALT)
    assert hydra.events() == []
    assert len(spawned) == 1


def test_the_clone_is_this_game_again(spawned):
    """Same interpreter, same script, and it knows it is a second head."""
    press(pygame.K_F4, pygame.KMOD_RALT)
    hydra.events()
    command, kwargs = spawned[0]
    assert command[0] == sys.executable
    assert command[1].endswith('.py')
    assert kwargs['env'][hydra.ENV_HEAD] == '1'


def test_other_events_still_get_through(spawned):
    """F4 on its own, and every other key, are the caller's business."""
    press(pygame.K_F4)
    press(pygame.K_SPACE, pygame.KMOD_LALT)
    kept = [event.key for event in hydra.events()]
    assert kept == [pygame.K_F4, pygame.K_SPACE]
    assert spawned == []


def test_the_close_button_still_closes(spawned):
    """A quit SDL raised itself is passed on, so the window can be shut."""
    pygame.event.post(pygame.event.Event(pygame.QUIT))
    assert [event.type for event in hydra.events()] == [pygame.QUIT]
    assert spawned == []


def test_the_kill_switch_leaves_alt_f4_alone(spawned, monkeypatch):
    """With the joke off, Alt+F4 is an ordinary key press again."""
    monkeypatch.setattr(hydra, 'DISABLED', True)
    press(pygame.K_F4, pygame.KMOD_LALT)
    assert len(hydra.events()) == 1
    assert spawned == []


# --- keeping it to a joke --------------------------------------------------
def test_one_game_only_clones_itself_so_often(spawned):
    """Past its share of splits a head just sits there being pressed."""
    for _ in range(hydra.SPLITS_PER_HEAD + 3):
        hydra.split()
    assert len(spawned) == hydra.SPLITS_PER_HEAD


def test_the_last_generation_does_not_clone(spawned, monkeypatch):
    """The line stops rather than branching for as long as anyone presses."""
    monkeypatch.setattr(hydra, 'HEAD', hydra.MAX_DEPTH)
    assert hydra.split() is False
    assert spawned == []


def test_the_windows_are_told_apart(monkeypatch):
    """The original keeps its name; every clone says which head it is."""
    monkeypatch.setattr(hydra, 'HEAD', 0)
    assert hydra.caption('Hockey Pong') == 'Hockey Pong'
    monkeypatch.setattr(hydra, 'HEAD', 2)
    assert hydra.caption('Hockey Pong').endswith('head 3')


# --- where the new window lands --------------------------------------------
def test_a_clone_is_told_which_corner_to_sit_in(spawned, monkeypatch):
    """Down and to the right, so the parent is still visible behind it."""
    monkeypatch.setattr(hydra, '_window_corner', lambda: (100, 120))
    hydra.split()
    x, y = (int(part) for part in spawned[0][1]['env'][hydra.ENV_POS].split(','))
    assert (x, y) == (100 + hydra.CASCADE, 120 + hydra.CASCADE)


def test_an_unplaceable_window_still_clones(spawned, monkeypatch):
    """Off Windows there is no corner to pass on, and that is not fatal."""
    monkeypatch.setattr(hydra, '_window_corner', lambda: None)
    assert hydra.split() is True
    assert hydra.ENV_POS not in spawned[0][1]['env']


def test_the_original_stays_where_it_opened(spawned, monkeypatch):
    """With nothing passed in, nothing moves."""
    monkeypatch.delenv(hydra.ENV_POS, raising=False)
    monkeypatch.setattr(hydra, '_move_window', lambda x, y: pytest.fail('moved'))
    assert hydra.place() is False


def test_the_cascade_wraps_instead_of_leaving_the_screen(spawned, monkeypatch):
    """A clone near the bottom right corner starts the diagonal again."""
    monkeypatch.setattr(hydra, '_window_corner', lambda: (900, 500))
    monkeypatch.setattr(hydra, '_desktop_room', lambda: (920, 520))
    hydra.split()
    x, y = (int(part) for part in spawned[0][1]['env'][hydra.ENV_POS].split(','))
    assert (x, y) == ((900 + hydra.CASCADE) % 920, (500 + hydra.CASCADE) % 520)
    assert x < 900 and y < 500
