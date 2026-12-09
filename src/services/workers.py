import concurrent.futures
import logging
from collections.abc import Callable
from typing import TypedDict, TypeVar

import numpy as np

from src.locations.space import ScriptSpace
from src.utils.ocr.extract import (
    extract_from_region,
    extract_item_name,
    extract_owned_count,
)
from src.utils.ocr.student_fields import STUDENT_FIELDS

logger = logging.getLogger("BA-Scanner")

T = TypeVar("T")


class ItemResult(TypedDict):
    name: str | None
    count: str | None


def run_ocr_batch[T](
    images: list[np.ndarray],
    worker: Callable[[np.ndarray], T | None],
    ocr_workers: int = 2,
) -> list[T]:
    """Run ``worker`` over ``images`` in a thread pool.

    Results come back in submission order, so a given input always produces the
    same output. Workers that return ``None`` or raise are logged and excluded.

    Args:
        images: captured images to process.
        worker: pure per-image function, e.g. a partial of an OCR worker.
        ocr_workers: size of the thread pool.

    Returns:
        list[T]: one result per successful image, in submission order.
    """
    results: list[T] = []
    if not images:
        return results

    logger.info(f"Processing {len(images)} images with {ocr_workers} OCR workers...")

    with concurrent.futures.ThreadPoolExecutor(max_workers=ocr_workers) as executor:
        futures = [executor.submit(worker, image) for image in images]

        # Iterate in submission order (not as_completed) for determinism.
        for index, future in enumerate(futures):
            try:
                result = future.result()
            except Exception as e:  # noqa: BLE001
                logger.error(f"OCR worker failed on image {index}: {e}")
                continue

            if result is not None:
                results.append(result)

    return results


def item_ocr_worker(
    image: np.ndarray, grid_type: str, space: ScriptSpace
) -> ItemResult | None:
    """Worker for Equipment/Items"""
    if image is None:
        return None

    return {
        "name": extract_item_name(image, space, grid_type),
        "count": extract_owned_count(image, space, grid_type),
    }


def student_ocr_worker(image: np.ndarray, space: ScriptSpace):
    """Runs full student OCR on a single saved screenshot.

    The fields (and therefore the result keys) come from ``STUDENT_FIELDS``,
    the same table the mapping helper consumes.
    """
    if image is None:
        return None

    transform = space.transform

    return {
        field.key: extract_from_region(
            image, field.region(space), transform, mode=field.mode
        )
        for field in STUDENT_FIELDS
    }
