"""Needs-review detection for scanned student records."""

from gui.services.review import student_needs_review


def _record(**overrides):
    record = {
        "id": "10000",
        "name": "Aru",
        "current": {
            "level": "90",
            "star": 5,
            "ex": "5",
            "basic": "7",
            "passive": "7",
            "sub": "10",
            "gear1": "9",
            "gear2": "9",
            "gear3": "9",
            "book_hp": "0",
            "bond_gear": "0",
        },
    }
    record["current"].update(overrides)
    return record


def test_clean_record():
    assert not student_needs_review(_record())


def test_unresolved_id():
    assert student_needs_review({"id": "N/A", "current": _record()["current"]})
    assert student_needs_review({"id": "", "current": _record()["current"]})


def test_blank_or_zero_stats():
    assert student_needs_review(_record(level=""))
    assert student_needs_review(_record(level="0"))
    assert student_needs_review(_record(star=0))
    assert student_needs_review(_record(ex="0"))
    assert student_needs_review(_record(gear2=None))


def test_unequipped_gear_is_not_suspicious():
    assert not student_needs_review(_record(gear1="0", gear2="0", gear3="0"))


def test_locked_skills_are_not_suspicious():
    assert not student_needs_review(_record(star=1, passive="0", sub="0"))
    assert not student_needs_review(_record(star=2, sub="0"))


def test_unlocked_skills_read_as_zero():
    for star in (1, 2, 3):
        assert student_needs_review(_record(star=star, ex="0"))
        assert student_needs_review(_record(star=star, basic="0"))
    assert student_needs_review(_record(star=2, passive="0"))
    assert student_needs_review(_record(star=3, sub="0"))


def test_unique_equipment_unlocks_all_skills():
    assert student_needs_review(_record(star=1, ue=1, passive="0"))
    assert student_needs_review(_record(star=1, ue=1, sub="0"))


def test_out_of_range_stats():
    assert student_needs_review(_record(level="99"))
    assert student_needs_review(_record(star=6))


def test_raw_flat_record():
    flat = {
        "id": "10000",
        "level": 80,
        "star": 4,
        "ex": 5,
        "basic": 5,
        "passive": 5,
        "sub": 5,
        "gear1": 8,
        "gear2": 8,
        "gear3": 8,
    }
    assert not student_needs_review(flat)
    assert student_needs_review({**flat, "basic": 0})
