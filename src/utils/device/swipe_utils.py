import cv2
import numpy as np
from tenacity import Retrying, retry_if_result, stop_after_attempt, wait_fixed

from src.core.area import Region
from src.core.script_transform import ScriptTransform
from src.utils.device.interfaces import DeviceController
from src.utils.log import get_logger
from src.utils.ocr.extract import crop_image
from src.utils.wait_utils import wait

logger = get_logger("swipe")


def swipe_with_verification(
    device: DeviceController,
    grid_region: Region,
    transform: ScriptTransform,
    max_attempts: int = 3,
) -> bool:
    """
    Swipe with screenshot verification to ensure it actually scrolled.
    """

    for attempt in Retrying(
        stop=stop_after_attempt(max_attempts),
        wait=wait_fixed(2.5),
        retry=retry_if_result(lambda x: x is False),
    ):
        with attempt:
            # Capture before swipe
            before = device.capture_screenshot()
            if before is None:
                return False

            before_crop = crop_image(before, grid_region, transform)
            # Swipe from 80% down the grid height to 10% down the grid height
            start_y = grid_region.y + int(grid_region.height * 0.80)
            end_y = grid_region.y + int(grid_region.height * 0.10)
            swipe_x = grid_region.x + (grid_region.width // 2)

            logger.debug(
                f"[dim]swipe_with_verification: ({swipe_x},{start_y}) -> ({swipe_x},{end_y})[/dim]"
            )

            # Perform swipe
            device.swipe(swipe_x, start_y, swipe_x, end_y, duration_ms=2000)

            # Wait for animation
            wait(2.5)

            # Capture after swipe
            after = device.capture_screenshot()
            if after is None:
                return False
            after_crop = crop_image(after, grid_region, transform)

            # Verify screen changed using full grid region
            if _screens_are_different(before_crop, after_crop):
                return True

            logger.warning(
                f"[bold yellow]Swipe: [/bold yellow] Attempt {attempt.retry_state.attempt_number} failed, retrying..."
            )
            return False

    logger.error("Swipe verification failed after all retries.")
    return False


def _screens_are_different(
    before_crop: np.ndarray,
    after_crop: np.ndarray,
    threshold: float = 0.05,
) -> bool:
    """
    Compare the full grid region to detect if swipe actually changed content.
    """
    if before_crop is None or after_crop is None:
        return False

    # if shapes don't match, assume it changed (or screen resized)
    if before_crop.shape != after_crop.shape:
        return True

    # uint8 arithmetic in C: no two float64 copies of the whole grid.
    diff = cv2.absdiff(before_crop, after_crop)
    diff_ratio = float(diff.mean()) / 255.0

    logger.info(
        f"[bold yellow]Swipe: [/bold yellow] diff_ratio = {diff_ratio:.4f}  (threshold = {threshold})"
    )

    return diff_ratio > threshold


def swipe_from_slots(
    device: DeviceController,
    grid_region: Region,
    slots: list[tuple[Region, Region]],
    transform: ScriptTransform,
    max_attempts: int = 3,
) -> bool:
    """
    Swipes from the bottom of the last detected slot to the top of the first detected slot.
    """
    if not slots:
        return False

    # slots[i] = (local_reg, global_reg), both in script space
    first_slot_local = slots[0][0]  # Top-left slot (Row 0)
    last_slot_local = slots[-1][0]  # Bottom-right slot (Last Row)

    # Calculate start Y and end Y in 720p virtual script coordinates
    # Drag from last slot's bottom up to first slot's top
    start_y = round(grid_region.y + last_slot_local.bottom)
    end_y = round(grid_region.y + first_slot_local.y)

    # Swipe down the horizontal center of the grid
    swipe_x = round(grid_region.center.x)

    # Ensure coordinates stay within grid boundaries
    start_y = min(round(grid_region.bottom - 10), start_y)
    end_y = max(round(grid_region.y + 10), end_y)

    for attempt in Retrying(
        stop=stop_after_attempt(max_attempts),
        wait=wait_fixed(1.0),
        retry=retry_if_result(lambda x: x is False),
    ):
        with attempt:
            before = device.capture_screenshot()
            if before is None:
                return False

            before_crop = crop_image(before, grid_region, transform)

            # Smooth drag (1000ms kills touch momentum so it doesn't fling)
            device.swipe(swipe_x, start_y, swipe_x, end_y, duration_ms=1000)
            wait(1.5)

            after = device.capture_screenshot()
            if after is None:
                return False

            after_crop = crop_image(after, grid_region, transform)

            if _screens_are_different(before_crop, after_crop):
                return True

            logger.warning(
                f"[yellow]Swipe: [/yellow] Attempt {attempt.retry_state.attempt_number} did not move (reached bottom of inventory?)"
            )
            return False

    return False
