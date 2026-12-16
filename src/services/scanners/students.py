from functools import partial

import numpy as np
from rich.markup import escape

from src.constant import MAX_STUDENT_CAPTURES
from src.core.config import Config
from src.core.paths import Path_Config
from src.enums.extraction_mode import ExtractionMode
from src.locations.space import ScriptSpace
from src.services.workers import run_ocr, student_ocr_worker
from src.utils.data.io import write_json
from src.utils.data.student_matching import index_students
from src.utils.data.student_skill_helper import map_student_data_to_character
from src.utils.device.interfaces import DeviceController
from src.utils.log import get_logger
from src.utils.matching import identify_student
from src.utils.ocr.extract import extract_from_region
from src.utils.wait_utils import wait

logger = get_logger("students")


def get_student_info(
    device: DeviceController,
    space: ScriptSpace,
    ocr_workers: int = 2,
) -> bool:
    # The key of the first student, used to notice that the list wrapped around.
    first_key: int | str | None = None
    captured_images: list[np.ndarray] = []

    for _ in range(MAX_STUDENT_CAPTURES):
        image = device.capture_screenshot()
        if image is None:
            logger.error("Failed to capture screenshot.")
            return False

        # Lightweight check ONLY for loop termination. The portrait id (when
        # matching succeeds) identifies a student more precisely than the name:
        # alternate styles of one student share their name but not their id.
        current_name = extract_from_region(
            image,
            space.locations.StudentSearchPattern.STUDENT_NAME,
            space.transform,
            mode=ExtractionMode.NAME,
        )
        portrait = identify_student(image, space, name=current_name)
        current_key: int | str | None = portrait.student_id or current_name

        if first_key is None:
            # Only remember a readable key: an unreadable first student would
            # otherwise leave first_key None forever and the wrap-around check
            # below would never fire. Then the next readable student becomes
            # the anchor instead.
            if current_key:
                first_key = current_key
                logger.info(
                    f"[bold]First student[/bold] set to: [cyan]{first_key!r}[/cyan]"
                )

        elif current_key and current_key == first_key:
            logger.info("Encountered the first student again. Ending capture loop.")
            break

        captured_images.append(image)
        logger.debug(
            f"[dim]get_student_info: captured={len(captured_images)}, "
            f"current_name={current_name!r}[/dim]"
        )

        # Tap Next, then give the list time to scroll before capturing again:
        # a stale capture would read the same student twice, and if that
        # student was the first one the wrap-around check would end the loop
        # early. Scaled by the wait multipliers like every other wait.
        next_button = space.locations.StudentInfo.BUTTONS.NEXT
        device.tap(int(next_button.x), int(next_button.y))
        wait(0.5)

        if Config.settings.debug and len(captured_images) >= 5:
            logger.debug("get_student_info: debug mode, stopping early")
            break
    else:
        # The loop ran the full limit without seeing the first student again.
        logger.warning(
            f"Stopped after {MAX_STUDENT_CAPTURES} students without reaching the "
            "first one again; the list may not wrap around, or names were unreadable."
        )

    results = process_ocr_results(captured_images, ocr_workers, space)

    if not results:
        logger.warning("⚠️ No student records extracted; keeping previous data.")
        return False

    _validate_combat_types(results)

    logger.info(
        f"[bold yellow]Extracted[/bold yellow] {len(results)} student records. Formatting & saving..."
    )

    final_data: dict[str, list[dict]] = {"characters": []}
    seen_keys: set[int | str] = set()

    for r in results:
        name, current_data = map_student_data_to_character(r)
        logger.debug(f"Mapped student {name!r}: {current_data}")
        student_id = r.get("id")
        key: int | str = student_id if student_id is not None else name
        if key not in seen_keys:
            seen_keys.add(key)
            entry: dict = {"name": name, "current": current_data}
            if student_id is not None:
                entry["id"] = student_id
            final_data["characters"].append(entry)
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
) -> list[dict]:
    """OCR the captured screenshots, keeping only records with a name.

    Always returns a list: an empty capture yields ``[]`` so callers decide
    what to do instead of crashing on a falsy non-list.
    """
    worker = partial(student_ocr_worker, space=space)
    return [
        data
        for data in run_ocr(captured_images, worker, ocr_workers)
        if data.get("Name")
    ]


def _validate_combat_types(results: list[dict]) -> None:
    """Cross-check the badge colours against the identified student's data."""
    by_id, _ = index_students()
    for result in results:
        meta = by_id.get(result.get("id"))
        if not meta:
            continue
        for key in ("BulletType", "ArmorType"):
            read, known = result.get(key), meta.get(key)
            if read and known and read != known:
                logger.warning(
                    f"[yellow]Type mismatch for {meta.get('name')}: "
                    f"screen says {key}={read}, data says {known}[/yellow]"
                )
