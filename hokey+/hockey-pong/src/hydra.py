"""Alt+F4 does not close Hockey Pong. It splits it.

Windows turns Alt+F4 into a close request before the game sees a key at all,
so the joke needs two halves.  :func:`arm` asks SDL to leave the shortcut
alone (its own ``SDL_WINDOWS_NO_CLOSE_ON_ALT_F4`` hint), and :func:`events`
then picks the bare ``F4`` press out of the queue and starts another copy of
the game instead of letting anything quit.

Every honest way out is untouched: the window's close button, ``ESC`` in the
menu, ``Q`` on the final whistle.  The heads are capped as well -- a head may
grow ``SPLITS_PER_HEAD`` more and the line stops at ``MAX_DEPTH`` -- so an
enthusiastic Alt+F4 leaves a handful of rinks on the desktop rather than as
many as the machine has memory for.  ``HOCKEY_PONG_NO_HYDRA=1`` in the
environment plays it straight.

A new head has to be *seen* to arrive, so a parent passes the clone the
corner to sit in, a window's width of cascade down and to the right of its
own.  SDL2 dropped the environment variable that used to place a window, so
on Windows :func:`place` moves it through ``SetWindowPos`` once it exists;
elsewhere the clone opens wherever the window manager puts it.
"""

import os
import subprocess
import sys

import pygame

ENV_HEAD = 'HOCKEY_PONG_HEAD'      # which generation this process is
ENV_POS = 'HOCKEY_PONG_CORNER'     # where its parent wants it on screen
ENV_OFF = 'HOCKEY_PONG_NO_HYDRA'   # the kill switch
SPLITS_PER_HEAD = 2                # clones one process will start
MAX_DEPTH = 2                      # generations of clones (0 is the original)
CASCADE = 48                       # pixels a clone is offset by from its parent

DISABLED = os.environ.get(ENV_OFF, '').strip().lower() in ('1', 'true', 'yes', 'on')
WINDOWS = sys.platform == 'win32'


def _generation():
    try:
        return max(0, int(os.environ.get(ENV_HEAD, '0')))
    except ValueError:
        return 0


HEAD = _generation()
_splits = 0        # clones this process has started
_hint_set = False  # whether SDL was told to ignore Alt+F4 itself


def arm():
    """Stop SDL closing the window on Alt+F4. Call before ``pygame.init()``."""
    global _hint_set
    if DISABLED:
        return
    os.environ.setdefault('SDL_WINDOWS_NO_CLOSE_ON_ALT_F4', '1')
    _hint_set = True


def caption(title='Hockey Pong'):
    """The window title, numbered once there is more than one of them."""
    return title if HEAD == 0 else f'{title} \u2014 head {HEAD + 1}'


def place():
    """Move a clone to the corner its parent picked. Call after ``set_mode``."""
    corner = os.environ.get(ENV_POS, '')
    if not corner or not WINDOWS:
        return False
    try:
        x, y = (int(part) for part in corner.split(','))
    except ValueError:
        return False
    return _move_window(x, y)


def events():
    """``pygame.event.get()`` with Alt+F4 taken out and acted on."""
    kept = []
    for event in pygame.event.get():
        if _is_split(event):
            split()
            continue
        kept.append(event)
    return kept


def _is_split(event):
    """Whether this event is someone trying to Alt+F4 the game away."""
    if DISABLED:
        return False
    if event.type == pygame.KEYDOWN and event.key == pygame.K_F4:
        return bool(event.mod & pygame.KMOD_ALT)
    if event.type == pygame.QUIT and not _hint_set:
        # Where the shortcut is the window manager's and not SDL's, the only
        # trace Alt+F4 leaves is the modifier still held as the quit arrives.
        return bool(pygame.key.get_mods() & pygame.KMOD_ALT)
    return False


def split():
    """Start one more copy of the game. Returns whether a head grew."""
    global _splits
    if HEAD >= MAX_DEPTH or _splits >= SPLITS_PER_HEAD:
        pygame.display.set_caption(f'{caption()} (out of heads)')
        return False
    env = dict(os.environ)
    env[ENV_HEAD] = str(HEAD + 1)
    corner = _corner_for_clone()
    if corner:
        env[ENV_POS] = '{},{}'.format(*corner)
    else:
        env.pop(ENV_POS, None)
    try:
        subprocess.Popen(_command(), env=env)
    except OSError:
        return False
    _splits += 1
    return True


def _corner_for_clone():
    """Down and to the right of this window, and still on the screen."""
    here = _window_corner()
    if here is None:
        return None
    step = CASCADE * (_splits + 1)
    x, y = here[0] + step, here[1] + step
    room = _desktop_room()
    if room:
        # Wrapping keeps a long line of clones on the desktop rather than
        # walking it off the bottom right corner.
        x, y = x % room[0], y % room[1]
    return x, y


def _desktop_room():
    """How far a window's corner can travel and stay on screen, or ``None``."""
    try:
        screen = pygame.display.Info()
    except pygame.error:
        return None
    width, height = pygame.display.get_window_size()
    room_x, room_y = screen.current_w - width, screen.current_h - height
    if room_x <= 0 or room_y <= 0:
        return None
    return room_x, room_y


def _hwnd():
    try:
        return pygame.display.get_wm_info().get('window')
    except (pygame.error, AttributeError):
        return None


def _window_corner():
    """This window's top left corner in screen pixels, or ``None``."""
    handle = _hwnd()
    if not handle or not WINDOWS:
        return None
    import ctypes

    class Rect(ctypes.Structure):
        _fields_ = [('left', ctypes.c_long), ('top', ctypes.c_long),
                    ('right', ctypes.c_long), ('bottom', ctypes.c_long)]

    rect = Rect()
    if not ctypes.windll.user32.GetWindowRect(ctypes.c_void_p(handle), ctypes.byref(rect)):
        return None
    return rect.left, rect.top


def _move_window(x, y):
    """Put this window at ``(x, y)``, leaving its size and stacking alone."""
    handle = _hwnd()
    if not handle or not WINDOWS:
        return False
    import ctypes
    no_size_order_or_focus = 0x0001 | 0x0004 | 0x0010
    return bool(ctypes.windll.user32.SetWindowPos(
        ctypes.c_void_p(handle), None, int(x), int(y), 0, 0, no_size_order_or_focus))


def _command():
    """How to start this game again, arguments and all."""
    if getattr(sys, 'frozen', False):
        return [sys.executable, *sys.argv[1:]]
    return [sys.executable, _script(), *sys.argv[1:]]


def _script():
    main = sys.modules.get('__main__')
    path = getattr(main, '__file__', None)
    if not path:
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'main.py')
    return os.path.abspath(path)
