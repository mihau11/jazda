"""Tests for the squad behind a side.

``src/roster.py`` is deliberately free of pygame, so all of this runs without
a window. What is worth pinning down is the bookkeeping the rest of the game
leans on: a player is never on the ice twice, nobody is ever lost off the
roster, and a shift costs the player who skates it.
"""

import os
import random
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from config import RATING_RANGE, SURNAMES, position_rank  # noqa: E402
from roster import Profile, blend, build_roster  # noqa: E402

FULL = ('center', 'left_defense', 'right_wing', 'right_defense', 'left_wing')
SMALL = ('center', 'left_defense')


def make_roster(slots=FULL, seed=1):
    return build_roster('user', slots, rng=random.Random(seed))


# --- building one ----------------------------------------------------------
def test_depth_follows_the_slots():
    """Three lines of the forward slots, two pairs of the defence ones."""
    roster = make_roster()
    forwards = [p for p in roster.players if p.kind == 'forward']
    defence = [p for p in roster.players if p.kind == 'defence']
    assert len(forwards) == 3 * 3   # three forward slots, three lines
    assert len(defence) == 2 * 2    # two defence slots, two pairs
    assert len(roster.on_ice) == len(FULL)
    assert len(roster.bench) == len(roster.players) - len(FULL)


def test_numbers_and_names_are_each_the_players_own():
    roster = make_roster()
    assert len({p.number for p in roster.players}) == len(roster.players)
    assert len({p.name for p in roster.players}) == len(roster.players)
    assert all(p.name in SURNAMES for p in roster.players)


def test_a_formation_that_fields_nobody_is_not_a_special_case():
    roster = make_roster(slots=())
    assert roster.players == []
    assert roster.on_ice == {}
    assert roster.bench == []
    assert not roster.needs_change(shift_length=1)
    roster.auto_change()   # must not raise


def test_a_small_formation_carries_a_small_squad():
    roster = make_roster(slots=SMALL)
    assert len(roster.players) == 3 * 1 + 2 * 1
    assert set(roster.on_ice) == set(SMALL)


def test_ratings_stay_inside_their_range():
    roster = make_roster()
    low, high = RATING_RANGE
    for profile in roster.players:
        assert all(low <= value <= high for value in profile.ratings.values())


def test_the_first_line_is_better_than_the_last():
    """Averaged over many rosters, depth really is depth."""
    def line_mean(index):
        total = []
        for seed in range(60):
            roster = build_roster('user', FULL, rng=random.Random(seed))
            total += [sum(p.ratings.values()) / len(p.ratings)
                      for p in roster.forward_lines[index]]
        return sum(total) / len(total)

    assert line_mean(0) > line_mean(2)


# --- who is on the ice -----------------------------------------------------
def test_a_swap_trades_places_and_loses_nobody():
    roster = make_roster()
    slot = 'center'
    outgoing = roster.profile_for(slot)
    incoming = roster.bench[0]

    roster.swap(slot, incoming)
    assert roster.profile_for(slot) is incoming
    assert outgoing in roster.bench
    assert len(roster.on_ice) + len(roster.bench) == len(roster.players)

    roster.swap(slot, outgoing)
    assert roster.profile_for(slot) is outgoing
    assert incoming in roster.bench


def test_a_player_is_never_on_the_ice_twice():
    """Putting somebody already playing into another slot trades the two."""
    roster = make_roster()
    winger = roster.profile_for('right_wing')
    centre = roster.profile_for('center')

    roster.assign('center', winger)
    assert roster.profile_for('center') is winger
    assert roster.profile_for('right_wing') is centre
    on_ice = list(roster.on_ice.values())
    assert len(on_ice) == len(set(id(p) for p in on_ice))


def test_rolling_a_line_changes_every_forward_and_no_defenceman():
    roster = make_roster()
    before_defence = {slot: roster.profile_for(slot)
                      for slot in ('left_defense', 'right_defense')}

    roster.apply_forward_line(1)
    assert roster.forward_line == 1
    assert set(roster.forward_lines[1]) == {
        roster.profile_for(slot)
        for slot in ('center', 'left_wing', 'right_wing')
    }
    for slot, profile in before_defence.items():
        assert roster.profile_for(slot) is profile


def test_rolling_a_pair_changes_only_the_defence():
    roster = make_roster()
    before = {slot: roster.profile_for(slot)
              for slot in ('center', 'left_wing', 'right_wing')}
    roster.apply_defence_pair(1)
    assert set(roster.defence_pairs[1]) == {
        roster.profile_for(slot) for slot in ('left_defense', 'right_defense')
    }
    for slot, profile in before.items():
        assert roster.profile_for(slot) is profile


def test_rolling_past_the_last_line_comes_round_again():
    roster = make_roster()
    roster.apply_forward_line(len(roster.forward_lines))
    assert roster.forward_line == 0


# --- the units the change screen offers ------------------------------------
def test_units_are_every_line_and_pair_with_their_state():
    roster = make_roster()
    units = roster.units()
    assert [u.name for u in units] == ['LINE 1', 'LINE 2', 'LINE 3',
                                       'PAIR 1', 'PAIR 2']
    assert [u.on_ice for u in units] == [True, False, False, True, False]

    roster.apply_forward_line(2)
    assert [u.on_ice for u in roster.units()] == [False, False, True,
                                                  True, False]


def test_a_side_with_no_defencemen_has_no_defence_pairs():
    """Not two empty ones for the change screen to offer."""
    roster = make_roster(slots=('center',))
    assert [u.name for u in roster.units()] == ['LINE 1', 'LINE 2', 'LINE 3']
    assert roster.defence_pairs == []
    assert len(roster.players) == 3


def test_a_unit_is_as_fresh_as_its_most_tired_player():
    roster = make_roster()
    line = roster.units()[1]
    for profile in line.players:
        profile.energy = 0.8
    line.players[1].energy = 0.3
    assert line.energy == pytest.approx(0.3)


def test_a_broken_line_is_still_a_line_but_is_no_longer_out():
    """A swap breaks a unit up; the unit itself does not stop existing."""
    roster = make_roster()
    roster.send_on(roster.forward_lines[1][0])   # one of line 2, out alone
    units = roster.units()
    assert units[0].on_ice is False   # line 1 is no longer wholly out
    assert units[1].on_ice is False   # nor is line 2
    assert len(units) == 5


def test_a_half_out_line_does_not_read_as_rested():
    """Two players still skating is not a rested line, whatever the rest sit."""
    roster = make_roster()
    roster.send_on(roster.forward_lines[1][0])
    units = roster.units()
    assert units[0].state == '2 out'    # line 1 kept its two wings
    assert units[1].state == '1 out'    # line 2 has its centre out
    assert units[2].state == 'rested'
    assert units[3].state == 'on ice'   # the pair is untouched


def test_sending_a_player_on_puts_them_in_their_own_position():
    roster = make_roster()
    waiting = roster.bench[0]
    incumbent = roster.profile_for(waiting.position)

    assert roster.replaces(waiting) is incumbent
    displaced = roster.send_on(waiting)

    assert displaced is incumbent
    assert roster.profile_for(waiting.position) is waiting
    assert roster.is_on_ice(waiting)
    assert incumbent in roster.bench
    # Every slot still holds somebody who plays that position.
    assert all(p.position == slot for slot, p in roster.on_ice.items())


def test_sending_on_somebody_already_out_changes_nothing():
    roster = make_roster()
    playing = roster.profile_for('center')
    before = dict(roster.on_ice)
    assert roster.replaces(playing) is playing
    roster.send_on(playing)
    assert roster.on_ice == before


def test_applying_a_unit_puts_exactly_that_unit_out():
    roster = make_roster()
    pair = roster.units()[4]
    roster.apply_unit(pair)
    assert all(roster.is_on_ice(p) for p in pair.players)
    assert roster.defence_pair == 1


def test_the_line_up_reads_in_position_order():
    """Centre out to the wings, then the pair — whatever order the slots came in."""
    roster = make_roster()
    assert roster.ice_order() == ['center', 'left_wing', 'right_wing',
                                  'left_defense', 'right_defense']
    assert set(roster.ice_order()) == set(FULL)


def test_the_bench_is_grouped_by_position_then_by_depth():
    roster = make_roster()
    bench = roster.bench
    assert [p.position for p in bench] == sorted(
        (p.position for p in bench), key=position_rank)
    centres = [p for p in bench if p.position == 'center']
    assert [p.line for p in centres] == sorted(p.line for p in centres)


def test_a_unit_is_listed_in_position_order():
    roster = make_roster()
    for unit in roster.units():
        ranks = [position_rank(p.position) for p in unit.players]
        assert ranks == sorted(ranks)


def test_a_unit_lands_in_position_however_it_is_ordered():
    """Applying a unit goes by each player's position, not their place in it."""
    roster = make_roster()
    line = roster.forward_lines[1]
    line.reverse()
    roster.apply_unit(roster.units()[1])
    assert all(roster.profile_for(p.position) is p for p in line)
    assert all(p.position == slot for slot, p in roster.on_ice.items())


# --- the goalie ------------------------------------------------------------
def test_the_goalie_is_numbered_but_never_rotates():
    roster = make_roster()
    goalie = roster.goalie
    assert goalie is not None and goalie.position == 'goalie'
    assert goalie not in roster.players
    assert goalie not in roster.bench
    assert all(goalie not in unit.players for unit in roster.units())
    # and still gets a number and a name nobody else on the side has
    numbers = {p.number for p in roster.players}
    assert goalie.number not in numbers
    assert goalie.name not in {p.name for p in roster.players}


def test_a_goalies_only_formation_still_has_a_goalie():
    roster = make_roster(slots=())
    assert roster.goalie is not None
    assert roster.players == []


# --- the shift -------------------------------------------------------------
def test_a_shift_costs_the_players_skating_it_and_rests_the_rest():
    roster = make_roster()
    out = list(roster.on_ice.values())
    bench = roster.bench
    for profile in bench:
        profile.energy = 0.5

    roster.tick(10.0, efforts={slot: 1.0 for slot in roster.on_ice})
    assert all(p.energy < 1.0 for p in out)
    assert all(p.shift_seconds == pytest.approx(10.0) for p in out)
    assert all(p.energy > 0.5 for p in bench)
    assert all(p.shift_seconds == 0.0 for p in bench)


def test_energy_is_clamped_at_both_ends():
    roster = make_roster()
    roster.tick(10_000.0, efforts={slot: 1.0 for slot in roster.on_ice})
    assert all(p.energy == 0.0 for p in roster.on_ice.values())
    roster.tick(10_000.0)   # nobody is working; the bench recovers
    assert all(p.energy <= 1.0 for p in roster.players)


def test_working_harder_costs_more():
    easy = Profile(9, 'Nurmi', 'center', 'two_way', {'stamina': 5})
    hard = Profile(10, 'Aalto', 'center', 'two_way', {'stamina': 5})
    easy.spend(30.0, effort=0.0)
    hard.spend(30.0, effort=1.0)
    assert hard.energy < easy.energy


def test_stamina_stretches_a_shift():
    weak = Profile(11, 'Salo', 'center', 'two_way', {'stamina': 1})
    strong = Profile(12, 'Niemi', 'center', 'two_way', {'stamina': 10})
    weak.spend(30.0, effort=1.0)
    strong.spend(30.0, effort=1.0)
    assert strong.energy > weak.energy


def test_a_change_is_called_for_by_the_clock_or_by_exhaustion():
    roster = make_roster()
    assert not roster.needs_change(shift_length=45)

    roster.tick(50.0)
    assert roster.needs_change(shift_length=45)

    roster.auto_change()
    assert roster.forward_line != 0
    assert all(p.shift_seconds == 0.0 for p in roster.on_ice.values())


def test_the_bench_puts_out_its_freshest_line():
    roster = make_roster()
    for profile in roster.forward_lines[1]:
        profile.energy = 0.2
    for profile in roster.forward_lines[2]:
        profile.energy = 0.9

    roster.auto_change()
    assert roster.forward_line == 2


# --- what a rating is worth ------------------------------------------------
def test_ratings_run_the_right_way():
    low, high = RATING_RANGE
    slow = Profile(1, 'Laine', 'center', 'two_way', {name: low for name in
                   ('skating', 'shooting', 'passing', 'defence', 'stamina')})
    quick = Profile(2, 'Kurri', 'center', 'two_way', {name: high for name in
                    ('skating', 'shooting', 'passing', 'defence', 'stamina')})

    assert quick.speed_factor > slow.speed_factor
    assert quick.aim_factor('shoot') < slow.aim_factor('shoot')
    assert quick.decision_factor < slow.decision_factor
    assert quick.chase_factor < slow.chase_factor   # lower cost means keener


def test_tiredness_undoes_a_rating():
    """A spent first-liner is worse than the same player fresh, at everything."""
    player = Profile(3, 'Koivu', 'center', 'two_way',
                     {'skating': 10, 'shooting': 10, 'passing': 10, 'defence': 10})
    fresh = (player.speed_factor, player.aim_factor('shoot'),
             player.decision_factor)

    player.energy = 0.0
    assert player.tiredness == 1.0
    assert player.speed_factor < fresh[0]
    assert player.aim_factor('shoot') > fresh[1]      # misses by more
    assert player.decision_factor > fresh[2]          # and thinks worse


def test_blend_reads_a_rating_between_its_ends():
    low, high = RATING_RANGE
    assert blend(low, 2.0, 1.0) == pytest.approx(2.0)
    assert blend(high, 2.0, 1.0) == pytest.approx(1.0)
    assert blend((low + high) / 2, 2.0, 1.0) == pytest.approx(1.5)
    assert blend(high + 50, 2.0, 1.0) == pytest.approx(1.0)   # clamped


# --- styles and positions --------------------------------------------------
def test_a_stay_at_home_defenceman_will_not_go_high():
    homebody = Profile(4, 'Kallio', 'left_defense', 'stay_home_d', {})
    rover = Profile(5, 'Ojala', 'left_defense', 'offensive_d', {})
    assert homebody.affinity('high') > rover.affinity('high')
    assert homebody.affinity('rear_guard') < rover.affinity('rear_guard')


def test_a_forward_is_the_natural_fit_up_ice_and_a_defenceman_at_the_back():
    winger = Profile(6, 'Lehto', 'left_wing', 'two_way', {})
    back = Profile(7, 'Nurmi', 'right_defense', 'two_way', {})
    assert winger.affinity('high') < back.affinity('high')
    assert back.affinity('rear_guard') < winger.affinity('rear_guard')


def test_playing_out_of_position_costs_something():
    winger = Profile(8, 'Aho', 'left_wing', 'two_way', {})
    assert winger.affinity('support', slot='right_defense') > \
        winger.affinity('support', slot='left_wing')
