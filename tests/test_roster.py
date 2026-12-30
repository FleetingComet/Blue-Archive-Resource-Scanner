import json

from src.utils.data.roster import read_scanned_students, scanned_students
from src.utils.data.student_matching import UNKNOWN_ORDER


def _write(path_config, characters, real_student_rows):
    db = real_student_rows(10098, 10099, 10143, 10144)
    path_config.students_data.write_text(json.dumps(db))
    path_config.students_processed.write_text(json.dumps({"characters": characters}))


def _char(char_id, name="Hoshino (Armed)", **current):
    return {"id": char_id, "name": name, "current": current}


def test_alternate_style_resolves_to_base_form(path_config, real_student_rows):
    _write(
        path_config, [_char(10144, star=5)], real_student_rows
    )  # Shunling (Swimsuit)

    (record,) = read_scanned_students()

    assert record.id == "10143"
    assert record.raw_id == "10144"
    assert record.remapped is True
    assert record.name == "Shun (Swimsuit)"
    assert record.meta["School"] == "Shanhaijing"
    assert record.order == 264  # real DefaultOrder of base form 10143


def test_plain_student_is_not_remapped(path_config, real_student_rows):
    _write(path_config, [_char(10098)], real_student_rows)

    (record,) = read_scanned_students()

    assert record.id == "10098"
    assert record.remapped is False


def test_unknown_student_passes_through_and_is_ordered_last(
    path_config, real_student_rows
):
    _write(path_config, [_char("99999", name="Mystery")], real_student_rows)

    (record,) = read_scanned_students()

    assert record.id == "99999"
    assert record.name == "Mystery"
    assert record.meta == {}
    assert record.order == UNKNOWN_ORDER
    assert record.remapped is False


def test_name_only_match_uses_db_name(path_config, real_student_rows):
    _write(
        path_config,
        [{"name": "Shunling (Swimsuit)", "current": {}}],
        real_student_rows,
    )

    (record,) = read_scanned_students()

    assert record.name == "Shun (Swimsuit)"
    assert record.id == "10143"  # name match canonicalises to the base row


def test_stats_are_normalized_and_line_formatted(path_config, real_student_rows):
    _write(path_config, [_char(10098, star=1, level=70)], real_student_rows)

    (record,) = read_scanned_students()

    # 1-star locks passive and sub
    assert record.stats["passive"] == "0"
    assert record.stats["sub"] == "0"
    assert record.line.startswith("Hoshino (Armed): 1*")


def test_missing_final_file_yields_nothing(path_config):
    assert list(scanned_students()) == []
