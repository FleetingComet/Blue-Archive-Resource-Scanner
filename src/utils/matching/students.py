"""Identify a student from the detail screen's portrait artwork.

Order of evidence: an exact unique OCR name wins at once. Otherwise the
portrait is matched against ``student/collection/<id>.webp`` (quick pass over
every student, then a careful pass over the best few) and a confident winner
decides. Only when the picture is not confident does the OCR name decide,
fuzzy-matched against the database (the one shared name rule). The read
attack/armour badges are kept in the result as data; they never pick a
student — verified against the real data, linked Forms always share the
same badge types, so badges cannot tell them apart anyway.
"""

from dataclasses import dataclass

import numpy as np

from src.core.image import crop_image
from src.utils.data.student_matching import find_student_id, student_name_index
from src.utils.matching.artwork import student_artwork
from src.utils.matching.combat_types import extract_combat_types
from src.utils.matching.identifier import best_artwork

# Artwork pixels per script pixel, relative to the session's UI scale.
PORTRAIT_SCALE = 1.2
SCALE_SPAN = 0.25
SCALE_STEP = 0.05
# Scores below this (or a winner too close to the runner-up) fall back to OCR.
MIN_SCORE = 0.6
MIN_MARGIN = 0.05

_QUICK_PASS_SHRINK = 4
_SHORTLIST_SIZE = 5


@dataclass(frozen=True)
class StudentMatch:
    """The student the screen shows, with its confidence.

    ``student_id`` is None when neither the picture nor the name could decide.
    ``score``/``margin`` describe the picture match (both 0 when the name
    decided, ``from_name`` is then True). ``bullet_type``/``armor_type`` are the
    badge colours read from the screen, kept even when no student was found.
    """

    student_id: int | None
    score: float
    margin: float
    from_name: bool = False
    bullet_type: str | None = None
    armor_type: str | None = None


def _identify_by_image(
    roi: np.ndarray, ids: list[int], base: float
) -> tuple[float, int, float] | None:
    """Best ``(score, id, runner-up)`` at full resolution, or None."""
    found = best_artwork(
        roi,
        ids,
        student_artwork,
        base * PORTRAIT_SCALE,
        span=SCALE_SPAN,
        step=SCALE_STEP,
        shortlist=_SHORTLIST_SIZE,
        quick_shrink=_QUICK_PASS_SHRINK,
    )
    if found is None:
        return None
    return found.score, found.key, found.runner_up


def identify_student(
    image: np.ndarray,
    space,
    name: str | None = None,
) -> StudentMatch:
    """Identify the student in ``image``.

    Order: an exact unique OCR name wins at once (shared names still need the
    picture to tell dual forms apart — badges never do: linked Forms always
    share badge types in the real data); then a confident picture match; then
    the closest name. Always returns a StudentMatch; ``student_id`` is None
    when nothing could decide. Badges are returned as data only.
    """
    types = extract_combat_types(image, space)
    badges = {"bullet_type": types.bullet_type, "armor_type": types.armor_type}
    by_name, meta_by_id = student_name_index()

    def from_name(student_id: int | None) -> StudentMatch:
        return StudentMatch(student_id, 0.0, 0.0, from_name=True, **badges)

    def by_name_only() -> StudentMatch:
        student_id = find_student_id(name, by_name)
        if student_id is None:
            return StudentMatch(None, 0.0, 0.0, **badges)
        return from_name(student_id)

    # An exact name belonging to one student decides without the picture.
    # A name shared by several ids (dual forms) falls through to the picture;
    # if that is not confident, find_student_id returns the first id.
    if name and len(by_name.get(name, [])) == 1:
        return from_name(by_name[name][0])

    if image is None or not hasattr(image, "shape"):
        return by_name_only()

    roi = crop_image(
        image, space.locations.StudentSearchPattern.PORTRAIT, space.transform
    )
    if roi.size == 0:
        return by_name_only()

    by_image = _identify_by_image(roi, list(meta_by_id), space.transform.scale)
    if by_image is not None:
        best_score, best_id, runner_up = by_image
        if best_score >= MIN_SCORE and best_score - runner_up >= MIN_MARGIN:
            return StudentMatch(best_id, best_score, best_score - runner_up, **badges)

    # The picture was not sure enough: the closest name decides.
    return by_name_only()
