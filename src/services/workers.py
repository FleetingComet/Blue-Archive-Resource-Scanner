import concurrent.futures
import traceback
from collections.abc import Callable
from dataclasses import dataclass
from typing import TypedDict

import numpy as np

from src.core.run_control import run_control
from src.locations.space import ScriptSpace
from src.utils.data.student_matching import index_students
from src.utils.log import get_logger
from src.utils.matching import StudentMatch, identify_icon, identify_student
from src.utils.ocr.extract import (
    extract_from_region,
    extract_item_name,
    extract_owned_count,
)
from src.utils.ocr.student_fields import NAME_FIELD, STUDENT_FIELDS

logger = get_logger("workers")


class ItemResult(TypedDict):
    name: str | None
    count: str | None
    icon: str | None


@dataclass(frozen=True)
class OcrResult[T]:
    """What happened to one image of a batch.

    Either ``data`` holds what the worker found, or both ``data`` and
    ``error`` are empty (it found nothing), or ``error`` holds the traceback
    of the failure.
    """

    index: int
    data: T | None = None
    error: str | None = None

    def __post_init__(self):
        if self.data is not None and self.error is not None:
            raise ValueError("A result cannot carry both data and an error")

    @property
    def failed(self) -> bool:
        return self.error is not None


def run_ocr_batch[Image, T](
    images: list[Image],
    worker: Callable[[Image], T | None],
    ocr_workers: int = 2,
) -> list[OcrResult[T]]:
    """Run ``worker`` over ``images`` in a thread pool.

    Returns one result per image, in the order the images were given, so a
    given input always produces the same output and a short list can never
    be mistaken for success: "found nothing" and "failed" are different
    results (see ``OcrResult``).

    Args:
        images: captured images to process.
        worker: pure per-image function, e.g. a partial of an OCR worker.
        ocr_workers: size of the thread pool.

    Returns:
        list[OcrResult[T]]: one result per image, in input order.
    """
    if not images:
        return []

    logger.info(f"Processing {len(images)} images with {ocr_workers} OCR workers...")

    results: list[OcrResult[T]] = []

    with concurrent.futures.ThreadPoolExecutor(max_workers=ocr_workers) as executor:
        futures = [executor.submit(worker, image) for image in images]

        # Iterate in submission order (not as_completed) for determinism.
        for index, future in enumerate(futures):
            run_control.check()  # a pause holds collection here
            try:
                data = future.result()
            except Exception:  # noqa: BLE001
                error = traceback.format_exc()
                logger.error(f"OCR worker failed on image {index}:\n{error}")
                results.append(OcrResult(index=index, error=error))
            else:
                results.append(OcrResult(index=index, data=data))
            finally:
                futures[index] = None

    return results


def successful_results[T](results: list[OcrResult[T]]) -> list[T]:
    """The data that was actually found, in input order.

    Empty and failed results are dropped; callers that need more (e.g. key
    filtering) refine this list.
    """
    return [data for result in results if (data := result.data) is not None]


def run_ocr[Image, T](
    images: list[Image],
    worker: Callable[[Image], T | None],
    ocr_workers: int = 2,
) -> list[T]:
    """Run a batch and keep only its successful results (the common case)."""
    return successful_results(run_ocr_batch(images, worker, ocr_workers))


def item_ocr_worker(
    image: np.ndarray, grid_type: str, space: ScriptSpace
) -> ItemResult | None:
    """Worker for Equipment/Items"""
    if image is None:
        return None

    kind = "equipment" if str(grid_type).lower() == "equipment" else "item"
    name = extract_item_name(image, space, grid_type)
    match = identify_icon(image, space, kind, name=name)

    return {
        "name": name,
        "count": extract_owned_count(image, space, grid_type),
        "icon": match.icon if match else None,
    }


def _student_name(student_id: int) -> str | None:
    """Database name of a student id, if the id is known."""
    by_id, _ = index_students()
    return (by_id.get(student_id) or {}).get("name")


def student_ocr_worker(
    image: np.ndarray,
    space: ScriptSpace,
    name: str | None = None,
    match: StudentMatch | None = None,
):
    """Runs full student OCR on a single saved screenshot.

    The fields (and therefore the result keys) come from ``STUDENT_FIELDS``,
    the same table the mapping helper consumes. Image matching adds the
    student id and the colour-coded combat types, which the text path cannot
    read reliably.

    ``name`` and ``match`` are the name text and picture match the capture
    loop already read for this image; when given they are reused instead of
    read a second time.
    """
    if image is None:
        return None

    transform = space.transform

    result = {}
    for field in STUDENT_FIELDS:
        if field.key == NAME_FIELD.key and name is not None:
            result[field.key] = name
        else:
            result[field.key] = extract_from_region(
                image, field.region(space), transform, mode=field.mode
            )

    if match is None:
        match = identify_student(image, space, name=result.get("Name"))
    result["id"] = match.student_id
    # What the text said before the picture's answer replaced it, kept for the
    # scan loop's diagnostics (extra keys are not part of the stored data).
    result["ocr_name"] = result.get("Name")
    # The picture named the student exactly: use the database spelling of the
    # name (the OCR text is only a hint, and may be misspelled).
    if match.student_id is not None and not match.from_name:
        result["Name"] = _student_name(match.student_id) or result.get("Name")

    # Read inside identify_student: the types help tell alternate styles
    # apart, so they come back with the match instead of being read twice.
    result["BulletType"] = match.bullet_type
    result["ArmorType"] = match.armor_type
    # Confidence of the match, for the scan loop's diagnostics: a repeated id
    # with a low score means the picture was not trustworthy.
    result["match_score"] = round(match.score, 3)
    result["match_from_name"] = match.from_name

    return result
