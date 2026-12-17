"""Static configuration and the mutable runtime settings object.

Speeds and distances are expressed in pixels per *reference frame*
(1/REFERENCE_FPS of a second). The simulation advances in whole reference
frames and the loop runs as many of them as the elapsed real time is worth, so
the game plays identically at any frame rate while the numbers shown in the
settings menu stay easy to reason about.
"""

# --- Screen and timing -----------------------------------------------------
SCREEN_WIDTH = 1280
SCREEN_HEIGHT = 72

# Length of a simulation step, and the unit every speed below is written in.
# This is *not* a frame-rate limit: raising it shrinks the step, so the same
# speed numbers cover less ground and the whole game slows down. Change
# RENDER_FPS_CAP to alter the frame rate; leave this alone to keep the feel.
REFERENCE_FPS = 60
FIXED_STEP = 1.0 / REFERENCE_FPS
# Frames per second the display is limited to; 0 draws as fast as it can.
RENDER_FPS_CAP = 0
# Speeds an observed match can be watched at, as multiples of real time, and
# the one it starts on. Only the observer gets them: a played match runs at one
# speed because the person on the ice is playing it in real time.
#
# The ladder is logarithmic — a 1-2-5 decade — because speed is perceived as a
# ratio: 0.01 to 0.02 is the same change to the eye as 1000 to 2000, and a
# linear ladder across this range would be all fast end. Nothing in the
# simulation cares how far it runs: the step is always FIXED_STEP, so the
# physics at 2137x is the physics at 1x, run more often. What the top of the
# ladder asks for is simply more than a machine can do (see MAX_FRAME_WORK) —
# the game then runs as fast as it can and the readout says how fast that is.
GAME_SPEEDS = (0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1.0, 2.0, 5.0, 10.0, 20.0,
               50.0, 100.0, 200.0, 500.0, 1000.0, 2137.0)
DEFAULT_GAME_SPEED = 1.0
# How much real time one frame will spend stepping the simulation before it
# gives up and draws what it has. This is what keeps the window answering a
# key press while the game is running flat out, and it stands in for a cap on
# the time a frame may catch up on: a window drag, a breakpoint or a speed the
# machine cannot manage all come to the same thing — more play owed than there
# is time to run — and the rest is dropped rather than stalling the loop.
MAX_FRAME_WORK = 0.05
# How the speed readout is taken: play run against real time elapsed, over a
# window of at least this long, then smoothed by this share of the gap per
# window. A single frame is no sample at all — at a high frame rate most
# frames run no step and the odd one runs several — and the cost of a step
# swings about with the play, so an unsmoothed reading is unreadable.
SPEED_SAMPLE = 0.25
SPEED_READOUT_SMOOTHING = 0.4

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

# --- Debug -----------------------------------------------------------------
# Set to True to open the performance window automatically when a match starts.
# Press G at any time to toggle it. Set False to keep it off by default.
PERF_WINDOW_DEFAULT = True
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
DIM = (145, 150, 160)        # a menu line that is there to read, not to pick
BETTER = (120, 215, 130)     # a rating the change gains
WORSE = (235, 110, 110)      # a rating it gives up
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
FLASH_DURATION = 0.22               # seconds a hit flash stays visible
FLASH_RADIUS = scale_px(22.0)       # outer radius of the flash ring at its peak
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
# between decisions (it plays off a stale read of the ice in between), the
# aiming error on passes and shots, the chance of picking a suboptimal play,
# and the precision with which off-puck skaters hold their lanes. All given
# for skill 1 (worst) and skill 10 (best).
AI_SKILL = 10
AI_REACTION_RANGE = (2.00, 0.016)     # seconds between decisions
AI_AIM_NOISE_RANGE = (1.50, 0.1)    # radians of aiming error (std dev)
AI_MISTAKE_RANGE = (0.85, 0.00)      # chance of passing up the best play
# How far off their ideal position off-puck skaters can wander at skill 1.
AI_POSITIONING_NOISE = SCREEN_HEIGHT * 0.18
# Goalie positional noise at skill 1 (vertical only; goal height ≈ 20% of rink).
AI_GOALIE_NOISE = SCREEN_HEIGHT * 0.08

# --- Roster ----------------------------------------------------------------
# A side is no longer the handful of skaters the formation spawns: it is a
# squad, most of it waiting on the bench. Five play, the rest rest. See
# src/roster.py, which turns the numbers below into players.
#
# The skaters on the ice are fixed *slots*. A change re-points a slot at a
# different roster player rather than swapping the object, because the team
# brains key their decisions on skater identity (src/tactics.py) — see the
# note on Roster.assign.
FORWARD_LINES = 4        # forward lines a side carries
DEFENCE_PAIRS = 3        # defence pairs a side carries
JERSEY_RANGE = (1, 98)   # numbers drawn from, unique within a side

# Finnish surnames, about twice as many as two full squads need, so a match
# can draw every player a name of their own.
SURNAMES = (
    'Korhonen', 'Virtanen', 'Mäkinen', 'Nieminen', 'Mäkelä', 'Hämäläinen',
    'Laine', 'Heikkinen', 'Koskinen', 'Järvinen', 'Lehtonen', 'Lehtinen',
    'Saarinen', 'Salminen', 'Heinonen', 'Niemi', 'Heikkilä', 'Kinnunen',
    'Salonen', 'Turunen', 'Salo', 'Laitinen', 'Tuominen', 'Rantanen',
    'Karjalainen', 'Jokinen', 'Mattila', 'Savolainen', 'Lahtinen', 'Ahonen',
    'Ojala', 'Leppänen', 'Kallio', 'Väisänen', 'Hiltunen', 'Manninen',
    'Koivisto', 'Hirvonen', 'Lehto', 'Pitkänen', 'Aalto', 'Toivonen',
    'Peltonen', 'Kettunen', 'Rissanen', 'Räsänen', 'Nurmi', 'Halonen',
    'Oksanen', 'Immonen', 'Partanen', 'Holopainen', 'Kauppinen', 'Pulkkinen',
)

# Ratings run 1 to 10 and are written here as (at rating 1, at rating 10),
# blended the same way AI Skill is. A rating is what the player is; the
# numbers below are what it is worth.
RATING_RANGE = (1, 10)
# The ratings in the order they are shown, and the headings they are shown
# under. src/roster.py rolls them; the line-change screen lines them up.
RATING_NAMES = ('skating', 'shooting', 'passing', 'defence', 'stamina')
RATING_HEADINGS = ('SKA', 'SHO', 'PAS', 'DEF', 'STA')
RATING_SPEED_RANGE = (0.86, 1.14)    # multiplier on the side's skating speed
RATING_AIM_RANGE = (1.70, 0.45)      # multiplier on the side's aiming error
RATING_DECISION_RANGE = (1.60, 0.45)  # multiplier on its chance of a mistake
RATING_CHASE_RANGE = (1.30, 0.78)    # multiplier on the cost of going for the puck
RATING_MEAN = 5.5                    # the rating a middle-of-the-roster player has
RATING_SPREAD = 2.2                  # how far a player strays from its own mean
# First-liners really are better: a player's own mean is lifted by this much
# per line it is up the depth chart.
LINE_QUALITY_STEP = 1.1

# --- Fatigue ---------------------------------------------------------------
# Energy runs 1 (fresh) to 0 (spent) and is measured against the match clock,
# so it slows down and speeds up with the game like every other delay.
# Tuned around SHIFT_LENGTH: a skater working flat out for a full shift
# comes off at a little under half, and a line sitting out two of them is
# fresh again by the time it is back.
ENERGY_DRAIN = 0.004          # per second on the ice, standing still
ENERGY_SKATING_DRAIN = 0.009  # per second more, at a full sprint
ENERGY_RECOVERY = 0.008       # per second on the bench
# What a spent skater is worth, against a fresh one.
TIRED_SPEED_FACTOR = 0.76
TIRED_AIM_FACTOR = 1.70
TIRED_DECISION_FACTOR = 1.55
# Stamina stretches or shortens a shift: (at rating 1, at rating 10).
RATING_STAMINA_RANGE = (1.45, 0.65)
SHIFT_LENGTH = 45            # seconds a computer side aims to keep a line out
TIRED_ENOUGH = 0.45          # energy below which a side changes early
# A change is made on the fly when the play allows it. Looking every frame
# would be wasted work, and a side pinned in its own end has to be allowed to
# change eventually or it simply skates itself into the ice.
CHANGE_CHECK = 1.0           # seconds between a bench's looks at the play
CHANGE_SAFE_DEPTH = 0.45     # share of the rink the puck must be away from us
CHANGE_DESPERATE = 0.15      # energy at which a side changes wherever the puck is

# --- Playing styles --------------------------------------------------------
# A style is a set of multipliers on the tuning constants above, so a style
# says what a player does differently rather than adding a second brain.
# Anything a style leaves out it does the ordinary way.
STYLES = {
    'two_way': {},
    'sniper': {
        'shot_range': 1.30, 'shot_angle': 1.25, 'shot_bias': 0.75,
        'min_pass_gain': 1.35,
    },
    'playmaker': {
        'min_pass_gain': 0.55, 'pass_bias': 0.70, 'aim_pass': 0.80,
        'shot_range': 0.90,
    },
    'grinder': {
        'chase': 0.80, 'standoff': 0.65, 'dump_pressure': 1.35,
        'aim_shot': 1.20, 'min_pass_gain': 1.15,
    },
    'offensive_d': {'chase': 0.95, 'shot_range': 1.15},
    'stay_home_d': {'chase': 1.20, 'shot_range': 0.70, 'standoff': 1.15},
}
# Which styles each position draws from, and how often.
STYLE_WEIGHTS = {
    'forward': (('two_way', 4), ('sniper', 3), ('playmaker', 3), ('grinder', 3)),
    'defence': (('stay_home_d', 4), ('offensive_d', 3), ('two_way', 3)),
}

# How much a role wants a forward or a defenceman in it, as a multiplier on
# the distance that decides who fills it: 1.0 is the natural fit and anything
# higher is a stretch. This is what makes the positions mean something —
# before it, the deepest skater took the rear guard whoever they were.
# (forward weight, defence weight)
ROLE_AFFINITY = {
    'rear_guard': (1.75, 1.0),
    'partner': (1.75, 1.0),
    'block': (1.55, 1.0),
    'high': (1.0, 2.20),
    'support': (1.0, 1.90),
}
# Styles bend their position's affinity: a defenceman who joins the rush is
# half as reluctant to go high, one who never does will not go at all.
STYLE_AFFINITY = {
    'offensive_d': {'high': 0.45, 'support': 0.45},
    'stay_home_d': {'high': 2.50, 'support': 2.50, 'rear_guard': 0.85,
                    'block': 0.85},
}
# Playing somebody out of their position costs them a little.
OUT_OF_POSITION_PENALTY = 1.20

# --- Jersey numbers --------------------------------------------------------
# Written on the body, so the number is sized by the body rather than by the
# window: as large as fits the square inside the circle, which is about 0.71
# of its width. It is not scaled with scale_px like the lengths above,
# because the thing it has to fit is already a scaled length.
JERSEY_BOX = 0.68        # share of a skater's width the number may fill
GOALIE_JERSEY_BOX = 0.9  # a goalie is a rectangle, so nearly all of it
JERSEY_MIN_FONT = 8      # its own floor, below the menus' MIN_FONT_SIZE
# A skater is about nine pixels across at the default window, so at that
# size the number is at this floor and legible only just. It reads properly
# from a larger window, or a larger Player Radius in the settings.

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

# Short labels for the positions, and which half of the roster each belongs
# to. The kind is what the line-up and the role affinities are built on.
POSITION_LABELS = {
    'goalie': 'G',
    'center': 'C',
    'left_wing': 'LW',
    'right_wing': 'RW',
    'left_defense': 'LD',
    'right_defense': 'RD',
}
# The same positions spelled out, for the places a sentence names one.
POSITION_NAMES = {
    'goalie': 'goal',
    'center': 'centre',
    'left_wing': 'left wing',
    'right_wing': 'right wing',
    'left_defense': 'left defence',
    'right_defense': 'right defence',
}
DEFENCE_POSITIONS = frozenset(('left_defense', 'right_defense'))
# The order a line-up is read in, down the sheet: the forwards across, then
# the pair. Every list of players in the game is sorted by it, so a position
# is always found in the same place.
POSITION_ORDER = ('center', 'left_wing', 'right_wing',
                  'left_defense', 'right_defense')


def position_kind(position):
    """``'defence'`` for the two blue-liners, ``'forward'`` for the rest."""
    return 'defence' if position in DEFENCE_POSITIONS else 'forward'


def position_rank(position):
    """Where a position sorts. Anything unknown goes last, in its own order."""
    try:
        return POSITION_ORDER.index(position)
    except ValueError:
        return len(POSITION_ORDER)

# --- Customizable settings -------------------------------------------------
# (label, attribute, (minimum, maximum)) and optionally a formatter for the
# value, since the menu steps every setting by one whole number but not every
# setting reads as one. The length-based ranges scale with the window like
# their defaults do, otherwise the menu would clamp a scaled default straight
# back to an unscaled bound. Counts stay put.
def _on_off(value):
    return "On" if value else "Off"


def _seconds(value):
    return f"{value}s"


# Energy thresholds for each Auto Sub level (index = setting value).
# A tired player below the threshold is replaced by the freshest bench option
# at the same position, when one with more energy is available.
AUTO_SUB_THRESHOLDS = (0.0, 0.30, 0.45, 0.60)
_AUTO_SUB_LABELS = ("Off", "Low (30%)", "Medium (45%)", "High (60%)")


def _auto_sub_label(value):
    return _AUTO_SUB_LABELS[max(0, min(len(_AUTO_SUB_LABELS) - 1, value))]


# Time limit in whole minutes; 0 = no limit (stopwatch counts up instead).
TIME_LIMIT = 0


def _time_limit_label(value):
    return "Off" if value == 0 else f"{value} min"


SETTINGS_SPEC = (
    ("Puck Speed", 'puck_speed', (scale_int(5), scale_int(20))),
    ("Puck Radius", 'puck_radius', (scale_int(5), scale_int(20))),
    ("Player Radius", 'player_radius', (scale_int(10), scale_int(40))),
    ("Goalkeeper Height", 'goalkeeper_height', (scale_int(30), scale_int(100))),
    ("User Speed", 'user_speed', (scale_int(3), scale_int(15))),
    # The base every computer skater reads, both sides and both goalies alike.
    # Each skater's own skating rating spreads them a little either side of it.
    ("AI Speed", 'ai_speed', (scale_int(2), scale_int(12))),
    ("Blue Skill", 'skill_blue', (1, 10)),
    ("Red Skill", 'skill_red', (1, 10)),
    ("Shift Length", 'shift_length', (15, 120), _seconds),
    ("Auto Sub", 'auto_sub', (0, 3), _auto_sub_label),
    ("Time Limit", 'time_limit', (0, 20), _time_limit_label),
    ("Jersey Numbers", 'show_numbers', (0, 1), _on_off),
    ("Score Limit", 'score_limit', (1, 20)),
)

SETTINGS_RANGES = {row[1]: row[2] for row in SETTINGS_SPEC}


def setting_text(row, settings):
    """One settings-menu line: its label and its value, however that reads."""
    label, attribute, _ = row[:3]
    render = row[3] if len(row) > 3 else str
    return f"{label}: {render(getattr(settings, attribute))}"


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
        self.skill_blue = AI_SKILL
        self.skill_red = AI_SKILL
        self.shift_length = SHIFT_LENGTH
        self.auto_sub = 0
        self.time_limit = TIME_LIMIT
        self.show_numbers = 1
        self.score_limit = SCORE_LIMIT

    @property
    def max_speed(self):
        """Largest skating speed in use; the denominator for effort calculations."""
        return max(self.ai_speed, self.user_speed, 1e-6)

    def adjust(self, attribute, delta):
        """Nudge a setting by ``delta``, clamped to its allowed range."""
        low, high = SETTINGS_RANGES[attribute]
        setattr(self, attribute, max(low, min(high, getattr(self, attribute) + delta)))
