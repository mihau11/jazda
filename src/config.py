"""Static configuration and the mutable runtime settings object.

Speeds and distances are expressed in pixels per *reference frame*
(1/REFERENCE_FPS of a second). The simulation advances in whole reference
frames and the loop runs as many of them as the elapsed real time is worth, so
the game plays identically at any frame rate while the numbers shown in the
settings menu stay easy to reason about.
"""

# --- Screen and timing -----------------------------------------------------
SCREEN_WIDTH = 120
SCREEN_HEIGHT = 80

# Length of a simulation step, and the unit every speed below is written in.
# This is *not* a frame-rate limit: raising it shrinks the step, so the same
# speed numbers cover less ground and the whole game slows down. Change
# RENDER_FPS_CAP to alter the frame rate; leave this alone to keep the feel.
REFERENCE_FPS = 60
FIXED_STEP = 1.0 / REFERENCE_FPS
# Frames per second the display is limited to; 0 draws as fast as it can.
RENDER_FPS_CAP = 0
# The most real time one frame will catch up on. A window drag or a breakpoint
# can leave an arbitrarily large gap, and replaying all of it would stall the
# loop for longer still, so whatever is left over is dropped.
MAX_CATCH_UP_TIME = 0.25

# --- Scaling ---------------------------------------------------------------
# Every length below is written for a reference window this tall and scaled to
# the configured one, so the menus, the rink and the skaters all keep their
# proportions when SCREEN_WIDTH/SCREEN_HEIGHT change. Height drives the scale
# because the menus are stacks of lines; anything too wide for the window is
# then shrunk to fit, so nothing overflows or overlaps at any size.
DESIGN_HEIGHT = 800
SCALE = SCREEN_HEIGHT / DESIGN_HEIGHT

MIN_FONT_SIZE = 12
TEXT_MARGIN = 0.04   # fraction of the width kept clear on each side
LINE_SPACING = 1.25  # multiple of a line's height between stacked lines
FPS_FONT_SIZE = 26   # design size of the frame-rate readout
FPS_MARGIN = 6       # design distance of the readout from the top-left corner


def scale_px(value):
    """Scale a length from the reference window to the configured one."""
    return value * SCALE


def scale_int(value):
    """Scale a length to whole pixels, never rounding it away to nothing.

    Used for the values the settings menu shows and steps by one.
    """
    return max(1, int(value * SCALE + 0.5))

# --- Colors ----------------------------------------------------------------
WHITE = (255, 255, 255)
BLACK = (0, 0, 0)
RED = (255, 0, 0)
BLUE = (0, 0, 255)
DARK_GRAY = (64, 64, 64)
ORANGE = (255, 165, 0)
SURROUND = (105, 115, 130)   # off the ice, outside the boards
BOARDS = (35, 40, 55)
CREASE = (168, 210, 245)
NETTING = (225, 228, 235)

# --- Rink ------------------------------------------------------------------
# The boards run right around the window with the corners rounded off, and each
# net stands on a goal line set in from the end boards, so there is ice behind
# it to work in. src/rink.py turns these numbers into the shape everything on
# the ice is kept inside.
CORNER_RADIUS = min(SCREEN_WIDTH, SCREEN_HEIGHT) * 0.30
GOAL_LINE_INSET = SCREEN_WIDTH * 0.09   # goal line, in from the end boards
# How far the net stands behind its line, never so far as to leave no ice
# behind it: the inset is a share of the width and the depth a share of the
# height, and a tall narrow window would otherwise back the net into the boards.
NET_DEPTH = min(scale_px(35), GOAL_LINE_INSET * 0.6)
# Zone lines, placed so the neutral zone is about a quarter of the ice, as it
# is on a real rink rather than the third a naive split would give.
BLUE_LINE_INSET = SCREEN_WIDTH * 0.37
CENTER_CIRCLE_RADIUS = scale_px(110)
CREASE_RADIUS = scale_px(100)           # wider than the mouth it guards
BOARD_THICKNESS = max(2, scale_int(6))
LINE_THICKNESS = max(1, scale_int(4))
FACE_OFF_SPOT_RADIUS = max(2, scale_int(8))
# End-zone face-off circles, measured in from the goal line and out from the
# centre of the ice.
ZONE_CIRCLE_OFFSET_X = SCREEN_WIDTH * 0.13
ZONE_CIRCLE_OFFSET_Y = SCREEN_HEIGHT * 0.26

# --- Goals -----------------------------------------------------------------
# A real mouth is nearer a fifteenth of the width of the ice, which no arcade
# game would let you score through. This is the compromise: small enough to
# look like a net standing on the ice, wide enough to shoot at.
GOAL_HEIGHT = int(SCREEN_HEIGHT * 0.20)
GOAL_Y_START = (SCREEN_HEIGHT - GOAL_HEIGHT) // 2
GOAL_Y_END = GOAL_Y_START + GOAL_HEIGHT
USER_GOAL_LINE = GOAL_LINE_INSET
AI_GOAL_LINE = SCREEN_WIDTH - GOAL_LINE_INSET
# The middle of each goal mouth: where a shot is aimed and what "our end" and
# "their end" are measured from.
USER_GOAL_POS = (USER_GOAL_LINE, SCREEN_HEIGHT // 2)
AI_GOAL_POS = (AI_GOAL_LINE, SCREEN_HEIGHT // 2)
GOALKEEPER_WIDTH = scale_int(25)

# --- Tunable defaults (see Settings) --------------------------------------
PUCK_SPEED = scale_int(10)
PUCK_RADIUS = scale_int(10)
PLAYER_RADIUS = scale_int(20)
PLAYER_SPEED = scale_int(8)
AI_SPEED = scale_int(6)
GOALKEEPER_HEIGHT = scale_int(50)
SCORE_LIMIT = 5          # goals needed to win; adjustable in the settings menu

# --- Behaviour -------------------------------------------------------------
PLAYER_BOOST_MULTIPLIER = 2.0
RETURN_SPEED_FACTOR = 0.4        # speed used when skating back to a zone
HOME_OFFSET = 0.12               # home spot offset in the zone, toward own goal
GOALKEEPER_SPEED_FACTOR = 0.7    # relative to the team's skater speed
GOALKEEPER_STRIKE_FACTOR = 1.2   # goalie clearances are a bit harder
GOALKEEPER_CLEAR_ANGLE = 30      # degrees toward the nearer side wall
STRIKE_COOLDOWN = 0.5            # seconds between strikes, per player
STRIKE_DISTANCE = scale_px(30)   # reach beyond the player's own radius
STRIKE_SPEED_VARIATION = 0.2     # +/-20% speed variation when striking
PASS_SPEED_FACTOR = 2.0          # passes travel faster than shots
PUCK_FRICTION = 0.995            # speed retained per reference frame
PUCK_RESTITUTION = 0.9           # bounciness off a skater
PLAYER_PUSH_FACTOR = 0.6         # how much skater momentum transfers
CONTACT_GRACE = 0.15             # seconds a striker ignores puck collisions
ARRIVAL_TOLERANCE = scale_px(2.0)   # distance at which a target is reached
PREDICTION_STEPS = 240           # frames a goalie looks ahead
PUCK_STALL_SPEED = scale_px(0.75)   # below this the puck counts as stopped
PUCK_STALL_TIMEOUT = 3.0         # seconds of stalling before a new face-off
FACE_OFF_DELAY_RANGE = (1.0, 3.0)
FACE_OFF_WINDOW = 0.5            # reaction window once the puck turns red

# --- Team play -------------------------------------------------------------
# A side's decisions are made centrally (see src/tactics.py): one skater goes
# for the puck and the rest take up positions around it. Depths given as a
# fraction are measured along the line from the puck back to the side's own
# goal, so they hold their meaning wherever on the rink the play is.
POSSESSION_RADIUS = scale_px(70)  # how close to the puck counts as having it
POSSESSION_MEMORY = 1.2          # seconds a side is credited with its last touch
PHASE_HYSTERESIS = 0.2           # seconds a new phase must hold before it counts
ROLE_LOCK = 0.5                  # seconds before the puck chaser may be swapped
ROLE_SWITCH_MARGIN = 0.3         # relative gain a quicker skater needs to take over
INTERCEPT_STEPS = 90             # frames of puck path a skater will cut off
SLOT_MARGIN = scale_px(25)       # how far off the boards a target spot stays
SLOT_SPEED_FACTOR = 0.85         # pace used to hold a position rather than chase
# Several roles are measured along the line from the puck back to our own goal,
# so on a full side they would queue up on it. Orders are pushed at least this
# far apart afterwards, in a few relaxation passes, so no two skaters are ever
# sent to the same spot.
SLOT_SPACING = scale_px(90)
SPACING_PASSES = 3
SUPPORT_TRAIL = scale_px(90)     # how far behind the puck the support skates
SUPPORT_FLANK = scale_px(110)    # and how far to its open side
TRAILER_DEPTH = 0.30             # the safety valve, behind the play
REAR_GUARD_DEPTH = 0.55          # the last skater back, between puck and net
REAR_GUARD_FLANK = scale_px(70)  # shaded to the side the puck is not on
MARK_GOAL_SIDE = scale_px(45)    # how far goal-side of an opponent to stand
PRESSURE_STANDOFF = scale_px(30) # gap kept when pressuring the puck carrier
BLOCK_DEPTH = 0.35               # where in the shooting lane a defender stands
BACKCHECK_DEPTH = 0.45           # how far back a skater caught up ice hustles
HIGH_DEPTH = 0.25                # how far up ice the outlet forward waits
PASS_LANE_WIDTH = scale_px(30)   # clearance a pass needs from any opponent
PASS_LEAD_FACTOR = 1.0           # how much of a receiver's motion is led
MIN_PASS_GAIN = scale_px(60)     # ground a pass must gain to be worth making
SHOT_RANGE = SCREEN_WIDTH * 0.55  # farthest a skater will shoot from
SHOT_ANGLE = 55                  # degrees off the goal line a shot needs
SHOT_LANE_WIDTH = scale_px(20)   # clearance a shot needs from any opponent
GOAL_AIM_INSET = scale_px(15)    # how far inside a post a shot is aimed
CARRY_POWER = 0.35               # strike power that nudges the puck along
CARRY_LOOKAHEAD = scale_px(140)  # how far ahead of the puck a carry is aimed
DUMP_PRESSURE = scale_px(80)     # opponent proximity that forces the puck deep
DUMP_POWER = 1.1
DUMP_DEPTH = SCREEN_WIDTH * 0.12  # how far short of the end wall a dump lands
OUTLET_RANGE = SCREEN_WIDTH * 0.5   # how far up ice a goalie looks for a pass
OUTLET_MIN_RANGE = scale_px(120)    # closer than this and a clearance is wasted
# Skill drives how the AI thinks rather than how fast it skates: the delay
# between decisions (it plays off a stale read of the ice in between) and the
# aiming error on its passes and shots. Both are given for skill 1 and 10.
AI_SKILL = 7
AI_REACTION_RANGE = (0.35, 0.05)     # seconds between decisions
AI_AIM_NOISE_RANGE = (0.30, 0.02)    # radians of aiming error
AI_MISTAKE_RANGE = (0.40, 0.0)       # chance of passing up the best play

# --- Positions -------------------------------------------------------------
# Where each position lines up for a face-off, as (x, y, width, height). A full
# side is a real line: three forwards across the attacking half and a pair of
# defencemen across its own. The user team defends the left goal, so its
# forwards work the right half of the rink and the AI team's work the left.
#
# These are line-up spots only. Once play starts nobody holds a rectangle —
# src/tactics.py moves the whole side with the puck.
_HALF = SCREEN_WIDTH / 2
_THIRD = SCREEN_HEIGHT / 3


def _side_zones(forward_x, defence_x):
    return {
        'left_wing': (forward_x, 0, _HALF, _THIRD),
        'center': (forward_x, _THIRD, _HALF, _THIRD),
        'right_wing': (forward_x, 2 * _THIRD, _HALF, _THIRD),
        'left_defense': (defence_x, 0, _HALF, SCREEN_HEIGHT / 2),
        'right_defense': (defence_x, SCREEN_HEIGHT / 2, _HALF, SCREEN_HEIGHT / 2),
    }


ZONES = {
    'user': _side_zones(forward_x=_HALF, defence_x=0),
    'ai': _side_zones(forward_x=0, defence_x=_HALF),
}

# --- Customizable settings -------------------------------------------------
# (label, attribute, (minimum, maximum)). The length-based ranges scale with
# the window like their defaults do, otherwise the menu would clamp a scaled
# default straight back to an unscaled bound. Score limit is a count, not a
# length, so it stays put.
SETTINGS_SPEC = (
    ("Puck Speed", 'puck_speed', (scale_int(5), scale_int(20))),
    ("Puck Radius", 'puck_radius', (scale_int(5), scale_int(20))),
    ("Player Radius", 'player_radius', (scale_int(10), scale_int(40))),
    ("Goalkeeper Height", 'goalkeeper_height', (scale_int(30), scale_int(100))),
    ("User Speed", 'user_speed', (scale_int(3), scale_int(15))),
    # Every computer skater, both sides and both goalies, reads this one.
    ("AI Speed", 'ai_speed', (scale_int(2), scale_int(12))),
    ("AI Skill", 'ai_skill', (1, 10)),
    ("Score Limit", 'score_limit', (1, 20)),
)

SETTINGS_RANGES = {attribute: bounds for _, attribute, bounds in SETTINGS_SPEC}


class Settings:
    """Runtime-tunable values shared by every game object.

    Game objects hold a reference to a single instance and read through it on
    every frame, so edits in the settings menu take effect immediately without
    having to be copied onto each object.
    """

    def __init__(self):
        self.puck_speed = PUCK_SPEED
        self.puck_radius = PUCK_RADIUS
        self.player_radius = PLAYER_RADIUS
        self.goalkeeper_height = GOALKEEPER_HEIGHT
        self.user_speed = PLAYER_SPEED
        self.ai_speed = AI_SPEED
        self.ai_skill = AI_SKILL
        self.score_limit = SCORE_LIMIT

    def adjust(self, attribute, delta):
        """Nudge a setting by ``delta``, clamped to its allowed range."""
        low, high = SETTINGS_RANGES[attribute]
        setattr(self, attribute, max(low, min(high, getattr(self, attribute) + delta)))
