import json

import pytest

from src.utils.data.processors.student import StudentProcessor
from src.utils.data.student_skill_helper import map_student_data_to_character


def test_student_matching(path_config, real_student_rows):
    students_data = real_student_rows(10010, 20027, 10024, 10100)
    owned_students = {
        "characters": [
            {
                "name": "Shiroko Terror",
                "current": {
                    "level": "81",
                    "ue_level": "40",
                    "bond": "1",
                    "ex": "1",
                    "basic": "1",
                    "passive": "0",
                    "sub": "0",
                    "gear1": "9",
                    "gear2": "9",
                    "gear3": "9",
                    "star": 5,
                    "ue": 2,
                },
            },
        ]
    }

    # Write test files
    with open(path_config.students_data, "w") as f:
        json.dump(students_data, f)

    with open(path_config.scanned_students, "w") as f:
        json.dump(owned_students, f)

    processor = StudentProcessor()
    processor.process()

    # Verify output
    with open(processor.output_file) as f:
        result = json.load(f)

    assert result["characters"][0]["name"] == students_data[-1]["name"]
    # IDs are serialized as strings so they survive as JSON object keys
    assert result["characters"][0]["id"] == "10100"  # Shiroko Terror ID
    assert result["characters"][0]["current"]["star"] == 5
    assert result["characters"][0]["current"]["ue"] == 2
    assert isinstance(result["characters"][0]["current"]["level"], str)


def test_processed_students_use_english_names_on_jp(monkeypatch, real_student_rows):
    from src.core.config import Config, GameServer

    monkeypatch.setattr(Config.settings, "server", GameServer.JP)
    processor = StudentProcessor()
    rows = real_student_rows(10010)
    students = processor.process_json(rows)
    japanese_name = rows[0]["name_jp"]
    result = processor.map_data(
        students,
        {
            "characters": [
                {"id": 10010, "name": japanese_name},
                {"name": japanese_name},
                {"name": "unknown"},
            ]
        },
    )

    assert [char["name"] for char in result["characters"]] == [
        rows[0]["name"],
        rows[0]["name"],
        "unknown",
    ]
    assert [char["id"] for char in result["characters"]] == ["10010", "10010", "N/A"]


def test_student_fields_have_one_stored_key_each():
    from src.utils.ocr.student_fields import CHARACTER_FIELDS, STUDENT_FIELDS

    current_keys = [field.current_key for field in CHARACTER_FIELDS]
    assert len(current_keys) == len(set(current_keys))
    # The name is the only field outside the stored "current" data.
    assert STUDENT_FIELDS[0].current_key is None
    assert len(STUDENT_FIELDS) == len(CHARACTER_FIELDS) + 1


def test_worker_keys_match_mapping_keys(set_game_area, monkeypatch):
    """The OCR worker and the mapping helper share one field vocabulary.

    Every key declared in ``STUDENT_FIELDS`` must be required by the mapping
    (dropping any one fails loudly), and the mapping must not read a key the
    worker lacks (the full result maps without a KeyError). Extra worker keys
    (the matched id, combat types) are not part of the mapping contract.
    """
    from src.services import workers
    from src.utils.ocr.student_fields import STUDENT_FIELDS

    space = set_game_area(1280, 720)
    monkeypatch.setattr(
        workers,
        "extract_from_region",
        lambda image, region, transform, mode=None: "",
    )

    read_student = workers.student_ocr_worker(image=object(), space=space)
    assert read_student is not None
    result = read_student.to_dict()
    map_student_data_to_character(result)  # no KeyError

    for student_field in STUDENT_FIELDS:
        partial_result = {k: v for k, v in result.items() if k != student_field.key}
        with pytest.raises(KeyError):
            map_student_data_to_character(partial_result)

    assert {"id", "BulletType", "ArmorType"} <= set(result)


def _mapped_ex(monkeypatch, student_id, name, ex, server="global"):
    from src.core.config import Config, GameServer
    from src.utils.ocr.student_fields import STUDENT_FIELDS

    monkeypatch.setattr(Config.settings, "server", GameServer(server))
    data = {field.key: "" for field in STUDENT_FIELDS}
    data["Name"] = name
    data["id"] = student_id
    data["Skill EX"] = ex
    _, current = map_student_data_to_character(data)
    return current["ex"]


def test_ex_max_text_uses_deep_consultation_ceiling_for_eligible_students(monkeypatch):
    assert _mapped_ex(monkeypatch, 10010, "Shiroko", "MAX", "jp") == 6
    assert _mapped_ex(monkeypatch, 10002, "Haruna", "MAX", "jp") == 6
    assert _mapped_ex(monkeypatch, None, "Chise", "MAX", "jp") == 6


def test_ex_max_text_stays_five_off_jp_even_for_eligible_students(monkeypatch):
    assert _mapped_ex(monkeypatch, 10010, "Shiroko", "MAX") == 5
    assert _mapped_ex(monkeypatch, 10010, "Shiroko", "MAX", "cn") == 5


def test_ex_max_text_stays_five_for_other_students(monkeypatch):
    assert _mapped_ex(monkeypatch, 10057, "Haruna (New Year)", "MAX", "jp") == 5
    assert _mapped_ex(monkeypatch, 20027, "Shiroko (Swimsuit)", "MAX", "jp") == 5
    assert _mapped_ex(monkeypatch, 10000, "Aru", "MAX", "jp") == 5


def test_ex_numeric_reads_pass_through(monkeypatch):
    assert _mapped_ex(monkeypatch, 10041, "Misaki", "Lv.6", "jp") == 6
    assert _mapped_ex(monkeypatch, 10000, "Aru", "Lv.5") == 5
