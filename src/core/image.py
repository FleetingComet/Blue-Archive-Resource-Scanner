"""Cutting a script-space region out of a device-space image."""

import numpy as np

from src.core.area import Region
from src.core.script_transform import ScriptTransform


def crop_image(
    image: np.ndarray, region: Region, transform: ScriptTransform
) -> np.ndarray:
    """The part of ``image`` covered by ``region`` (a view, clamped to the image)."""
    device = transform.to_device_region(region)
    height, width = image.shape[:2]
    x1 = max(0, min(width, int(device.x)))
    x2 = max(0, min(width, int(device.right)))
    y1 = max(0, min(height, int(device.y)))
    y2 = max(0, min(height, int(device.bottom)))
    return image[y1:y2, x1:x2]
