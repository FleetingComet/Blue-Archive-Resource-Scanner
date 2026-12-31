from dataclasses import dataclass
from functools import partial

import cv2
import numpy as np
from rich.markup import escape

from src.constant import MAX_STUDENT_CAPTURES
from src.core.config import Config
from src.core.image import crop_image
from src.core.paths import Path_Config
from src.enums.extraction_mode import ExtractionMode
from src.locations.space import ScriptSpace
from src.services.ocr_batch import run_ocr
from src.services.workers import ReadStudent, student_ocr_worker
from src.utils.data.io import write_json
from src.utils.data.student_matching import index_students
from src.utils.data.student_skill_helper import map_student_data_to_character
from src.utils.device.interfaces import DeviceController
from src.utils.log import get_logger
from src.utils.matching import StudentMatch, identify_student
from src.utils.ocr.extract import extract_from_region
from src.utils.wait_utils import wait_until

logger = get_logger("students")

# OCR runs in slices while capturing, so a full roster is never held in memory.
_OCR_CHUNK = 25

# After tapping Next the screen switches at once, but the portrait pops in
# later (measured by background-only frames at sharpness ~10-60, loaded
# portraits ~900+). Limits for waiting on the portrait to arrive and settle.
_PORTRAIT_DIFF = 0.02
_SHARP_POP = 300.0
_SHARP_JUMP = 5.0
# Generous: a cold first load measured ~1.6s; warm pop-ins are ~0.2s.
_PORTRAIT_WAIT_S = 3.0
_PORTRAIT_POLL_S = 0.02


@dataclass
class CapturedStudent:
    """One photo taken by the scan loop, with the name and picture match read for it."""

    photo: np.ndarray
    name: str
    match: StudentMatch


def _mean_diff(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.abs(a.astype(np.int16) - b.astype(np.int16)).mean()) / 255


def _sharpness(crop: np.ndarray) -> float:
    gray = crop if crop.ndim == 2 else cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    # @see https://docs.opencv.org/5.0/tutorials/imgproc/imgtrans/laplace_operator/laplace_operator.html
    return float(cv2.Laplacian(gray, cv2.CV_64F).var())


class PortraitWait:
    """Feed it each new photo piece; it says "wait" or "ready".

    Ready means: different from the photo before Next, sharpness jumped up
    from the empty-background level (or is clearly sharp already), and two
    pieces in a row look the same.
    """

    def __init__(self, before: np.ndarray):
        self.before = before
        self.last = before
        self.first_sharp: float | None = None

    def check(self, crop: np.ndarray) -> str:
        if crop.size == 0 or crop.shape != self.before.shape:
            return "wait"
        if _mean_diff(crop, self.before) <= _PORTRAIT_DIFF:
            self.last = crop
            return "wait"
        sharp = _sharpness(crop)
        if self.first_sharp is None:
            self.first_sharp = sharp
        popped = sharp >= _SHARP_POP or sharp >= _SHARP_JUMP * self.first_sharp
        same = _mean_diff(crop, self.last) <= _PORTRAIT_DIFF
        self.last = crop
        return "ready" if same and popped else "wait"


def _wait_for_next_portrait(
    device: DeviceController, before_photo: np.ndarray, space: ScriptSpace
) -> tuple[np.ndarray | None, bool]:
    """Take photos until the next portrait settles, or time runs out.

    Returns the last photo taken and True when it settled. On timeout the
    flag is False, so the caller can say so instead of not knowing.
    """
    region = space.locations.StudentSearchPattern.PORTRAIT
    before = crop_image(before_photo, region, space.transform)
    wait = PortraitWait(before)
    last_photo: np.ndarray | None = None

    def poll() -> bool:
        nonlocal last_photo
        photo = device.capture_screenshot()
        if photo is None:
            return False
        crop = crop_image(photo, region, space.transform)
        if crop.size == 0 or crop.shape != before.shape:
            return False
        last_photo = photo
        return wait.check(crop) == "ready"

    settled = wait_until(poll, timeout=_PORTRAIT_WAIT_S, interval=_PORTRAIT_POLL_S)
    return last_photo, settled


def _student_key(student_id: int | None, name: str | None) -> int | str | None:
    """How we tell students apart: the id when we have one, else the name."""
    if student_id is not None:
        return student_id
    return name or None


def get_student_info(
    device: DeviceController,
    space: ScriptSpace,
    ocr_workers: int = 2,
) -> bool:
    # The key of the first student, used to notice that the list wrapped around.
    first_key: int | str | None = None
    # Each capture keeps the name text and picture match read for it, so the
    # OCR pass does not have to read them again.
    captures: list[CapturedStudent] = []
    captured_count = 0
    results: list[ReadStudent] = []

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
        current_key = _student_key(portrait.student_id, current_name)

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

        captures.append(CapturedStudent(photo=image, name=current_name, match=portrait))
        if len(captures) >= _OCR_CHUNK:
            flush_captures()
        logger.debug(
            f"[dim]get_student_info: captured={captured_count}, "
            f"current_name={current_name!r}[/dim]"
        )

        # Tap Next, then wait for the next portrait to pop in and settle: a
        # capture taken on the switch reads the empty background instead of
        # the student.
        next_button = space.locations.StudentInfo.BUTTONS.NEXT
        device.tap(int(next_button.x), int(next_button.y))
        image, settled = _wait_for_next_portrait(device, image, space)
        if image is None:
            logger.error("Failed to capture screenshot.")
            return False
        if not settled:
            logger.warning("Next portrait did not settle in time; taking it anyway.")

        # if Config.settings.debug and captured_count >= 5:
        #     logger.debug("get_student_info: debug mode, stopping early")
        #     break
    else:
        # The loop ran the full limit without seeing the first student again.
        logger.warning(
            f"Stopped after {MAX_STUDENT_CAPTURES} students without reaching the "
            "first one again; the list may not wrap around, or names were unreadable."
        )

    flush_captures()
    return save_read_students(results)


def save_read_students(results: list[ReadStudent]) -> bool:
    """Turn read students into the saved list: map, drop repeats, write the file.

    A repeat (same student read twice) is skipped. A student read with the
    id of a different student is kept, but without that wrong id.
    """
    if not results:
        logger.warning("⚠️ No student records extracted; keeping previous data.")
        return False

    _validate_combat_types(results)

    logger.info(
        f"[bold yellow]Extracted[/bold yellow] {len(results)} student records. Formatting & saving..."
    )

    saved: dict[str, list[dict]] = {"characters": []}
    seen_names: dict[int | str, str] = {}
    skipped = 0

    for position, read_student in enumerate(results):
        name, current_data = map_student_data_to_character(read_student.to_dict())
        logger.debug(
            f"Mapped student {name!r}: {current_data} "
            f"[dim](id={read_student.student_id!r}, score={round(read_student.score, 3)}, "
            f"from_name={read_student.from_name}, ocr_name={read_student.ocr_name!r})[/dim]"
        )
        student_id = read_student.student_id
        key = _student_key(student_id, name)
        detail = (
            f"capture #{position}, id={student_id!r}, "
            f"ocr_name={read_student.ocr_name!r}, score={round(read_student.score, 3)}, "
            f"from_name={read_student.from_name}"
        )

        if key in seen_names:
            if seen_names[key] == name:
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
                f"[yellow]{name!r} was matched to the id of {seen_names[key]!r} "
                f"({detail}); keeping it without an id[/yellow]"
            )
            saved["characters"].append({"name": name, "current": current_data})
            continue

        seen_names[key] = name
        character: dict = {"name": name, "current": current_data}
        if student_id is not None:
            character["id"] = student_id
        saved["characters"].append(character)

    if skipped:
        logger.warning(
            f"[yellow]{skipped} repeated student capture(s) skipped.[/yellow]"
        )

    write_json(Path_Config.scanned_students, saved)
    logger.info(
        f"[bold yellow]Saved[/bold yellow] "
        f"{len(saved['characters'])} students → \n"
        f":open_file_folder: [link {Path_Config.scanned_students}]"
        f"{escape(str(Path_Config.scanned_students.as_uri()))}"
    )
    return True


def ocr_captured_students(
    captures: list[CapturedStudent],
    ocr_workers: int,
    space: ScriptSpace,
) -> list[ReadStudent]:
    """Read each taken photo fully, keeping only students with a name.

    Each photo already has its name text and picture match from the scan
    loop, so the worker reuses them instead of reading them again.
    """
    worker = partial(student_ocr_worker, space=space)
    return [
        read_student
        for read_student in run_ocr(
            captures,
            lambda taken: worker(taken.photo, name=taken.name, match=taken.match),
            ocr_workers,
        )
        if read_student.name
    ]


def _validate_combat_types(results: list[ReadStudent]) -> None:
    """Warn when the badge colours on screen disagree with the student data."""
    by_id, _ = index_students()
    for read_student in results:
        student = by_id.get(read_student.student_id)
        if not student:
            continue
        for key, on_screen in (
            ("BulletType", read_student.bullet_type),
            ("ArmorType", read_student.armor_type),
        ):
            known = student.get(key)
            if on_screen and known and on_screen != known:
                logger.warning(
                    f"[yellow]Type mismatch for {student.get('name')} "
                    f"(id={read_student.student_id}): screen says {key}={on_screen}, "
                    f"data says {known}[/yellow]"
                )
