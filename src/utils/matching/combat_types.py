"""Read a student's attack (bullet) and armour type from the badge colours.

The two badges under the portrait are colour-coded with the same palette the
HTML report and GUI use (``ATTACK_COLORS`` / ``ARMOR_COLORS``). The upper bar is
the attack type, the lower one the armour type; reading their background colour
is language-independent, unlike the labels printed on them.
"""

from dataclasses import dataclass

import cv2
import numpy as np

from src.constants.combat_colors import (
    ARMOR_COLORS,
    ATTACK_COLORS,
)
from src.core.image import crop_image
from src.utils.ocr.color_util import hex_to_bgr

# Colour distance tolerance per channel and minimum blob area in script pixels.
TOLERANCE = 14
MIN_AREA = 300


@dataclass(frozen=True)
class CombatTypes:
    """The attack and armour types read from the badges (None when unread)."""

    bullet_type: str | None
    armor_type: str | None


def _reverse(table: dict[str, str]) -> dict[str, str]:
    return {colour: label for label, colour in table.items()}


_ATTACK_BY_COLOR = _reverse(ATTACK_COLORS)
_ARMOR_BY_COLOR = _reverse(ARMOR_COLORS)


def _color_blobs(crop: np.ndarray) -> list[tuple[int, int, str]]:
    """``(y, area, colour)`` for every badge-sized colour blob in ``crop``."""
    blobs: list[tuple[int, int, str]] = []
    for hex_color in dict.fromkeys([*ATTACK_COLORS.values(), *ARMOR_COLORS.values()]):
        b, g, r = hex_to_bgr(hex_color.lstrip("#"))
        lower = np.array(
            [max(b - TOLERANCE, 0), max(g - TOLERANCE, 0), max(r - TOLERANCE, 0)]
        )
        upper = np.array(
            [min(b + TOLERANCE, 255), min(g + TOLERANCE, 255), min(r + TOLERANCE, 255)]
        )
        mask = cv2.inRange(crop, lower, upper)
        count, _, stats, _ = cv2.connectedComponentsWithStats(mask, 8)
        for index in range(1, count):
            _, y, _, _, area = stats[index]
            blobs.append((int(y), int(area), hex_color))
    return blobs


def extract_combat_types(image: np.ndarray, space) -> CombatTypes:
    """Read the attack/armour badges in ``image`` (empty when not visible)."""
    if image is None or not hasattr(image, "shape"):
        return CombatTypes(None, None)

    crop = crop_image(
        image, space.locations.StudentSearchPattern.COMBAT_TYPES, space.transform
    )
    if crop.size == 0:
        return CombatTypes(None, None)

    min_area = MIN_AREA * space.transform.scale**2
    blobs = [blob for blob in _color_blobs(crop) if blob[1] >= min_area]
    if len(blobs) < 2:
        return CombatTypes(None, None)

    # The two badge bars are the largest blobs; the upper one is the attack
    # type and the lower one the armour type.
    bars = sorted(sorted(blobs, key=lambda blob: blob[1], reverse=True)[:2])
    return CombatTypes(
        bullet_type=_ATTACK_BY_COLOR.get(bars[0][2]),
        armor_type=_ARMOR_BY_COLOR.get(bars[1][2]),
    )
