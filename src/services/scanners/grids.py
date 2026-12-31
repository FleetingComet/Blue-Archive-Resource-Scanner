from functools import partial

import cv2
import numpy as np

from src.core.area import Region
from src.core.config import Config
from src.core.paths import Path_Config
from src.core.script_transform import ScriptTransform
from src.enums.screen import Screen
from src.locations.space import ScriptSpace
from src.services.ocr_batch import run_ocr
from src.services.workers import item_ocr_worker
from src.utils.data.io import read_json_or, write_json
from src.utils.device.interfaces import DeviceController
from src.utils.device.swipe_utils import swipe_from_slots
from src.utils.log import get_logger
from src.utils.matching.items import name_for_icon
from src.utils.ocr.color_util import retain_colors
from src.utils.ocr.extract import crop_image
from src.utils.ocr.text_util import normalize_value
from src.utils.wait_utils import wait

logger = get_logger("grids")


def item_grid(
    device: DeviceController,
    space: ScriptSpace,
    grid_type: str = Screen.EQUIPMENT,
    ocr_workers: int = 2,
) -> bool:
    """
    Capture a screenshot from the device and perform the ocr.
    Scan the item/equipment grid by clicking item by item, then process them using ocr.

    Flow per loop:
      1. Capture fresh grid screenshot (once per scroll, reused for item slot detection)
      2. Click item slot -> detail panel updates (the left side)
      3. If item slot is empty -> end of inventory (items are always packed left-to-right)
      4. Capture detail screenshot

    and then:
    5. Extract name and owned count
    6. Save extracted texts to a file

    After all cols in a row -> advance to next row.
    After all rows in a page -> swipe.

    Termination:
      - swipe_with_verification returns False (no scroll = truly at end)

    Args:
        device (DeviceController): Platform-agnostic device controller
        grid_type (str, optional): Identifier for what "Region" to use. Defaults to "Equipment".
        ocr_workers (int, optional): How many cpu to use. Defaults to max(1, (os.cpu_count() or 4) - 1).

    Returns:
        bool: returns True if the process is completed, False otherwise.
    """

    grid_region = (
        space.locations.SearchPattern.EQUIPMENT.GRID
        if grid_type == Screen.EQUIPMENT
        else space.locations.SearchPattern.ITEM.GRID
    )

    captured_images: list[np.ndarray] = []
    results: dict[str, int] = {}

    while True:
        screenshot = device.capture_screenshot()

        if screenshot is None:
            logger.error("Failed to capture grid screenshot.")
            return False

        grid = crop_image(
            screenshot,
            grid_region,
            space.transform,
        )

        slots = process_grid(grid, grid_region, space.transform)

        logger.debug(f"item_grid: found {len(slots)} slots")

        # If no items are found at all, we're done
        if not slots:
            break

        for i, (_local_reg, global_reg) in enumerate(slots):
            if Config.settings.debug and i >= 5:
                break  # skip for debug

            point = global_reg.random_point(3)

            device.tap(int(point.x), int(point.y))
            wait(0.2)
            detail_img = device.capture_screenshot()

            if detail_img is not None:
                captured_images.append(detail_img)

        # OCR this page now and release its screenshots: a full inventory
        # would otherwise sit in memory until the very end.
        for name, count in ocr_captured_items(
            captured_images, grid_type, ocr_workers, space
        ).items():
            results.setdefault(name, count)
        captured_images.clear()

        # Swipe
        if not swipe_from_slots(device, grid_region, slots, space.transform):
            logger.info("Reached the bottom of the inventory. Done!")
            break

        wait(1.5)

    if results:
        logger.info(
            f"Found {len(results)} unique items. Writing to {Path_Config.scanned_counts}..."
        )

        existing = read_json_or(Path_Config.scanned_counts, {})
        existing.update(results)
        write_json(Path_Config.scanned_counts, existing)

    return True


def process_grid(
    image: np.ndarray, grid_region: Region, transform: ScriptTransform
) -> list[tuple[Region, Region]]:
    """
    Detects slot boxes in image.
    Returns list of (local_region, global_region) tuples.

    Args:
        image (np.ndarray): cropped grid image (device pixels)
        grid_region (Region): grid's region in script space
        transform (ScriptTransform): script <-> device mapping for this screen

    Returns:
        local_region: script-space region relative to grid.
        global_region: script-space region relative to screen (used for tapping).
    """
    # scale = transform.scale

    hex_colors = ["c4cfd4"]
    crop_img, _ = retain_colors(image, hex_colors, tolerance=15)
    gray = cv2.cvtColor(crop_img, cv2.COLOR_BGR2GRAY)
    _, thresh = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)

    # Clear the top and bottom 2 border pixels to prevent border bridging
    thresh[:2, :] = 0
    thresh[-2:, :] = 0

    contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    min_w = int(transform.to_device_length(80))
    min_h = int(transform.to_device_length(70))

    valid_boxes = []

    for contour in contours:
        x, y, w, h = cv2.boundingRect(contour)
        aspect = float(w) / max(1, h)

        # Ignore tiny noise, oversized outer borders, and cut-off bottom rows
        if (w >= min_w) and (h >= min_h) and (0.8 <= aspect <= 1.4):
            valid_boxes.append((x, y, w, h))
            # cv2.rectangle(image, (x, y), (x + w, y + h), (0, 255, 0), 1)

    # Group boxes whose Y centers are within half a box height of each other
    valid_boxes.sort(key=lambda b: b[1])  # sort by Y first
    rows: list[list[tuple[int, int, int, int]]] = []
    row_threshold = int(transform.to_device_length(25))

    for box in valid_boxes:
        placed = False
        box_y_center = box[1] + box[3] // 2
        for row in rows:
            row_y_center = row[0][1] + row[0][3] // 2
            if abs(box_y_center - row_y_center) < row_threshold:
                row.append(box)
                placed = True
                break
        if not placed:
            rows.append([box])

    # Sort each row horizontally (Left -> Right) and flatten
    sorted_boxes = []
    for row in rows:
        row.sort(key=lambda b: b[0])
        sorted_boxes.extend(row)

    logger.debug(
        f"{__name__}: Found {len(sorted_boxes)} item boxes across {len(rows)} rows."
    )
    slots = []
    padding = int(transform.to_device_length(5))

    for x, y, w, h in sorted_boxes:

        local_reg = Region(
            x=transform.to_script_length(x + padding),
            y=transform.to_script_length(y + padding),
            width=transform.to_script_length(w - (padding * 2)),
            height=transform.to_script_length(h - (padding * 2)),
        )

        global_reg = Region(
            x=grid_region.x + local_reg.x,
            y=grid_region.y + local_reg.y,
            width=local_reg.width,
            height=local_reg.height,
        )

        slots.append((local_reg, global_reg))

    return slots


def ocr_captured_items(
    captured_images: list, grid_type: str, ocr_workers: int, space: ScriptSpace
) -> dict:
    """
    OCRs the captured detail screenshots into a ``{name: count}`` mapping.

    Malformed counts are logged and skipped; duplicate names keep the first
    result, since the batch returns results in submission order.
    """
    worker = partial(item_ocr_worker, grid_type=grid_type, space=space)
    kind = "equipment" if str(grid_type).lower() == "equipment" else "item"

    results = {}
    for result in run_ocr(captured_images, worker, ocr_workers):
        name, count = result["name"], result["count"]

        # The matched icon names the item exactly; OCR's spelling is only a
        # fallback (and the key downstream processors fuzzy-match on).
        icon = result.get("icon")
        if icon:
            name = name_for_icon(kind, icon) or name

        if not (name and count):
            continue

        parsed = normalize_value(count, default=None)

        if parsed is None:
            logger.info(
                f"[Scanner] result -> name={name!r}, count={count!r}, parsed={parsed!r}"
            )
            # Skip malformed counts
            continue

        results.setdefault(name, parsed)

    return results
