"""Potential-field movement for AI skaters.

Instead of walking in a straight line to a slot coordinate, each skater
integrates a gradient computed from several field sources each frame:

  - Attraction toward the brain's target slot (goal-seeking)
  - Repulsion from team-mates                 (natural spread)
  - Repulsion from opponents                  (pressure avoidance)
  - Weak ambient pull toward the puck         (everyone faces the play)

The result is a unit vector the caller scales by skating speed. The brain
still assigns roles and computes rough slot targets; this module only decides
*how* a skater moves toward its slot rather than *where* the slot is. Roles
tune field weights so a chaser bulldozes through pressure while a rear guard
yields ground and a support skater fans away from crowded space.
"""

import math

from config import scale_px

# Role name strings — mirrored from tactics.py to avoid a circular import.
_CHASE       = 'chase'
_REAR_GUARD  = 'rear_guard'
_PARTNER     = 'partner'
_BLOCK       = 'block'
_MARK        = 'mark'

# --- Tuning -----------------------------------------------------------------
# Target-slot attraction.  Linear (not inverse-square) so a distant target
# always pulls with full authority — the skater never stalls mid-rink.
_TARGET_WEIGHT = 1.0

# Teammate repulsion.  Quadratic falloff; zero beyond the bubble radius.
_MATE_BUBBLE = scale_px(72)     # repulsion fades to zero at this distance
_MATE_PEAK   = 0.55             # fraction of budget at zero separation

# Opponent pressure.  Attackers dodge; defenders lean in slightly.
_OPP_BUBBLE  = scale_px(52)     # effective range
_EVADE_PEAK  = 0.30             # attacker evade peak fraction
_PRESS_PEAK  = 0.20             # defender lean-in peak (adds to target pull)

# Puck pull.  Weak ambient draw so off-puck skaters stay oriented to the play.
_PUCK_BUBBLE = scale_px(130)
_PUCK_PEAK   = 0.12

# Roles that lean toward opponents rather than away.
_PRESS_ROLES = frozenset({_REAR_GUARD, _PARTNER, _BLOCK, _MARK})

# The chaser must reach the puck; it barely yields to pressure.
_CHASE_EVADE_SCALE = 0.15

_EPS = 1e-6


# --- Internal helpers -------------------------------------------------------

def _repel(fx, fy, away_x, away_y, toward_x, toward_y, bubble, peak):
    """Add a repulsion impulse pushing (away_x, away_y) away from (toward_x, toward_y)."""
    dx = away_x - toward_x
    dy = away_y - toward_y
    dist = math.hypot(dx, dy)
    if dist >= bubble or dist < _EPS:
        return fx, fy
    t = 1.0 - dist / bubble          # 1 at zero, 0 at bubble edge
    strength = peak * t * t           # quadratic falloff, smoother than linear
    nx, ny = dx / dist, dy / dist
    return fx + nx * strength, fy + ny * strength


def _attract(fx, fy, from_x, from_y, toward_x, toward_y, bubble, peak):
    """Add an attraction impulse pulling (from_x, from_y) toward (toward_x, toward_y)."""
    dx = toward_x - from_x
    dy = toward_y - from_y
    dist = math.hypot(dx, dy)
    if dist >= bubble or dist < _EPS:
        return fx, fy
    t = 1.0 - dist / bubble
    strength = peak * t * t
    nx, ny = dx / dist, dy / dist
    return fx + nx * strength, fy + ny * strength


# --- Public API -------------------------------------------------------------

def move_direction(player, target, puck, teammates, opponents, role):
    """Unit vector (dx, dy) the skater should step along this frame.

    Returns (0, 0) when the skater is already at its target and all field
    forces cancel.  The caller multiplies by ``speed * speed_factor * scale``.
    """
    fx, fy = 0.0, 0.0

    # 1. Target-slot attraction — always present, full weight.
    tx, ty = target
    slot_dx = tx - player.x
    slot_dy = ty - player.y
    slot_dist = math.hypot(slot_dx, slot_dy)
    if slot_dist > _EPS:
        fx += (slot_dx / slot_dist) * _TARGET_WEIGHT
        fy += (slot_dy / slot_dist) * _TARGET_WEIGHT

    # 2. Teammate repulsion — spread the line out without crowding.
    for mate in teammates:
        if mate is player:
            continue
        fx, fy = _repel(fx, fy, player.x, player.y,
                        mate.x, mate.y, _MATE_BUBBLE, _MATE_PEAK)

    # 3. Opponent pressure — role-dependent sign.
    if role == _CHASE:
        # Chaser barely dodges: it has to get to the puck.
        for opp in opponents:
            fx, fy = _repel(fx, fy, player.x, player.y,
                            opp.x, opp.y, _OPP_BUBBLE,
                            _EVADE_PEAK * _CHASE_EVADE_SCALE)
    elif role in _PRESS_ROLES:
        # Defender leans toward opponents in its bubble (body-on-body coverage),
        # but only inside the bubble: beyond it the target slot still wins.
        for opp in opponents:
            fx, fy = _attract(fx, fy, player.x, player.y,
                              opp.x, opp.y, _OPP_BUBBLE, _PRESS_PEAK)
    else:
        # Support / trailer / high: evade opponents to find open ice.
        for opp in opponents:
            fx, fy = _repel(fx, fy, player.x, player.y,
                            opp.x, opp.y, _OPP_BUBBLE, _EVADE_PEAK)

    # 4. Weak puck pull — everyone faces the play.
    fx, fy = _attract(fx, fy, player.x, player.y,
                      puck.x, puck.y, _PUCK_BUBBLE, _PUCK_PEAK)

    # Normalize to a unit vector.
    mag = math.hypot(fx, fy)
    if mag < _EPS:
        return 0.0, 0.0
    return fx / mag, fy / mag
