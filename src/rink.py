"""The shape of the rink: rounded boards, and the two nets standing on the ice.

The playing surface is the window with its corners rounded off. Everything on
the ice — the puck and every skater — is held inside that one shape by
:func:`confine`, so nothing can end up in a corner it could not skate to.

Each goal stands on a goal line set in from the end boards, leaving ice behind
the net to work in. A net is solid from its sides and its back and open across
the mouth, which is the only way the puck can get in and the only reason it is
ever a goal.
"""

import math

from config import (
    CORNER_RADIUS,
    GOAL_Y_END,
    GOAL_Y_START,
    NET_DEPTH,
    SCREEN_HEIGHT,
    SCREEN_WIDTH,
    USER_GOAL_LINE,
    AI_GOAL_LINE,
)


def corner_center(x, y):
    """The centre of the corner arc limiting this point, or ``None``.

    A point is only held back by an arc while it is diagonally out in a corner.
    Anywhere else the straight boards limit it, one axis at a time.
    """
    if x < CORNER_RADIUS:
        cx = CORNER_RADIUS
    elif x > SCREEN_WIDTH - CORNER_RADIUS:
        cx = SCREEN_WIDTH - CORNER_RADIUS
    else:
        return None

    if y < CORNER_RADIUS:
        cy = CORNER_RADIUS
    elif y > SCREEN_HEIGHT - CORNER_RADIUS:
        cy = SCREEN_HEIGHT - CORNER_RADIUS
    else:
        return None
    return cx, cy


def confine(x, y, radius=0.0):
    """The nearest spot inside the boards for a body of this radius."""
    corner = corner_center(x, y)
    if corner is None:
        return (min(max(x, radius), SCREEN_WIDTH - radius),
                min(max(y, radius), SCREEN_HEIGHT - radius))

    cx, cy = corner
    limit = max(CORNER_RADIUS - radius, 0.0)
    dx, dy = x - cx, y - cy
    reach = math.hypot(dx, dy)
    if reach <= limit:
        return x, y
    if reach == 0:
        return cx, cy
    return cx + dx / reach * limit, cy + dy / reach * limit


def ice_span(x):
    """``(top, bottom)`` of the ice at this x, following the rounded corners.

    Used to draw the lines across the rink without spilling them over the
    curved boards, and to keep the play inside the ice near the ends.
    """
    if x < CORNER_RADIUS:
        offset = CORNER_RADIUS - x
    elif x > SCREEN_WIDTH - CORNER_RADIUS:
        offset = x - (SCREEN_WIDTH - CORNER_RADIUS)
    else:
        return 0.0, float(SCREEN_HEIGHT)

    inset = CORNER_RADIUS - math.sqrt(max(CORNER_RADIUS ** 2 - offset ** 2, 0.0))
    return inset, SCREEN_HEIGHT - inset


def bounce_off_boards(puck):
    """Keep the puck on the ice, reflecting it off whatever board it met."""
    radius = puck.radius
    corner = corner_center(puck.x, puck.y)

    if corner is not None:
        cx, cy = corner
        limit = max(CORNER_RADIUS - radius, 0.0)
        dx, dy = puck.x - cx, puck.y - cy
        reach = math.hypot(dx, dy)
        if reach <= limit:
            return False

        nx, ny = (dx / reach, dy / reach) if reach else (1.0, 0.0)
        puck.x, puck.y = cx + nx * limit, cy + ny * limit
        # Only reflect a puck that was actually heading out of the rink; a
        # graze along the curve must not be flung back across the ice.
        closing = puck.dx * nx + puck.dy * ny
        if closing > 0:
            puck.dx -= 2 * closing * nx
            puck.dy -= 2 * closing * ny
        return True

    hit = False
    if puck.y - radius <= 0:
        puck.y, puck.dy, hit = radius, abs(puck.dy), True
    elif puck.y + radius >= SCREEN_HEIGHT:
        puck.y, puck.dy, hit = SCREEN_HEIGHT - radius, -abs(puck.dy), True

    if puck.x - radius <= 0:
        puck.x, puck.dx, hit = radius, abs(puck.dx), True
    elif puck.x + radius >= SCREEN_WIDTH:
        puck.x, puck.dx, hit = SCREEN_WIDTH - radius, -abs(puck.dx), True
    return hit


class Goal:
    """A net standing on its goal line, with ice behind it.

    ``depth_dir`` points from the goal line into the net, that is toward the
    end boards, so the puck scores by crossing the line the other way.
    """

    def __init__(self, team):
        self.team = team
        self.line_x = USER_GOAL_LINE if team == 'user' else AI_GOAL_LINE
        self.depth_dir = -1.0 if team == 'user' else 1.0
        self.y_start = float(GOAL_Y_START)
        self.y_end = float(GOAL_Y_END)
        self.back_x = self.line_x + self.depth_dir * NET_DEPTH

    @property
    def center(self):
        return self.line_x, (self.y_start + self.y_end) / 2

    @property
    def bounds(self):
        """``(left, top, right, bottom)`` of the net."""
        left, right = sorted((self.line_x, self.back_x))
        return left, self.y_start, right, self.y_end

    def holds(self, x, y):
        """Whether a point is inside the net."""
        left, top, right, bottom = self.bounds
        return left <= x <= right and top < y < bottom

    def scored(self, puck):
        """A puck in the net is a goal, and the mouth is the only way in."""
        return self.holds(puck.x, puck.y)

    def in_front_of_mouth(self, x, y):
        """On the ice side of the line, level with the opening."""
        return self.y_start < y < self.y_end and (x - self.line_x) * self.depth_dir <= 0

    def push_out(self, x, y, radius, open_mouth=True):
        """Move a body clear of the net.

        Returns ``(x, y, nx, ny)`` — the freed position and the outward normal —
        or ``None`` if it was never touching. With ``open_mouth`` the front is
        left open, so a puck crossing the line is let in rather than turned
        away; skaters are stopped by the whole net, mouth included, since a
        skater standing in the net is not hockey.
        """
        if open_mouth and self.in_front_of_mouth(x, y):
            return None

        left, top, right, bottom = self.bounds
        if left <= x <= right and top <= y <= bottom:
            return self._push_out_from_inside(x, y, radius)

        near_x = min(max(x, left), right)
        near_y = min(max(y, top), bottom)
        dx, dy = x - near_x, y - near_y
        gap = math.hypot(dx, dy)
        if gap >= radius:
            return None
        if gap == 0:  # exactly on an edge: shove it straight out of the front
            nx, ny = -self.depth_dir, 0.0
        else:
            nx, ny = dx / gap, dy / gap
        return near_x + nx * radius, near_y + ny * radius, nx, ny

    def _push_out_from_inside(self, x, y, radius):
        """Send a body caught inside the net out by its nearest way out."""
        left, top, right, bottom = self.bounds
        ways = (
            (x - left + radius, -1.0, 0.0),
            (right - x + radius, 1.0, 0.0),
            (y - top + radius, 0.0, -1.0),
            (bottom - y + radius, 0.0, 1.0),
        )
        _, nx, ny = min(ways, key=lambda way: way[0])
        edge_x = left if nx < 0 else (right if nx > 0 else x)
        edge_y = top if ny < 0 else (bottom if ny > 0 else y)
        return (edge_x + nx * radius if nx else x,
                edge_y + ny * radius if ny else y,
                nx, ny)

    def deflect(self, puck):
        """Bounce the puck off the outside of the net. True if it hit."""
        freed = self.push_out(puck.x, puck.y, puck.radius)
        if freed is None:
            return False

        puck.x, puck.y, nx, ny = freed
        closing = puck.dx * nx + puck.dy * ny
        if closing < 0:
            puck.dx -= 2 * closing * nx
            puck.dy -= 2 * closing * ny
        return True


# The rink's furniture is fixed by the window size, so one of each is enough.
GOALS = (Goal('user'), Goal('ai'))


def settle_puck(body):
    """Put a puck-like body back where the rink allows. True once it is in a net.

    The nets are only turned to once the body is known not to be in one, so a
    puck across a goal line is still in the net when the match comes to count
    it. Both the real puck and the path predictions run through here, so a
    prediction cannot disagree with what the puck goes on to do.
    """
    bounce_off_boards(body)
    if any(goal.scored(body) for goal in GOALS):
        return True
    for goal in GOALS:
        goal.deflect(body)
    return False


def goal_for(team):
    return GOALS[0] if team == 'user' else GOALS[1]
