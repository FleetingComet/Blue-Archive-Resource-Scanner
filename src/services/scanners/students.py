from functools import partial

import numpy as np
from rich.markup import escape

from src.constant import MAX_STUDENT_CAPTURES
from src.core.config import Config
from src.core.paths import Path_Config
from src.enums.extraction_mode import ExtractionMode
from src.locations.space import ScriptSpace
from src.services.ocr_batch import run_ocr
from src.services.workers import student_ocr_worker
from src.utils.data.io import write_json
from src.utils.data.student_matching import index_students
from src.utils.data.student_skill_helper import map_student_data_to_character
from src.utils.device.interfaces import DeviceController
from src.utils.log import get_logger
from src.utils.matching import StudentMatch, identify_student
from src.utils.ocr.extract import extract_from_region

logger = get_logger("students")

# OCR runs in slices while capturing, so a full roster is never held in memory.
_OCR_CHUNK = 25


def get_student_info(
    device: DeviceController,
    space: ScriptSpace,
    ocr_workers: int = 2,
) -> bool:
    # The key of the first student, used to notice that the list wrapped around.
    first_key: int | str | None = None
    # Each capture keeps the name text and picture match read for it, so the
    # OCR pass does not have to read them again.
    captures: list[tuple[np.ndarray, str, StudentMatch]] = []
    captured_count = 0
    results: list[dict] = []

    def flush_captures() -> None:
        """OCR the buffered captures and release them."""
        if not captures:
            return

        try:
            results.extend(ocr_captured_students(captures, ocr_workers, space))
        finally:
            captures.clear()

    for captured_count in range(1, MAX_STUDENT_CAPTURES + 1):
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

        captures.append((image, current_name, portrait))
        if len(captures) >= _OCR_CHUNK:
            flush_captures()
        logger.debug(
            f"[dim]get_student_info: captured={captured_count}, "
            f"current_name={current_name!r}[/dim]"
        )

        # Tap Next and capture right away on the next pass: no wait for the
        # profile to redraw, so a slow redraw can read the same student twice
        # (the save step skips the repeat).
        next_button = space.locations.StudentInfo.BUTTONS.NEXT
        device.tap(int(next_button.x), int(next_button.y))

        if Config.settings.debug and captured_count >= 5:
            logger.debug("get_student_info: debug mode, stopping early")
            break
    else:
        # The loop ran the full limit without seeing the first student again.
        logger.warning(
            f"Stopped after {MAX_STUDENT_CAPTURES} students without reaching the "
            "first one again; the list may not wrap around, or names were unreadable."
        )

    flush_captures()

    if not results:
        logger.warning("⚠️ No student records extracted; keeping previous data.")
        return False

    _validate_combat_types(results)

    logger.info(
        f"[bold yellow]Extracted[/bold yellow] {len(results)} student records. Formatting & saving..."
    )

    final_data: dict[str, list[dict]] = {"characters": []}
    seen: dict[int | str, str] = {}
    skipped = 0

    for position, r in enumerate(results):
        name, current_data = map_student_data_to_character(r)
        logger.debug(
            f"Mapped student {name!r}: {current_data} "
            f"[dim](id={r.get('id')!r}, score={r.get('match_score')}, "
            f"from_name={r.get('match_from_name')}, ocr_name={r.get('ocr_name')!r})[/dim]"
        )
        student_id = r.get("id")
        key: int | str = student_id if student_id is not None else name
        detail = (
            f"capture #{position}, id={student_id!r}, "
            f"ocr_name={r.get('ocr_name')!r}, score={r.get('match_score')}, "
            f"from_name={r.get('match_from_name')}"
        )

        if key in seen:
            if seen[key] == name:
                # The same student captured twice - skip just this record.
                skipped += 1
                logger.warning(
                    f"[yellow]Skipping repeated capture of {name!r} "
                    f"({detail})[/yellow]"
                )
                continue
            # Same id, different name: keep the student, drop the bad id so
            # the name-based step downstream can still place them.
            logger.warning(
                f"[yellow]{name!r} was matched to the id of {seen[key]!r} "
                f"({detail}); keeping it without an id[/yellow]"
            )
            final_data["characters"].append({"name": name, "current": current_data})
            continue

        seen[key] = name
        entry: dict = {"name": name, "current": current_data}
        if student_id is not None:
            entry["id"] = student_id
        final_data["characters"].append(entry)

    if skipped:
        logger.warning(
            f"[yellow]{skipped} repeated student capture(s) skipped.[/yellow]"
        )

    write_json(Path_Config.scanned_students, final_data)
    logger.info(
        f"[bold yellow]Saved[/bold yellow] "
        f"{len(final_data['characters'])} students → \n"
        f":open_file_folder: [link {Path_Config.scanned_students}]"
        f"{escape(str(Path_Config.scanned_students.as_uri()))}"
    )
    return True


def ocr_captured_students(
    captures: list[tuple[np.ndarray, str, StudentMatch]],
    ocr_workers: int,
    space: ScriptSpace,
) -> list[dict]:
    """OCR the buffered captures, keeping only records with a name.

    Each capture carries the name text and picture match the capture loop
    already read, so the worker reuses them instead of reading them again.
    Always returns a list: an empty capture yields ``[]``.
    """
    worker = partial(student_ocr_worker, space=space)
    return [
        data
        for data in run_ocr(
            captures,
            lambda capture: worker(capture[0], name=capture[1], match=capture[2]),
            ocr_workers,
        )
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
                    f"[yellow]Type mismatch for {meta.get('name')} "
                    f"(id={result.get('id')}): screen says {key}={read}, "
                    f"data says {known}[/yellow]"
                )
