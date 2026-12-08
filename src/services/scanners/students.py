import concurrent.futures
import logging

import numpy as np
from rich.markup import escape

from src.core.config import Config
from src.core.paths import Path_Config
from src.enums.ExtractionMode import ExtractionMode
from src.locations.space import ScriptSpace
from src.services.workers import student_ocr_worker
from src.utils.data.io import write_json
from src.utils.data.student_skill_helper import map_student_data_to_character
from src.utils.device.interfaces import DeviceController
from src.utils.ocr.extract import extract_from_region

logger = logging.getLogger("BA-Scanner")


def get_student_info(
    device: DeviceController,
    space: ScriptSpace,
    ocr_workers: int = 2,
) -> bool:
    first_name = None
    iteration = 0
    captured_images: list[np.ndarray] = []

    while True:
        iteration += 1
        image = device.capture_screenshot()
        if image is None:
            logger.error("Failed to capture screenshot.")
            return False

        # Lightweight name check ONLY for loop termination
        current_name = extract_from_region(
            image,
            space.locations.StudentSearchPattern.STUDENT_NAME,
            space.transform,
            mode=ExtractionMode.NAME,
        )

        if first_name is None:
            first_name = current_name
            logger.info(
                f"[bold]First student name[/bold] set to: [cyan]{first_name}[/cyan]"
            )

        elif current_name and current_name == first_name:
            logger.info("Encountered the first student again. Ending capture loop.")
            break

        captured_images.append(image)
        logger.debug(
            f"[dim]get_student_info: iteration={iteration}, current_name={current_name!r}[/dim]"
        )

        # Tap Next
        next_button = space.locations.StudentInfo.BUTTONS.NEXT
        device.tap(int(next_button.x), int(next_button.y))
        # wait(0.5) # ?? Do I need this?

        if Config.settings.debug and iteration >= 5:
            logger.debug("[dim]get_student_info: debug mode, stopping early[/dim]")
            break

    results = process_ocr_results(captured_images, ocr_workers, space)

    logger.info(
        f"[bold yellow]Extracted[/bold yellow] {len(results)} student records. Formatting & saving..."
    )

    final_data = {"characters": []}
    seen_names = set()

    for r in results:
        name, current_data = map_student_data_to_character(r)
        if name not in seen_names:
            seen_names.add(name)
            final_data["characters"].append({"name": name, "current": current_data})
        else:
            # Duplicate hit after loop boundary (rare OCR edge case)
            break

    write_json(Path_Config.scanned_students, final_data)
    logger.info(
        f"[bold yellow]Saved[/bold yellow] "
        f"{len(final_data['characters'])} students → \n"
        f":open_file_folder: [link {Path_Config.scanned_students}]"
        f"{escape(str(Path_Config.scanned_students.as_uri()))}"
    )
    return True


def process_ocr_results(
    captured_images: list, ocr_workers: int, space: ScriptSpace
) -> dict:
    if not captured_images:
        logger.warning("⚠️ No students captured.")
        return False

    logger.info(
        f"[bold yellow]Processing[/bold yellow] {len(captured_images)} screenshots with {ocr_workers} OCR workers..."
    )

    results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=ocr_workers) as executor:
        futures = {
            executor.submit(student_ocr_worker, p, space): p for p in captured_images
        }
        for future in concurrent.futures.as_completed(futures):
            data = future.result()
            if data and data.get("Name"):
                results.append(data)

    return results
