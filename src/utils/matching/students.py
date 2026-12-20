"""Identify a student from the detail screen's portrait artwork.

The portrait is matched against ``student/collection/<id>.webp`` first, without
any help: at half resolution every student is compared, the best ones are
re-ranked at full resolution. Only when that is not confident do the combat
types and the OCR name decide: the name picks similar students (fuzzy-matched
against ``students_processed``) and the read attack/armour types keep only
those that can be the student on screen.
"""

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

from src.core.paths import Path_Config
from src.utils.data.io import read_json_or
from src.utils.data.text_matcher import closest_candidates
from src.utils.matching.artwork import best_artwork_match, student_artwork
from src.utils.matching.combat_types import extract_combat_types
from src.utils.matching.template import (
    TemplateMatch,
    crop_region,
    scales_around,
    to_gray,
)

# Artwork pixels per script pixel, relative to the session's UI scale.
PORTRAIT_SCALE = 1.2
SCALE_SPAN = 0.25
SCALE_STEP = 0.05
# Scores below this (or a winner too close to the runner-up) fall back to OCR.
MIN_SCORE = 0.6
MIN_MARGIN = 0.05
# How well the OCR name must match a database name to be trusted.
NAME_THRESHOLD = 0.6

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


@lru_cache(maxsize=4)
def _student_index_at(
    path: str, mtime_ns: int
) -> tuple[dict[str, list[int]], dict[int, dict]]:
    rows = read_json_or(Path(path), [])
    by_name: dict[str, list[int]] = {}
    meta_by_id: dict[int, dict] = {}
    for row in rows:
        try:
            student_id = int(row.get("id"))
        except (TypeError, ValueError):
            continue
        by_name.setdefault(row.get("name") or "", []).append(student_id)
        meta_by_id[student_id] = row
    return by_name, meta_by_id


def _student_index() -> tuple[dict[str, list[int]], dict[int, dict]]:
    """Database rows indexed by exact name and by id (re-read when it changes)."""
    path = Path_Config.students_data
    try:
        mtime_ns = path.stat().st_mtime_ns
    except OSError:
        return {}, {}
    return _student_index_at(str(path), mtime_ns)


def _type_fits(meta: dict, bullet_type: str | None, armor_type: str | None) -> bool:
    """Whether a database row can be the student whose badges we read.

    An unread badge (None) never excludes, and neither does a row that is
    missing that field - only a known value that differs does.
    """
    for read, key in ((bullet_type, "BulletType"), (armor_type, "ArmorType")):
        known = meta.get(key)
        if read and known and read != known:
            return False
    return True


def _ids_by_name(
    name: str | None,
    by_name: dict[str, list[int]],
    meta_by_id: dict[int, dict],
    bullet_type: str | None,
    armor_type: str | None,
    threshold: float,
) -> list[int]:
    """Name-similar ids, widened and narrowed by the combat types.

    Alternate styles share one name (Wakamo / Wakamo (Swimsuit)), so the types
    are what tells them apart: when the badges are read, every student whose
    row fits them joins the candidates, and rows that fit more badges rank
    first. The name still breaks ties between equally fitting rows.
    """
    if not name:
        return []
    ordered: list[int] = []
    for matched in closest_candidates(
        name, by_name.keys(), limit=5, threshold=threshold
    ):
        ordered.extend(by_name.get(matched, []))
    ordered = list(dict.fromkeys(ordered))
    if not ordered or (bullet_type is None and armor_type is None):
        return ordered

    # The badges can point at a student the name is not similar to at all
    # ("Wakamo .?," vs "Wakamo (Swimsuit)"), so consider every fitting row.
    fitting = [
        student_id
        for student_id, meta in meta_by_id.items()
        if _type_fits(meta, bullet_type, armor_type)
    ]
    if not fitting:
        # Badge colours can be misread: never lose the name's answer to them.
        return ordered

    def agreement(student_id: int) -> int:
        meta = meta_by_id.get(student_id, {})
        return int(meta.get("BulletType") == bullet_type) + int(
            meta.get("ArmorType") == armor_type
        )

    # The name's own order is the tie-break after the badges: sorting these by
    # the database's row order would let a lookalike name ("Akane" for
    # "Ayane") win just because its id comes first in the file.
    name_rank = {student_id: rank for rank, student_id in enumerate(ordered)}
    named = [student_id for student_id in fitting if student_id in name_rank]
    named.sort(key=lambda student_id: (-agreement(student_id), name_rank[student_id]))
    rest = sorted(
        (student_id for student_id in fitting if student_id not in name_rank),
        key=lambda student_id: (agreement(student_id), -student_id),
        reverse=True,
    )
    return named + rest


def _rank(
    roi: np.ndarray, ids: list[int], scales: list[float], shrink: int = 1
) -> list[tuple[float, int, float]]:
    """``(score, id, scale)`` per matching artwork, best first."""
    if shrink != 1:
        roi = cv2.resize(
            roi, None, fx=1 / shrink, fy=1 / shrink, interpolation=cv2.INTER_AREA
        )
        scales = [scale / shrink for scale in scales]

    # Convert once: match_template would otherwise re-convert the same ROI for
    # every candidate.
    gray_roi = to_gray(roi)
    scored: list[tuple[float, int, float]] = []
    for student_id in ids:
        match: TemplateMatch = best_artwork_match(
            gray_roi, student_artwork(student_id), scales
        )
        if match.found:
            scored.append((match.score, student_id, match.scale * shrink))
    scored.sort(reverse=True)
    return scored


def _identify_by_image(
    roi: np.ndarray, ids: list[int], base: float
) -> tuple[float, int, float] | None:
    """Best ``(score, id, scale)`` at full resolution, or None.

    Every id is first compared at half resolution with a single scale; only
    the shortlist is then compared at full resolution across the scale span.
    """
    shortlist = _rank(
        roi,
        ids,
        scales_around(base * PORTRAIT_SCALE, 0.0, SCALE_STEP),
        shrink=_QUICK_PASS_SHRINK,
    )[:_SHORTLIST_SIZE]
    if not shortlist:
        return None

    ranked = _rank(
        roi,
        [student_id for _, student_id, _ in shortlist],
        scales_around(base * PORTRAIT_SCALE, SCALE_SPAN, SCALE_STEP),
    )
    if not ranked:
        return None
    best_score, best_id, best_scale = ranked[0]
    runner_up = ranked[1][0] if len(ranked) > 1 else 0.0

    # Refine the winner's scale at full resolution.
    refined = best_artwork_match(
        to_gray(roi), student_artwork(best_id), scales_around(best_scale, 0.08, 0.02)
    )
    if refined.found and refined.score > best_score:
        best_score = refined.score
    return best_score, best_id, runner_up


def identify_student(
    image: np.ndarray,
    space,
    name: str | None = None,
    *,
    threshold: float = MIN_SCORE,
    margin: float = MIN_MARGIN,
    name_threshold: float = NAME_THRESHOLD,
) -> StudentMatch:
    """Identify the student in ``image``: picture first, then name + types.

    Always returns a StudentMatch; ``student_id`` is None when nothing could
    decide. ``name`` is the OCR hint, used only when the picture is not
    confident (low score or a winner too close to the runner-up), together
    with the attack/armour types read from the badges.
    """
    types = extract_combat_types(image, space)
    fallback = StudentMatch(
        None, 0.0, 0.0, bullet_type=types.bullet_type, armor_type=types.armor_type
    )
    if image is None or not hasattr(image, "shape"):
        return fallback

    roi = crop_region(
        image, space.locations.StudentSearchPattern.PORTRAIT, space.transform
    )
    if roi.size == 0:
        return fallback

    by_name, meta_by_id = _student_index()

    by_image = _identify_by_image(roi, list(meta_by_id), space.transform.scale)
    if by_image is not None:
        best_score, best_id, runner_up = by_image
        # Don't trust a picture match that contradicts the atk/armor colours
        if (
            best_score >= threshold
            and best_score - runner_up >= margin
            and _type_fits(
                meta_by_id.get(best_id, {}), types.bullet_type, types.armor_type
            )
        ):
            return StudentMatch(
                best_id,
                best_score,
                best_score - runner_up,
                bullet_type=types.bullet_type,
                armor_type=types.armor_type,
            )

    # The picture was not sure enough: the name picks, the types narrow it.
    ids = _ids_by_name(
        name,
        by_name,
        meta_by_id,
        types.bullet_type,
        types.armor_type,
        name_threshold,
    )
    if ids:
        return StudentMatch(
            ids[0],
            0.0,
            0.0,
            from_name=True,
            bullet_type=types.bullet_type,
            armor_type=types.armor_type,
        )
    return fallback
