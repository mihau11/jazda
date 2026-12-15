"""The shape of the rink: rounded boards, and the two nets standing on the ice.

The playing surface is the window with its corners rounded off. Everything on
the ice — the puck and every skater — is held inside that one shape by
:func:`confine`, so nothing can end up in a corner it could not skate to.

Each goal stands on a goal line set in from the end boards, leaving ice behind
the net to work in. A net is solid from its sides and its back and open across
the mouth, which is the only way the puck can get in and the only reason it is
ever a goal. That holds however fast the puck is travelling: the nets are given
the whole step the puck has taken to test, not merely where it ended up, since
at speed a single step is longer than the net is deep.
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


def _slab(start, delta, low, high):
    """While a point moving by ``delta`` is between ``low`` and ``high``.

    ``(entry, leave)`` as fractions of the step, or ``None`` if it never is.
    """
    if delta == 0:
        return (-math.inf, math.inf) if low <= start <= high else None
    first, second = (low - start) / delta, (high - start) / delta
    return (min(first, second), max(first, second))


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
        """A puck in the net is a goal, and the mouth is the only way in.

        Which is why this can be asked of a position alone: :func:`settle_puck`
        leaves the puck inside a net only when the step it just took carried it
        in across the goal line, between the posts.
        """
        return self.holds(puck.x, puck.y)

    def hold(self, body):
        """Keep a body that has crossed the line inside the netting.

        A step quick enough to cross the whole net would otherwise carry the
        puck out of the back of it, and a puck that is not in the net is not
        counted as a goal.
        """
        left, top, right, bottom = self.bounds
        inset = min(right - left, bottom - top) / 4
        depth = min((body.x - self.line_x) * self.depth_dir, right - left - inset)
        body.x = self.line_x + depth * self.depth_dir
        body.y = min(max(body.y, top + inset), bottom - inset)

    def in_front_of_mouth(self, x, y):
        """On the ice side of the line, level with the opening."""
        return self.y_start < y < self.y_end and (x - self.line_x) * self.depth_dir <= 0

    def crosses_mouth(self, x0, y0, x1, y1):
        """Whether a step takes a point in across the line, inside the mouth.

        The mouth is the one way into the net, so this is the one step the
        woodwork must not turn away. It is a question about the step and not
        about where the step ended: a puck sitting in the net says nothing
        about which side of the netting it came through.
        """
        before = (x0 - self.line_x) * self.depth_dir
        after = (x1 - self.line_x) * self.depth_dir
        if before >= 0 or after <= 0:
            return False    # did not start out on the ice and end up across
        # Where in the step the line was crossed, and how far up the mouth.
        share = -before / (after - before)
        return self.y_start < y0 + (y1 - y0) * share < self.y_end

    def stops(self, x0, y0, x1, y1, radius):
        """Where the net stops a body stepping from one point to the next.

        Returns ``(x, y, nx, ny)`` as :meth:`push_out` does — the freed
        position and the outward normal — or ``None`` for a step the woodwork
        is clear of.

        Testing the step rather than its end is what keeps the netting solid at
        speed: a shot, a pass or a clearance covers more ground in one step
        than the net is deep, and a puck that jumped the back or a side of the
        net would sit inside it without ever having crossed the goal line, to
        be counted a goal. The step is stopped at the faces of the net grown by
        ``radius``, so the body is left a clean radius short of the woodwork.
        """
        if self.crosses_mouth(x0, y0, x1, y1):
            return None

        left, top, right, bottom = self.bounds
        dx, dy = x1 - x0, y1 - y0
        across = _slab(x0, dx, left - radius, right + radius)
        along = _slab(y0, dy, top - radius, bottom + radius)
        if across is None or along is None:
            return None

        entry = max(across[0], along[0])
        if entry > min(across[1], along[1]) or not 0.0 <= entry <= 1.0:
            return None

        entry_x, entry_y = x0 + dx * entry, y0 + dy * entry
        if across[0] > along[0]:    # met the mouth end or the back of the net
            nx, ny = (-1.0, 0.0) if dx > 0 else (1.0, 0.0)
            # Between the posts the mouth end is not there to be hit; that is
            # the way in, whether or not this step is long enough to take it.
            if nx * self.depth_dir < 0 and self.y_start < entry_y < self.y_end:
                return None
        else:                       # met a side of it
            nx, ny = (0.0, -1.0) if dy > 0 else (0.0, 1.0)
        return entry_x, entry_y, nx, ny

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
        """Bounce the puck off the outside of the net. True if it hit.

        The step the puck has just taken is tried first, which catches a puck
        quick enough to cross the woodwork within one step, and where it came
        to rest second, which catches one that has merely drifted into it.
        """
        freed = self.stops(puck.prev_x, puck.prev_y, puck.x, puck.y, puck.radius)
        if freed is None:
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

    What counts is the step the body has just taken: a net is entered by
    crossing its line between the posts, and one that has been is held in the
    netting rather than deflected, so a puck across a goal line is still in the
    net when the match comes to count it. Anything else that ends up inside a
    net jumped the woodwork and is turned away from it, which is the only
    reason a position alone is enough to judge a goal by afterwards.

    Both the real puck and the path predictions run through here, so a
    prediction cannot disagree with what the puck goes on to do.
    """
    bounce_off_boards(body)
    entered = next(
        (goal for goal in GOALS
         if goal.crosses_mouth(body.prev_x, body.prev_y, body.x, body.y)),
        None,
    )
    if entered is not None:
        entered.hold(body)
        return True
    for goal in GOALS:
        goal.deflect(body)
    return False


def keep_out_of_nets(body, from_x, from_y):
    """Stop a body shoved from ``(from_x, from_y)`` short of the woodwork.

    Being pushed clear of a skater moves the puck without it travelling there,
    so a skater working behind a net would otherwise shove it through the back
    and score. A shove in across the goal line between the posts is left alone:
    that is as much a goal as any other. Nothing is reflected either way, since
    a shove is not a bounce.
    """
    for goal in GOALS:
        if (goal.holds(from_x, from_y)
                or goal.crosses_mouth(from_x, from_y, body.x, body.y)):
            continue    # in there already, or on its way in: leave it be
        stopped = goal.stops(from_x, from_y, body.x, body.y, body.radius)
        if stopped is None:
            # A shove that started against the woodwork is no step to test.
            stopped = goal.push_out(body.x, body.y, body.radius)
        if stopped is not None:
            body.x, body.y = stopped[0], stopped[1]


def goal_for(team):
    return GOALS[0] if team == 'user' else GOALS[1]
