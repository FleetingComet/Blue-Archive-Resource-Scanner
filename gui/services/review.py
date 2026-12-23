"""Spot likely OCR mistakes in scanned student records.

The scanner reads numbers off screenshots, so a blank or zero in a field the
game always fills is usually a bad read. These checks are intentionally simple:
they flag suspicious values for a human to confirm, never claim to know the
right answer.
"""

from __future__ import annotations

from collections.abc import Mapping

_SKILLS = ("ex", "basic", "passive", "sub")
_GEAR = ("gear1", "gear2", "gear3")
_UNRESOLVED_IDS = {"", "0", "none", "n/a", "na", "-"}
_MISSING_TEXT = ("", "none", "n/a")


def _as_int(value: object) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(str(value).strip())
    except ValueError:
        return None


def review_reasons(record: Mapping[str, object]) -> list[str]:
    """Short human-readable reasons a student record was flagged for review."""
    reasons: list[str] = []
    student_id = str(record.get("id") or "").strip().lower()
    if student_id in _UNRESOLVED_IDS:
        reasons.append("missing ID")

    current = record.get("current")
    stats = current if isinstance(current, Mapping) else record

    level = _as_int(stats.get("level"))
    if level is None or not 1 <= level <= 90:
        reasons.append("level")

    star = _as_int(stats.get("star"))
    if star is None or not 1 <= star <= 5:
        reasons.append("star")

    for key in _SKILLS + _GEAR:
        value = stats.get(key)
        missing = value is None or str(value).strip().lower() in _MISSING_TEXT
        # Skills start at level 1, but gear is 0 when nothing is equipped.
        if missing or (key in _SKILLS and _as_int(value) == 0):
            reasons.append(key)

    return reasons


def student_needs_review(record: Mapping[str, object]) -> bool:
    """True when a student record has a value the game would never show."""
    return bool(review_reasons(record))
