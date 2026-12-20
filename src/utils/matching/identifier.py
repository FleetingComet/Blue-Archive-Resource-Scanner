"""Two-pass artwork search shared by the student and item matchers.

The quick pass compares every candidate at one likely scale on a shrunk
picture; only the shortlist is then compared across the scale range at full
size. Each collection supplies its own artwork lookup and settings.
"""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from src.utils.matching.artwork import best_artwork_match
from src.utils.matching.template import scales_around, to_gray


@dataclass(frozen=True)
class ArtworkMatch[Key]:
    """The best candidate for a region, with the runner-up's score."""

    key: Key
    score: float
    runner_up: float
    scale: float

    @property
    def margin(self) -> float:
        """How far the winner is ahead of the runner-up."""
        return self.score - self.runner_up


def rank_artwork[Key](
    roi: np.ndarray,
    keys: Iterable[Key],
    artwork_for: Callable[[Key], Path | None],
    scales: list[float],
    shrink: int = 1,
) -> list[tuple[float, Key, float]]:
    """``(score, key, scale)`` per candidate, best first."""
    if shrink != 1:
        roi = cv2.resize(
            roi, None, fx=1 / shrink, fy=1 / shrink, interpolation=cv2.INTER_AREA
        )
        scales = [scale / shrink for scale in scales]

    # Convert once: every comparison would otherwise convert the same ROI.
    gray_roi = to_gray(roi)
    scored: list[tuple[float, Key, float]] = []
    for key in keys:
        match = best_artwork_match(gray_roi, artwork_for(key), scales)
        if match.found:
            scored.append((match.score, key, match.scale * shrink))
    scored.sort(key=lambda item: item[0], reverse=True)
    return scored


def best_artwork[Key](
    roi: np.ndarray,
    keys: Iterable[Key],
    artwork_for: Callable[[Key], Path | None],
    base: float,
    *,
    span: float,
    step: float,
    shortlist: int,
    quick_shrink: int = 1,
) -> ArtworkMatch[Key] | None:
    """Best candidate for ``roi``, or None when nothing matches at all."""
    keys = list(keys)
    quick = rank_artwork(
        roi, keys, artwork_for, scales_around(base, 0.0, step), shrink=quick_shrink
    )
    if not quick:
        return None

    ranked = rank_artwork(
        roi,
        [key for _, key, _ in quick[:shortlist]],
        artwork_for,
        scales_around(base, span, step),
    )
    if not ranked:
        return None

    score, key, scale = ranked[0]
    runner_up = ranked[1][0] if len(ranked) > 1 else 0.0
    return ArtworkMatch(key=key, score=score, runner_up=runner_up, scale=scale)
