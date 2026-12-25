import pytest

from src.core.config import GameServer
from src.utils.data.stat_normalization import (
    GEAR_LEVEL_CAP,
    MAX_STATS,
    TALENT_LEVEL_CAP,
    ex_max_level,
    normalize_stats,
    parse_bond,
    skill_unlocked,
)


@pytest.mark.parametrize("value", [1, "2", 12, "100"])
def test_valid_bond_is_kept(value):
    assert normalize_stats({"bond": value})["bond"] == int(value)


@pytest.mark.parametrize("value", [-3, "abc", None, 0, "-5"])
def test_weird_bond_falls_back_to_one(value):
    assert normalize_stats({"bond": value})["bond"] == 1


def test_missing_bond_is_one():
    assert normalize_stats({})["bond"] == 1


def test_parse_bond_clamps_to_game_minimum():
    assert parse_bond(-2) == 1
    assert parse_bond(7) == 7


def test_gear_cap_collapses_impossible_readings():
    stats = normalize_stats({"gear1": "19", "gear2": "10", "gear3": "0"})

    assert int(stats["gear1"]) <= GEAR_LEVEL_CAP
    assert stats["gear2"] == "10"
    assert stats["gear3"] == "0"


def test_talent_cap_collapses_impossible_readings():
    stats = normalize_stats({"book_hp": "27", "book_atk": "25", "book_heal": "0"})

    assert int(stats["book_hp"]) <= TALENT_LEVEL_CAP
    assert stats["book_atk"] == "25"


def test_star_locking():
    one = normalize_stats({"star": 1})
    assert (one["passive"], one["sub"]) == ("0", "0")

    two = normalize_stats({"star": 2})
    assert (two["passive"], two["sub"]) == ("1", "0")

    three = normalize_stats({"star": 3})
    assert (three["passive"], three["sub"]) == ("1", "1")


def test_unique_equipment_implies_five_stars():
    assert normalize_stats({"star": 1, "ue": 2})["star"] == 5


def test_skill_unlocked_by_star():
    assert skill_unlocked("ex", 1)
    assert skill_unlocked("basic", 1)
    assert not skill_unlocked("passive", 1)
    assert skill_unlocked("passive", 2)
    assert not skill_unlocked("sub", 2)
    assert skill_unlocked("sub", 3)
    assert not skill_unlocked("gear1", 5)


def test_skill_unlocked_by_unique_equipment():
    assert skill_unlocked("passive", 1, ue=1)
    assert skill_unlocked("sub", 1, ue=1)


def test_normalization_is_idempotent():
    once = normalize_stats(
        {"star": 2, "bond": 12, "gear1": "19", "book_hp": "27", "ue": 1}
    )
    assert normalize_stats(once) == once


def test_max_stats_are_numeric():
    assert all(isinstance(value, int) for value in MAX_STATS.values())


@pytest.mark.parametrize(
    "student_id,name",
    [(10010, None), ("10002", None), (None, "Haruna"), (13001, "Chise")],
)
def test_ex_ceiling_is_six_for_deep_consultation_students(student_id, name):
    assert ex_max_level(student_id, name, server=GameServer.JP) == 6
    assert ex_max_level(student_id, name, server="jp") == 6


def test_ex_ceiling_stays_five_off_jp_even_for_eligible_students():
    assert ex_max_level(10010, "Shiroko") == 5
    assert ex_max_level(10010, "Shiroko", server=GameServer.KR) == 5


@pytest.mark.parametrize(
    "student_id,name",
    [(10057, "Haruna (New Year)"), (20027, "Shiroko (Swimsuit)"), (None, None)],
)
def test_ex_ceiling_is_five_otherwise(student_id, name):
    assert ex_max_level(student_id, name) == 5


def test_ex_level_six_survives_normalization():
    assert normalize_stats({"ex": "6"})["ex"] == "6"
