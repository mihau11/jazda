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
from collections import namedtuple

from config import ARRIVAL_TOLERANCE, scale_px

# A single field contribution returned by field_debug().
#   label   – short human name ('target', 'mate', 'opp', 'puck')
#   sx, sy  – world position of the source
#   fdx,fdy – force vector this source contributes (not normalised)
#   bubble  – influence radius in pixels (0 for the target slot)
#   kind    – 'attract' or 'repel'
FieldSource = namedtuple('FieldSource', ['label', 'sx', 'sy', 'fdx', 'fdy', 'bubble', 'kind'])

# Role name strings — mirrored from tactics.py to avoid a circular import.
_CHASE       = 'chase'
_REAR_GUARD  = 'rear_guard'
_PARTNER     = 'partner'
_BLOCK       = 'block'
_MARK        = 'mark'

# --- Tuning -----------------------------------------------------------------
# Target-slot attraction.  Raised above 1.0 so a surrounded skater still
# makes meaningful progress toward its slot.
_TARGET_WEIGHT = 1.6

# Arrival zone: repulsions are scaled down as the skater closes on its target
# so it lands cleanly instead of circling the destination.  At zero distance
# from the target, repulsions are at _ARRIVAL_FLOOR of their normal strength.
_ARRIVAL_ZONE  = scale_px(80)   # distance at which damping starts
_ARRIVAL_FLOOR = 0.08           # minimum repulsion fraction at the target

# Teammate repulsion.  Quadratic falloff; zero beyond the bubble radius.
_MATE_BUBBLE = scale_px(68)     # repulsion fades to zero at this distance
_MATE_PEAK   = 0.50             # fraction of budget at zero separation

# Opponent pressure.  Attackers dodge; defenders lean in slightly.
_OPP_BUBBLE  = scale_px(48)     # effective range
_EVADE_PEAK  = 0.28             # attacker evade peak fraction
_PRESS_PEAK  = 0.18             # defender lean-in peak (adds to target pull)

# Puck pull.  Weak ambient draw so off-puck skaters stay oriented to the play.
_PUCK_BUBBLE = scale_px(120)
_PUCK_PEAK   = 0.10

# Roles that lean toward opponents rather than away.
_PRESS_ROLES = frozenset({_REAR_GUARD, _PARTNER, _BLOCK, _MARK})

# The chaser must reach the puck; it barely yields to pressure.
_CHASE_EVADE_SCALE = 0.12

_EPS = 1e-6


def _arrival_repulsion_scale(slot_dist):
    """Repulsion multiplier: 1.0 far from target, _ARRIVAL_FLOOR at the slot.

    Fading repulsions near the destination is what prevents the skater from
    circling its slot forever and what kills the jitter at close range.
    """
    if slot_dist >= _ARRIVAL_ZONE:
        return 1.0
    t = slot_dist / _ARRIVAL_ZONE           # 0 at target, 1 at zone edge
    return _ARRIVAL_FLOOR + (1.0 - _ARRIVAL_FLOOR) * t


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
    tx, ty = target
    slot_dx = tx - player.x
    slot_dy = ty - player.y
    slot_dist = math.hypot(slot_dx, slot_dy)

    # Already there: stop moving so we don't oscillate around the destination.
    if slot_dist <= ARRIVAL_TOLERANCE:
        return 0.0, 0.0

    # Repulsions are dampened the closer the skater is to its target slot, so
    # it reaches the destination cleanly instead of being pushed past it.
    rep_scale = _arrival_repulsion_scale(slot_dist)

    fx = (slot_dx / slot_dist) * _TARGET_WEIGHT
    fy = (slot_dy / slot_dist) * _TARGET_WEIGHT

    # 2. Teammate repulsion — spread the line out without crowding.
    for mate in teammates:
        if mate is player:
            continue
        fx, fy = _repel(fx, fy, player.x, player.y,
                        mate.x, mate.y, _MATE_BUBBLE, _MATE_PEAK * rep_scale)

    # 3. Opponent pressure — role-dependent sign.
    if role == _CHASE:
        # Chaser barely dodges: it has to get to the puck.
        for opp in opponents:
            fx, fy = _repel(fx, fy, player.x, player.y,
                            opp.x, opp.y, _OPP_BUBBLE,
                            _EVADE_PEAK * _CHASE_EVADE_SCALE * rep_scale)
    elif role in _PRESS_ROLES:
        # Defender leans toward opponents in its bubble (body-on-body coverage).
        # Arrival damping still applies so it doesn't overshoot into its man.
        for opp in opponents:
            fx, fy = _attract(fx, fy, player.x, player.y,
                              opp.x, opp.y, _OPP_BUBBLE, _PRESS_PEAK * rep_scale)
    else:
        # Support / trailer / high: evade opponents to find open ice.
        for opp in opponents:
            fx, fy = _repel(fx, fy, player.x, player.y,
                            opp.x, opp.y, _OPP_BUBBLE, _EVADE_PEAK * rep_scale)

    # 4. Weak puck pull — everyone stays oriented to the play.
    fx, fy = _attract(fx, fy, player.x, player.y,
                      puck.x, puck.y, _PUCK_BUBBLE, _PUCK_PEAK * rep_scale)

    # Normalize to a unit vector.
    mag = math.hypot(fx, fy)
    if mag < _EPS:
        return 0.0, 0.0
    return fx / mag, fy / mag


def field_debug(player, target, puck, teammates, opponents, role):
    """Return every individual force contribution acting on ``player``.

    Mirrors move_direction() exactly, but instead of summing into one vector
    it emits a FieldSource per source so the caller can draw them separately.
    Returns an empty list when the player is already at its target.
    """
    tx, ty = target
    slot_dx = tx - player.x
    slot_dy = ty - player.y
    slot_dist = math.hypot(slot_dx, slot_dy)
    if slot_dist <= ARRIVAL_TOLERANCE:
        return []

    rep_scale = _arrival_repulsion_scale(slot_dist)
    sources = []

    # 1. Target-slot attraction (no bubble — always active).
    fdx = (slot_dx / slot_dist) * _TARGET_WEIGHT
    fdy = (slot_dy / slot_dist) * _TARGET_WEIGHT
    sources.append(FieldSource('target', tx, ty, fdx, fdy, 0.0, 'attract'))

    # 2. Teammate repulsions.
    for mate in teammates:
        if mate is player:
            continue
        fx, fy = _repel(0.0, 0.0, player.x, player.y,
                        mate.x, mate.y, _MATE_BUBBLE, _MATE_PEAK * rep_scale)
        sources.append(FieldSource('mate', mate.x, mate.y, fx, fy, _MATE_BUBBLE, 'repel'))

    # 3. Opponent pressure (role-dependent sign).
    if role == _CHASE:
        for opp in opponents:
            fx, fy = _repel(0.0, 0.0, player.x, player.y,
                            opp.x, opp.y, _OPP_BUBBLE,
                            _EVADE_PEAK * _CHASE_EVADE_SCALE * rep_scale)
            sources.append(FieldSource('opp', opp.x, opp.y, fx, fy, _OPP_BUBBLE, 'repel'))
    elif role in _PRESS_ROLES:
        for opp in opponents:
            fx, fy = _attract(0.0, 0.0, player.x, player.y,
                              opp.x, opp.y, _OPP_BUBBLE, _PRESS_PEAK * rep_scale)
            sources.append(FieldSource('opp', opp.x, opp.y, fx, fy, _OPP_BUBBLE, 'attract'))
    else:
        for opp in opponents:
            fx, fy = _repel(0.0, 0.0, player.x, player.y,
                            opp.x, opp.y, _OPP_BUBBLE, _EVADE_PEAK * rep_scale)
            sources.append(FieldSource('opp', opp.x, opp.y, fx, fy, _OPP_BUBBLE, 'repel'))

    # 4. Puck pull.
    fx, fy = _attract(0.0, 0.0, player.x, player.y,
                      puck.x, puck.y, _PUCK_BUBBLE, _PUCK_PEAK * rep_scale)
    sources.append(FieldSource('puck', puck.x, puck.y, fx, fy, _PUCK_BUBBLE, 'attract'))

    return sources
