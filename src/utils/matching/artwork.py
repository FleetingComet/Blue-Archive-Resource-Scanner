"""Local artwork lookup and decoding for image matching.

Filenames follow the SchaleDB-style asset names stored under
``Path_Config.local_images``. Decoded images are cached by path and
modification time, so a long scan reads each webp once while an edited asset is
picked up on the next call.
"""

from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

from src.core.paths import Path_Config
from src.utils.matching.template import TemplateMatch, best_match_loaded

# The extensions a local collection may use, in the order they are preferred.
_IMAGE_SUFFIXES = (".webp", ".png", ".jpg", ".jpeg")


def artwork_root() -> Path:
    """Folder the scanner matches against."""
    return Path_Config.local_images


# Found artwork paths, keyed by root + parts. Only hits are remembered, so a
# file added later is still found on the next lookup.
_found_paths: dict[tuple[str, ...], Path] = {}


def _find(*parts: str) -> Path | None:
    key = (str(artwork_root()), *parts)
    cached = _found_paths.get(key)
    if cached is not None:
        return cached
    base = artwork_root().joinpath(*parts)
    for suffix in _IMAGE_SUFFIXES:
        path = base.with_suffix(suffix)
        try:
            if path.is_file():
                _found_paths[key] = path
                return path
        except OSError:  # unreadable folder - treat as missing
            continue
    return None


def student_artwork(student_id: int | str) -> Path | None:
    """Collection portrait for a student id, if the artwork exists."""
    return _find("student", "collection", str(student_id))


def icon_artwork(kind: str, icon: str) -> Path | None:
    """Icon for an item/equipment icon name (``kind`` is ``item`` or ``equipment``)."""
    return _find(kind, "icon", icon)


# Big enough for a whole collection
# a smaller cache thrashes and re-decodes every file on every image.
@lru_cache(maxsize=1024)
def _load(path: str, mtime_ns: int) -> tuple[np.ndarray, np.ndarray | None] | None:
    image = cv2.imread(path, cv2.IMREAD_UNCHANGED)
    if image is None:
        return None
    mask = None
    if image.ndim == 3 and image.shape[2] == 4:
        mask = image[:, :, 3]
        image = image[:, :, :3]
    return image, mask


@lru_cache(maxsize=4096)
def _scaled(
    path: str, mtime_ns: int, scale: float
) -> tuple[np.ndarray, np.ndarray | None] | None:
    loaded = _load(path, mtime_ns)
    if loaded is None:
        return None
    image, mask = loaded
    if scale != 1.0:
        image = cv2.resize(
            image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA
        )
        if mask is not None:
            mask = cv2.resize(
                mask,
                (image.shape[1], image.shape[0]),
                interpolation=cv2.INTER_NEAREST,
            )
    return image, mask


def load_artwork(
    path: Path | None, scale: float = 1.0
) -> tuple[np.ndarray, np.ndarray | None] | None:
    """Decoded ``(image, alpha mask or None)`` for ``path`` at ``scale``, or None.

    ``mtime_ns`` is part of the cache key so a replaced artwork file is not
    served from an old decode. Scaled copies are cached too: a scan matches the
    same artwork at the same scales on every image.
    """
    if path is None:
        return None
    try:
        mtime_ns = path.stat().st_mtime_ns
    except OSError:
        return None
    return _scaled(str(path), mtime_ns, scale)


def best_artwork_match(
    roi: np.ndarray, path: Path | None, scales: list[float] | tuple[float, ...]
) -> TemplateMatch:
    """Best match of the artwork at ``path`` over ``scales``, reusing resizes."""
    return best_match_loaded(roi, lambda scale: load_artwork(path, scale), scales)
