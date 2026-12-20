"""Concrete OCR workers: one screenshot in, one structured result out.

The batch plumbing that runs them lives in ``ocr_batch.py``.
"""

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


def _student_name(student_id: int) -> str | None:
    """Database name of a student id, if the id is known."""
    by_id, _ = index_students()
    return (by_id.get(student_id) or {}).get("name")


def student_ocr_worker(
    image: np.ndarray,
    space: ScriptSpace,
    name: str | None = None,
    match: StudentMatch | None = None,
):
    """Runs full student OCR on a single saved screenshot.

    The fields (and therefore the result keys) come from ``STUDENT_FIELDS``,
    the same table the mapping helper consumes. Image matching adds the
    student id and the colour-coded combat types, which the text path cannot
    read reliably.

    ``name`` and ``match`` are the name text and picture match the capture
    loop already read for this image; when given they are reused instead of
    read a second time.
    """
    if image is None:
        return None

    transform = space.transform

    result = {}
    for field in STUDENT_FIELDS:
        if field.key == NAME_FIELD.key and name is not None:
            result[field.key] = name
        else:
            result[field.key] = extract_from_region(
                image, field.region(space), transform, mode=field.mode
            )

    if match is None:
        match = identify_student(image, space, name=result.get("Name"))
    result["id"] = match.student_id
    # What the text said before the picture's answer replaced it, kept for the
    # scan loop's diagnostics (extra keys are not part of the stored data).
    result["ocr_name"] = result.get("Name")
    # The picture named the student exactly: use the database spelling of the
    # name (the OCR text is only a hint, and may be misspelled).
    if match.student_id is not None and not match.from_name:
        result["Name"] = _student_name(match.student_id) or result.get("Name")

    # Read inside identify_student: the types help tell alternate styles
    # apart, so they come back with the match instead of being read twice.
    result["BulletType"] = match.bullet_type
    result["ArmorType"] = match.armor_type
    # Confidence of the match, for the scan loop's diagnostics: a repeated id
    # with a low score means the picture was not trustworthy.
    result["match_score"] = round(match.score, 3)
    result["match_from_name"] = match.from_name

    return result
