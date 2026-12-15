"""Drawing text, at a size that suits the window.

Every size written anywhere in the game is a *design* size, meant for a window
``DESIGN_HEIGHT`` tall, and scaled from there like every other length. A line
too wide for the window it has ended up in is then shrunk until it fits, so
nothing clips or overlaps at any size or aspect ratio.

This lives apart from the menus that were its first users because the skaters
need it too, to carry their numbers, and ``src/classes.py`` cannot reach into
``src/main.py`` — main imports classes, not the other way round.
"""

import pygame

from config import (
    LINE_SPACING,
    MIN_FONT_SIZE,
    ORANGE,
    SCALE,
    SCREEN_HEIGHT,
    SCREEN_WIDTH,
    TEXT_MARGIN,
)

_FONT_CACHE = {}
_FITTED_SIZES = {}


def get_font(size):
    """Fonts are cached; building them per frame is needless work."""
    if size not in _FONT_CACHE:
        _FONT_CACHE[size] = pygame.font.Font(None, size)
    return _FONT_CACHE[size]


def scaled_font(size, floor=MIN_FONT_SIZE):
    """A design size as a font for this window, never below ``floor``.

    For text that changes every frame — a frame rate, an energy percentage —
    where :func:`fitted_font` would cache a size per string and grow without
    bound.
    """
    return get_font(max(floor, round(size * SCALE)))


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


def fit_size(size, rows, width, floor=MIN_FONT_SIZE):
    """The largest font size at or below ``size`` that fits ``rows`` in ``width``.

    For a column of text whose contents change as the game does, where
    :func:`fitted_font` would cache a size per string. The longest row by
    character count stands in for the widest one, which holds because the
    rows that use this are laid out in fixed-width fields.

    It can come back at ``floor`` and still be too wide, or too small to
    read. The caller is told the size rather than a font so it can see that
    for itself and say less instead.
    """
    font_size = max(floor, round(size * SCALE))
    probe = max(rows, key=len, default='')
    while font_size > floor and get_font(font_size).size(probe)[0] > width:
        font_size -= 1
    return font_size


def fit_font(size, rows, width, floor=MIN_FONT_SIZE):
    return get_font(fit_size(size, rows, width, floor))


def widest(font, rows):
    return max((font.size(row)[0] for row in rows), default=0)


_BOXED_SIZES = {}


def boxed_font(text, width, height, floor=MIN_FONT_SIZE):
    """The largest font that draws ``text`` inside a ``width`` x ``height`` box.

    For text written onto something rather than laid out beside it — a
    number on a jersey — where what it has to fit is the thing it is drawn
    on, not the window. Sizes are cached per box, so a number keeps its
    size from frame to frame and only re-measures if the skaters are
    resized in the settings.

    It can come back at ``floor`` and still overflow, which on a small
    enough window it will: the alternative is a number too small to be a
    number at all.
    """
    key = (text, int(width), int(height), floor)
    if key not in _BOXED_SIZES:
        # A font size is roughly its height in pixels, so starting a little
        # above the box and walking down costs a handful of measurements.
        size = max(floor, int(height * 1.6))
        while size > floor:
            measured = get_font(size).size(text)
            if measured[0] <= width and measured[1] <= height:
                break
            size -= 1
        _BOXED_SIZES[key] = size
    return get_font(_BOXED_SIZES[key])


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


def draw_at(screen, font, text, x, y, color, outline=None, center=False,
            middle=False):
    """Draw one line at a spot, optionally ringed in a contrasting colour.

    ``center`` and ``middle`` take (x, y) as the text's centre across and
    down instead of its top-left corner, which is what writing on something
    — rather than beside it — needs.
    """
    surface = font.render(text, True, color)
    x = int(x - surface.get_width() / 2) if center else int(x)
    y = int(y - surface.get_height() / 2) if middle else int(y)
    if outline is not None:
        edge = font.render(text, True, outline)
        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            screen.blit(edge, (x + dx, y + dy))
    screen.blit(surface, (x, y))
    return surface.get_width(), surface.get_height()
