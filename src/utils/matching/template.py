"""Small template-matching helpers shared by the image matchers.

All functions work on plain BGR/gray numpy images and return a score where
higher is better. Alpha masks are honoured with masked squared-difference
matching (a transparent border must not vote on the background behind it).
"""

from collections.abc import Callable
from dataclasses import dataclass

import cv2
import numpy as np


@dataclass(frozen=True)
class TemplateMatch:
    """The best scale of one template in one region."""

    score: float
    scale: float
    location: tuple[int, int] | None
    size: tuple[int, int]

    @property
    def found(self) -> bool:
        return self.location is not None and self.score > -1.0


def to_gray(image: np.ndarray) -> np.ndarray:
    """Single-channel view of an image (matching does not need colour)."""
    if image.ndim == 3:
        return cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    return image


def match_template(
    roi: np.ndarray,
    template: np.ndarray,
    mask: np.ndarray | None = None,
    scale: float = 1.0,
) -> tuple[float, tuple[int, int] | None]:
    """Match ``template`` against ``roi`` at ``scale``.

    Returns ``(score, location)`` with score in [-1, 1] (higher is better), or
    ``(-1, None)`` when the scaled template cannot fit the region.
    """
    if roi is None or template is None or roi.size == 0 or template.size == 0:
        return -1.0, None

    resized = (
        cv2.resize(template, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        if scale != 1.0
        else template
    )
    if resized.shape[0] > roi.shape[0] or resized.shape[1] > roi.shape[1]:
        return -1.0, None

    gray_roi = to_gray(roi)
    gray_template = to_gray(resized)

    if mask is not None:
        binary = (
            cv2.resize(
                mask,
                (resized.shape[1], resized.shape[0]),
                interpolation=cv2.INTER_NEAREST,
            )
            if scale != 1.0
            else mask
        )
        binary = (binary > 127).astype(np.uint8) * 255
        if not binary.any():
            return -1.0, None
        result = cv2.matchTemplate(
            gray_roi, gray_template, cv2.TM_SQDIFF_NORMED, mask=binary
        )
        # Masked matching can produce NaN/inf on uniform patches.
        result = np.nan_to_num(result, nan=1.0, posinf=1.0, neginf=1.0)
        min_val, _, min_loc, _ = cv2.minMaxLoc(result)
        return 1.0 - float(min_val), min_loc

    result = cv2.matchTemplate(gray_roi, gray_template, cv2.TM_CCOEFF_NORMED)
    _, max_val, _, max_loc = cv2.minMaxLoc(result)
    return float(max_val), max_loc


def best_match(
    roi: np.ndarray,
    template: np.ndarray,
    mask: np.ndarray | None = None,
    scales: list[float] | tuple[float, ...] = (1.0,),
) -> TemplateMatch:
    """Best-scoring scale of ``template`` in ``roi``."""
    best = TemplateMatch(-1.0, scales[0] if scales else 1.0, None, (0, 0))
    for scale in scales:
        score, location = match_template(roi, template, mask, scale)
        if score > best.score:
            height = int(template.shape[0] * scale)
            width = int(template.shape[1] * scale)
            best = TemplateMatch(score, scale, location, (width, height))
    return best


def best_match_loaded(
    roi: np.ndarray,
    load: Callable[[float], tuple[np.ndarray, np.ndarray | None] | None],
    scales: list[float] | tuple[float, ...],
) -> TemplateMatch:
    """Best match where ``load(scale)`` supplies the ``(template, mask)``.

    Same result as :func:`best_match`, but the caller decides how a scaled
    template is obtained - so it can be cached instead of resized for every
    comparison.
    """
    best = TemplateMatch(-1.0, scales[0] if scales else 1.0, None, (0, 0))
    for scale in scales:
        loaded = load(scale)
        if loaded is None:
            continue
        template, mask = loaded
        score, location = match_template(roi, template, mask)
        if score > best.score:
            best = TemplateMatch(
                score, scale, location, (template.shape[1], template.shape[0])
            )
    return best


def scales_around(center: float, span: float, step: float) -> list[float]:
    """Scales in ``[center - span, center + span]``, clamped to positive values."""
    start = max(0.05, center - span)
    stop = center + span
    return [round(float(value), 4) for value in np.arange(start, stop + step / 2, step)]


def crop_region(image: np.ndarray, region, transform) -> np.ndarray:
    """Crop a script-space region out of a device-space image.

    Kept here (instead of importing the OCR package) so the matchers stay a
    self-contained utility; the arithmetic is the same as ``crop_image``.
    """
    device = transform.to_device_region(region)
    height, width = image.shape[:2]
    x1 = max(0, min(width, int(device.x)))
    x2 = max(0, min(width, int(device.right)))
    y1 = max(0, min(height, int(device.y)))
    y2 = max(0, min(height, int(device.bottom)))
    return image[y1:y2, x1:x2]
