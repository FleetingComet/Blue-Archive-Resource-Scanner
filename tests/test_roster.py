import json

from src.utils.data.roster import read_scanned_students, scanned_students
from src.utils.data.student_matching import UNKNOWN_ORDER

DB = [
    {
        "id": 10098,
        "name": "Hoshino (Armed)",
        "StyleId": 0,
        "LinkedCharacterId": 10099,
        "DefaultOrder": 42,
        "School": "Abydos",
        "hasBondGear": True,
    },
    {
        "id": 10099,
        "name": "Hoshino (Armed)",
        "StyleId": 1,
        "LinkedCharacterId": 10098,
        "DefaultOrder": 42,
        "School": "Abydos",
        "hasBondGear": True,
    },
]


def _write(path_config, characters, db=DB):
    path_config.students_processed.write_text(json.dumps(db))
    path_config.final_students.write_text(json.dumps({"characters": characters}))


def _char(char_id, name="Hoshino (Armed)", **current):
    return {"id": char_id, "name": name, "current": current}


def test_alternate_style_resolves_to_base_form(path_config):
    _write(path_config, [_char(10099, star=5)])

    (record,) = read_scanned_students()

    assert record.id == "10098"
    assert record.raw_id == "10099"
    assert record.remapped is True
    assert record.name == "Hoshino (Armed)"
    assert record.meta["School"] == "Abydos"
    assert record.order == 42
    assert record.has_bond_gear is True


def test_plain_student_is_not_remapped(path_config):
    _write(path_config, [_char(10098)])

    (record,) = read_scanned_students()

    assert record.id == "10098"
    assert record.remapped is False


def test_unknown_student_passes_through_and_is_ordered_last(path_config):
    _write(path_config, [_char("99999", name="Mystery")])

    (record,) = read_scanned_students()

    assert record.id == "99999"
    assert record.name == "Mystery"
    assert record.meta == {}
    assert record.order == UNKNOWN_ORDER
    assert record.remapped is False


def test_name_only_match_uses_db_name(path_config):
    _write(path_config, [{"name": "Hoshino (Armed)", "current": {}}])

    (record,) = read_scanned_students()

    assert record.name == "Hoshino (Armed)"
    assert record.id == "10098"  # name match canonicalises to the base row


def test_stats_are_normalized_and_line_formatted(path_config):
    _write(path_config, [_char(10098, star=1, level=70)])

    (record,) = read_scanned_students()

    # 1-star locks passive and sub
    assert record.stats["passive"] == "0"
    assert record.stats["sub"] == "0"
    assert record.line.startswith("Hoshino (Armed): 1*")


def test_missing_final_file_yields_nothing(path_config):
    assert list(scanned_students()) == []
