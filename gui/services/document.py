"""Pure document model for the Data tab's JSON files (no Tk).

When a file is processed, its stats are strings; a raw scan keeps ints. Both
forms are accepted, so edits preserve the shape the file already had.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from gui import scanner_files
from src.utils.data.io import read_json_or, write_json
from src.utils.data.stat_normalization import (
    GEAR_LEVEL_CAP,
    TALENT_LEVEL_CAP,
    normalize_stats,
)


@dataclass(frozen=True)
class Field:
    """One editable numeric-or-text value inside a record."""

    key: str
    label: str
    store: str = "str"  # how the value is written back: "str" | "int"
    minimum: int = 0
    maximum: int | None = None
    help: str = ""


PROCESSED_STUDENT_FIELDS: tuple[Field, ...] = (
    Field("level", "Level", "str", 1, 90),
    Field("star", "Star", "int", 1, 5),
    Field("ue", "UE", "int", 0, 4),
    Field("ue_level", "UE level", "str", 0, 60),
    Field("bond", "Bond", "str", 0, 100),
    Field("ex", "EX skill", "str", 0, 10),
    Field("basic", "Basic skill", "str", 0, 10),
    Field("passive", "Passive skill", "str", 0, 10),
    Field("sub", "Sub skill", "str", 0, 10),
    Field("gear1", "Gear 1", "str", 0, GEAR_LEVEL_CAP),
    Field("gear2", "Gear 2", "str", 0, GEAR_LEVEL_CAP),
    Field("gear3", "Gear 3", "str", 0, GEAR_LEVEL_CAP),
    Field("bond_gear", "Bond gear", "str", 0, 2),
    Field("book_hp", "Talent HP", "str", 0, TALENT_LEVEL_CAP),
    Field("book_atk", "Talent ATK", "str", 0, TALENT_LEVEL_CAP),
    Field("book_heal", "Talent HEAL", "str", 0, TALENT_LEVEL_CAP),
)

RAW_STUDENT_FIELDS: tuple[Field, ...] = (
    Field("level", "Level", "int", 1, 90),
    Field("star", "Star", "int", 1, 5),
    Field("ue", "UE", "int", 0, 4),
    Field("ue_level", "UE level", "int", 0, 60),
    Field("bond", "Bond", "int", 0, 100),
    Field("ex", "EX skill", "int", 0, 10),
    Field("basic", "Basic skill", "int", 0, 10),
    Field("passive", "Passive skill", "int", 0, 10),
    Field("sub", "Sub skill", "int", 0, 10),
    Field("gear1", "Gear 1", "int", 0, GEAR_LEVEL_CAP),
    Field("gear2", "Gear 2", "int", 0, GEAR_LEVEL_CAP),
    Field("gear3", "Gear 3", "int", 0, GEAR_LEVEL_CAP),
    Field("gear_bond", "Bond gear", "int", 0, 2),
    Field("talent_hp", "Talent HP", "int", 0, TALENT_LEVEL_CAP),
    Field("talent_atk", "Talent ATK", "int", 0, TALENT_LEVEL_CAP),
    Field("talent_healing", "Talent HEAL", "int", 0, TALENT_LEVEL_CAP),
)

STUDENT_KINDS = (scanner_files.STUDENTS_PROCESSED, scanner_files.STUDENTS_RAW)


def student_fields(kind: str) -> tuple[Field, ...]:
    return (
        PROCESSED_STUDENT_FIELDS
        if kind == scanner_files.STUDENTS_PROCESSED
        else RAW_STUDENT_FIELDS
    )


def read_document(path: Path) -> Any:
    """Load the JSON of one Data tab document."""
    return read_json_or(path, {})


def write_document(path: Path, doc: Any) -> None:
    """Write the JSON back in the same shape the processors produce."""
    write_json(path, doc)


def characters_of(doc: Any) -> list[dict[str, Any]]:
    """Student records of a student document (empty for other kinds)."""
    if isinstance(doc, dict) and isinstance(doc.get("characters"), list):
        return [row for row in doc["characters"] if isinstance(row, dict)]
    return []


def apply_student(
    doc: Any, index: int, name: str, values: dict[str, object], student_id: str | None
) -> None:
    """Write one edited student back into ``doc`` (in place).

    Extra keys the scanner wrote are kept; only the edited fields change.
    """
    characters = characters_of(doc)
    if not (0 <= index < len(characters)):
        return
    record = characters[index]
    record["name"] = name
    if student_id is not None:
        record["id"] = student_id
    current = record.get("current")
    if not isinstance(current, dict):
        current = {}
        record["current"] = current
    current.update(values)


def new_student(name: str, student_id: str, current: dict[str, Any]) -> dict[str, Any]:
    """A blank student record, with any missing stats defaulted by normalize_stats."""
    return {
        "id": student_id,
        "name": name,
        "current": normalize_stats(current),
    }
