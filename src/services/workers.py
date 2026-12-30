"""Concrete OCR workers: one screenshot in, one structured result out.

The batch plumbing that runs them lives in ``ocr_batch.py``.
"""

from dataclasses import dataclass, field
from typing import TypedDict

import numpy as np

from src.locations.space import ScriptSpace
from src.utils.data.student_matching import index_students
from src.utils.matching import StudentMatch, identify_icon, identify_student
from src.utils.ocr.extract import (
    extract_from_region,
    extract_item_name,
    extract_owned_count,
)
from src.utils.ocr.student_fields import NAME_FIELD, STUDENT_FIELDS


class ItemResult(TypedDict):
    name: str | None
    count: str | None
    icon: str | None


def item_ocr_worker(
    image: np.ndarray, grid_type: str, space: ScriptSpace
) -> ItemResult | None:
    """Worker for Equipment/Items"""
    if image is None:
        return None

    kind = "equipment" if str(grid_type).lower() == "equipment" else "item"
    name = extract_item_name(image, space, grid_type)
    match = identify_icon(image, space, kind, name=name)

    return {
        "name": name,
        "count": extract_owned_count(image, space, grid_type),
        "icon": match.icon if match else None,
    }


@dataclass
class ReadStudent:
    """One student after OCR: the read values plus what the picture match found."""

    values: dict = field(default_factory=dict)  # the STUDENT_FIELDS keys
    student_id: int | None = None
    bullet_type: str | None = None
    armor_type: str | None = None
    score: float = 0.0
    from_name: bool = False
    ocr_name: str | None = None  # name the text said, before the picture answer

    @property
    def name(self) -> str:
        return self.values.get("Name", "")

    def to_dict(self) -> dict:
        """The old plain dict, for the save helper and tests that read keys."""
        result = dict(self.values)
        result["id"] = self.student_id
        result["ocr_name"] = self.ocr_name
        result["BulletType"] = self.bullet_type
        result["ArmorType"] = self.armor_type
        result["match_score"] = round(self.score, 3)
        result["match_from_name"] = self.from_name
        return result


def _student_name(student_id: int) -> str | None:
    """Database name of a student id, if the id is known."""
    by_id, _ = index_students()
    return (by_id.get(student_id) or {}).get("name")


def student_ocr_worker(
    image: np.ndarray,
    space: ScriptSpace,
    name: str | None = None,
    match: StudentMatch | None = None,
) -> ReadStudent | None:
    """Read one saved screenshot fully: all text fields plus the picture match.

    The text fields come from ``STUDENT_FIELDS``. ``name`` and ``match`` are
    what the scan loop already read for this photo; when given, they are
    reused instead of being read a second time.
    """
    if image is None:
        return None

    transform = space.transform

    values = {}
    for student_field in STUDENT_FIELDS:
        if student_field.key == NAME_FIELD.key and name is not None:
            values[student_field.key] = name
        else:
            values[student_field.key] = extract_from_region(
                image, student_field.region(space), transform, mode=student_field.mode
            )

    if match is None:
        match = identify_student(image, space, name=values.get("Name"))

    read_name = values.get("Name")
    # The picture found the student: trust the database spelling of the name
    # over what the text read (the text can be misspelled).
    if match.student_id is not None and not match.from_name:
        values["Name"] = _student_name(match.student_id) or read_name

    return ReadStudent(
        values=values,
        student_id=match.student_id,
        bullet_type=match.bullet_type,
        armor_type=match.armor_type,
        score=match.score,
        from_name=match.from_name,
        ocr_name=read_name,
    )
