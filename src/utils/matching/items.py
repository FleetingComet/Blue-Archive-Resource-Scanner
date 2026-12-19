"""Identify an item or equipment icon from the detail panel's artwork.

The icon is matched against ``item/icon`` or ``equipment/icon`` first, without
any help. Only when that is not confident does OCR's name decide (fuzzy-matched
against the icon's database name), so tier/rarity variants that share a
silhouette still fall back to the text that read the tier number.
"""

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np

from src.core.paths import Path_Config
from src.utils.data.io import read_json_or
from src.utils.data.text_matcher import closest_key
from src.utils.matching.artwork import best_artwork_match, icon_artwork
from src.utils.matching.template import crop_region, scales_around, to_gray

# Artwork pixels per script pixel, relative to the session's UI scale.
ICON_SCALE = 0.42
SCALE_SPAN = 0.15
SCALE_STEP = 0.05
MIN_SCORE = 0.8
MIN_MARGIN = 0.01
# How well the OCR name must match a database name to be trusted.
NAME_THRESHOLD = 0.6

_KINDS = {"item": "ITEM", "equipment": "EQUIPMENT"}

# How many icons the quick first pass keeps for the full-scale re-rank.
_SHORTLIST_SIZE = 10


@dataclass(frozen=True)
class IconMatch:
    """The icon the detail panel shows, with its confidence.

    ``score`` and ``margin`` describe the picture match; both are 0 when the
    answer came from the name instead (``from_name`` is then True).
    """

    icon: str
    name: str | None
    score: float
    margin: float
    from_name: bool = False


@lru_cache(maxsize=8)
def _rows_at(path: str, mtime_ns: int) -> tuple[dict, ...]:
    return tuple(row for row in read_json_or(Path(path), []) if row.get("icon"))


def _rows(kind: str) -> list[dict]:
    """Icons of one collection (re-read when the data file changes)."""
    attr = {
        "item": Path_Config.items_data,
        "equipment": Path_Config.equipment_data,
    }[kind]
    try:
        mtime_ns = attr.stat().st_mtime_ns
    except OSError:
        return []
    return list(_rows_at(str(attr), mtime_ns))


def name_for_icon(kind: str, icon: str) -> str | None:
    """Canonical database name for an icon, if the icon is known."""
    for row in _rows(kind):
        if row["icon"] == icon:
            return row.get("name")
    return None


def _rank(roi: np.ndarray, icons: list[str], kind: str, scales: list[float]):
    """``(score, icon)`` per matching artwork, best first."""
    # Convert once: match_template would otherwise re-convert the same ROI for
    # every candidate.
    gray_roi = to_gray(roi)
    scored: list[tuple[float, str]] = []
    for icon in icons:
        match = best_artwork_match(gray_roi, icon_artwork(kind, icon), scales)
        if match.found:
            scored.append((match.score, icon))
    scored.sort(reverse=True)
    return scored


def _identify_by_image(
    roi: np.ndarray, icons: list[str], kind: str, base: float
) -> list[tuple[float, str]]:
    """``(score, icon)`` best first: every icon at one scale, then the shortlist at all scales."""
    shortlist = _rank(roi, icons, kind, scales_around(base, 0.0, SCALE_STEP))[
        :_SHORTLIST_SIZE
    ]
    if not shortlist:
        return []
    return _rank(
        roi,
        [icon for _, icon in shortlist],
        kind,
        scales_around(base, SCALE_SPAN, SCALE_STEP),
    )


def identify_icon(
    image: np.ndarray,
    space,
    kind: str = "item",
    name: str | None = None,
    *,
    threshold: float = MIN_SCORE,
    margin: float = MIN_MARGIN,
    name_threshold: float = NAME_THRESHOLD,
) -> IconMatch | None:
    """Match the detail-panel icon in ``image``.

    ``kind`` selects the icon collection (``item`` or ``equipment``). The
    picture is tried first; ``name`` is the OCR hint used only when it is not
    confident. Returns None when neither can decide.
    """
    if image is None or not hasattr(image, "shape") or kind not in _KINDS:
        return None

    rows = _rows(kind)
    if not rows:
        return None
    names_by_icon = {row["icon"]: row.get("name") for row in rows}

    region_name = _KINDS[kind]
    region = getattr(space.locations.SearchPattern, region_name).ICON
    roi = crop_region(image, region, space.transform)
    if roi.size == 0:
        return None

    scored = _identify_by_image(
        roi,
        [row["icon"] for row in rows],
        kind,
        space.transform.scale * ICON_SCALE,
    )
    if scored:
        best_score, best_icon = scored[0]
        runner_up = scored[1][0] if len(scored) > 1 else 0.0
        if best_score >= threshold and best_score - runner_up >= margin:
            return IconMatch(
                icon=best_icon,
                name=names_by_icon.get(best_icon),
                score=best_score,
                margin=best_score - runner_up,
            )

    # The picture was not sure enough: let the OCR name decide.
    icons_by_name: dict[str, list[str]] = {}
    for row in rows:
        icons_by_name.setdefault(row.get("name") or "", []).append(row["icon"])
    icons = closest_key(name, icons_by_name, name_threshold)
    if icons:
        icon = icons[0]
        return IconMatch(
            icon=icon,
            name=names_by_icon.get(icon),
            score=0.0,
            margin=0.0,
            from_name=True,
        )
    return None
