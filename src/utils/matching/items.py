"""Identify an item or equipment icon from the detail panel's artwork.

The icon is matched against ``item/icon`` or ``equipment/icon`` first, without
any help. Only when that is not confident does OCR's name decide (fuzzy-matched
against the icon's database name), so tier/rarity variants that share a
silhouette still fall back to the text that read the tier number.
"""

from dataclasses import dataclass
from functools import partial

import numpy as np

from src.core.config import current_server
from src.core.image import crop_image
from src.core.paths import Path_Config
from src.utils.data.game_tables import read_table
from src.utils.data.text_matcher import closest_key
from src.utils.matching.artwork import icon_artwork
from src.utils.matching.identifier import best_artwork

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


def _rows(kind: str) -> tuple[dict, ...]:
    """Icons of one collection (re-read when the data file changes)."""
    path = {
        "item": Path_Config.items_data,
        "equipment": Path_Config.equipment_data,
    }[kind]
    return tuple(row for row in read_table(path) if row.get("icon"))


def name_for_icon(kind: str, icon: str) -> str | None:
    """Canonical database name for an icon, if the icon is known."""
    for row in _rows(kind):
        if row["icon"] == icon:
            return row.get("name")
    return None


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
    roi = crop_image(image, region, space.transform)
    if roi.size == 0:
        return None

    found = best_artwork(
        roi,
        [row["icon"] for row in rows],
        partial(icon_artwork, kind),
        space.transform.scale * ICON_SCALE,
        span=SCALE_SPAN,
        step=SCALE_STEP,
        shortlist=_SHORTLIST_SIZE,
    )
    if found is not None and found.score >= threshold and found.margin >= margin:
        return IconMatch(
            icon=found.key,
            name=names_by_icon.get(found.key),
            score=found.score,
            margin=found.margin,
        )

    # The picture was not sure enough: let the OCR name decide. The OCR name
    # is read off the configured server's client, so match its name.
    server = current_server()
    icons_by_name: dict[str, list[str]] = {}
    for row in rows:
        icons_by_name.setdefault(server.name_of(row), []).append(row["icon"])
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
