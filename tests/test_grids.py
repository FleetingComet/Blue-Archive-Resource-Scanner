import cv2
import numpy as np
import pytest

from src.core.area import Region, Size
from src.core.script_transform import ScriptTransform
from src.services.scanners.grids import process_grid


def _grid_image() -> np.ndarray:
    """Slot-coloured field with one 150x120 item hole at (30, 30)."""
    image = np.full((800, 800, 3), (0xD4, 0xCF, 0xC4), dtype=np.uint8)
    cv2.rectangle(image, (30, 30), (179, 149), (0, 0, 0), thickness=-1)
    return image


def test_process_grid_returns_script_space_slots():
    transform = ScriptTransform.for_screen(Size(1280, 720))
    grid_region = Region(100, 200, 400, 400)

    slots = process_grid(_grid_image(), grid_region, transform)

    assert len(slots) == 1
    local, global_ = slots[0]
    # padding of 5 device px on each side, identity scale
    assert local == Region(35, 35, 140, 110)
    assert global_ == Region(135, 235, 140, 110)


def test_process_grid_global_region_is_tappable_script_space():
    """A slot's global region must convert back to the real device pixel once."""
    transform = ScriptTransform.for_screen(Size(2400, 1080))
    grid_region = Region(100, 200, 400, 400)

    slots = process_grid(_grid_image(), grid_region, transform)

    assert len(slots) == 1
    local, global_ = slots[0]

    # Local offsets are device pixels scaled down into script space...
    assert local.x == pytest.approx((30 + int(5 * transform.scale)) / transform.scale)

    # ...and device.tap() converts global script coordinates exactly once.
    device_x, device_y = transform.to_device(global_.x, global_.y)
    grid_device_x, grid_device_y = transform.to_device(grid_region.x, grid_region.y)
    assert device_x == grid_device_x + 30 + int(5 * transform.scale)
    assert device_y == grid_device_y + 30 + int(5 * transform.scale)
