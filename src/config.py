"""Static configuration and the mutable runtime settings object.

Speeds and distances are expressed in pixels per *reference frame*
(1/REFERENCE_FPS of a second). The simulation advances in whole reference
frames and the loop runs as many of them as the elapsed real time is worth, so
the game plays identically at any frame rate while the numbers shown in the
settings menu stay easy to reason about.
"""

# --- Screen and timing -----------------------------------------------------
SCREEN_WIDTH = 400
SCREEN_HEIGHT = 200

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

# --- Field geometry --------------------------------------------------------
GOAL_HEIGHT = int(SCREEN_HEIGHT * 0.3)
GOAL_DEPTH = scale_int(5)
GOAL_Y_START = (SCREEN_HEIGHT - GOAL_HEIGHT) // 2
GOAL_Y_END = GOAL_Y_START + GOAL_HEIGHT
USER_GOAL_POS = (0, SCREEN_HEIGHT // 2)
AI_GOAL_POS = (SCREEN_WIDTH, SCREEN_HEIGHT // 2)
GOALKEEPER_WIDTH = scale_int(25)
GOALKEEPER_INSET = scale_int(10)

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

# --- Positional play zones -------------------------------------------------
# (x, y, width, height). The user team defends the left goal, so its attacking
# zones are the right half of the rink and vice versa.
ZONES = {
    'user': {
        'left_attack': (SCREEN_WIDTH / 2, 0, SCREEN_WIDTH / 2, SCREEN_HEIGHT / 2),
        'right_attack': (SCREEN_WIDTH / 2, SCREEN_HEIGHT / 2, SCREEN_WIDTH / 2, SCREEN_HEIGHT / 2),
        'left_defense': (0, 0, SCREEN_WIDTH / 2, SCREEN_HEIGHT / 2),
        'right_defense': (0, SCREEN_HEIGHT / 2, SCREEN_WIDTH / 2, SCREEN_HEIGHT / 2),
    },
    'ai': {
        'left_attack': (0, 0, SCREEN_WIDTH / 2, SCREEN_HEIGHT / 2),
        'right_attack': (0, SCREEN_HEIGHT / 2, SCREEN_WIDTH / 2, SCREEN_HEIGHT / 2),
        'left_defense': (SCREEN_WIDTH / 2, 0, SCREEN_WIDTH / 2, SCREEN_HEIGHT / 2),
        'right_defense': (SCREEN_WIDTH / 2, SCREEN_HEIGHT / 2, SCREEN_WIDTH / 2, SCREEN_HEIGHT / 2),
    },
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
    ("AI Speed", 'ai_speed', (scale_int(2), scale_int(12))),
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
        self.score_limit = SCORE_LIMIT

    def adjust(self, attribute, delta):
        """Nudge a setting by ``delta``, clamped to its allowed range."""
        low, high = SETTINGS_RANGES[attribute]
        setattr(self, attribute, max(low, min(high, getattr(self, attribute) + delta)))

    def team_speed(self, team):
        return self.user_speed if team == 'user' else self.ai_speed
