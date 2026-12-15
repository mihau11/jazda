"""Per-player statistics collected over a match.

Tracks time on ice, goals, assists, shots on goal, puck touches, plus/minus
and goalie saves. Goal attribution follows the last two touches on the scoring
team: scorer = last touch, assister = second-to-last by a different team-mate.
"""

from collections import deque


class PlayerStats:
    __slots__ = ('toi', 'goals', 'assists', 'shots', 'touches',
                 'plus_minus', 'saves')

    def __init__(self):
        self.toi = 0.0        # time on ice, seconds (cumulative across changes)
        self.goals = 0
        self.assists = 0
        self.shots = 0        # strikes directed toward the opponent's goal
        self.touches = 0      # body contacts with the puck
        self.plus_minus = 0
        self.saves = 0        # goalie: times check_block succeeded

    @property
    def points(self):
        return self.goals + self.assists


class GameStats:
    _TOUCH_HISTORY = 6

    def __init__(self):
        self._data = {}                              # id(profile) -> (profile, PlayerStats)
        self._touch_log = deque(maxlen=self._TOUCH_HISTORY)  # (profile, team)

    def _get(self, profile):
        pid = id(profile)
        if pid not in self._data:
            self._data[pid] = (profile, PlayerStats())
        return self._data[pid][1]

    # --- recording events --------------------------------------------------

    def add_toi(self, profile, seconds):
        """Accumulate ice time for whoever is in a slot right now."""
        self._get(profile).toi += seconds

    def record_touch(self, profile, team):
        """Body contact with the puck (not a strike)."""
        self._get(profile).touches += 1
        if not self._touch_log or self._touch_log[-1][0] is not profile:
            self._touch_log.append((profile, team))

    def record_shot(self, profile, team, is_shot):
        """A successful strike; ``is_shot`` = puck aimed toward opponent net."""
        s = self._get(profile)
        if is_shot:
            s.shots += 1
        # Always log for goal attribution regardless of direction.
        if not self._touch_log or self._touch_log[-1][0] is not profile:
            self._touch_log.append((profile, team))

    def record_save(self, profile, team):
        """Goalie blocked the puck."""
        s = self._get(profile)
        s.saves += 1
        s.touches += 1
        if not self._touch_log or self._touch_log[-1][0] is not profile:
            self._touch_log.append((profile, team))

    def record_goal(self, scoring_team, on_ice_by_team):
        """Attribute a goal: +/-, scorer, assister.

        ``on_ice_by_team`` maps 'user'/'ai' to a set of profiles on the ice
        at the moment the puck crossed the line.
        """
        for team, profiles in on_ice_by_team.items():
            delta = 1 if team == scoring_team else -1
            for p in profiles:
                self._get(p).plus_minus += delta

        scorer = assister = None
        for profile, team in reversed(self._touch_log):
            if team != scoring_team:
                continue
            if scorer is None:
                scorer = profile
            elif profile is not scorer:
                assister = profile
                break

        if scorer:
            self._get(scorer).goals += 1
        if assister:
            self._get(assister).assists += 1
        self._touch_log.clear()

    # --- querying ----------------------------------------------------------

    def by_team(self, roster_user, roster_ai):
        """Return (user_rows, ai_rows) of (profile, PlayerStats), sorted by pts."""
        user_ids = {id(p) for p in roster_user.players}
        if roster_user.goalie:
            user_ids.add(id(roster_user.goalie))
        ai_ids = {id(p) for p in roster_ai.players}
        if roster_ai.goalie:
            ai_ids.add(id(roster_ai.goalie))

        user_rows, ai_rows = [], []
        for pid, (profile, s) in self._data.items():
            if pid in user_ids:
                user_rows.append((profile, s))
            elif pid in ai_ids:
                ai_rows.append((profile, s))

        def sort_key(row):
            _, s = row
            return (-s.points, -s.goals, -s.shots, -s.toi)

        user_rows.sort(key=sort_key)
        ai_rows.sort(key=sort_key)
        return user_rows, ai_rows
