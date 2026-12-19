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

# The extensions a local collection may use, in the order they are preferred.
_IMAGE_SUFFIXES = (".webp", ".png", ".jpg", ".jpeg")


def artwork_root() -> Path:
    """Folder the scanner matches against."""
    return Path_Config.local_images


def _find(*parts: str) -> Path | None:
    base = artwork_root().joinpath(*parts)
    for suffix in _IMAGE_SUFFIXES:
        path = base.with_suffix(suffix)
        try:
            if path.is_file():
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


def load_artwork(path: Path | None) -> tuple[np.ndarray, np.ndarray | None] | None:
    """Decoded ``(image, alpha mask or None)`` for ``path``, or None.

    ``mtime_ns`` is part of the cache key so a replaced artwork file is not
    served from an old decode.
    """
    if path is None:
        return None
    try:
        mtime_ns = path.stat().st_mtime_ns
    except OSError:
        return None
    return _load(str(path), mtime_ns)
