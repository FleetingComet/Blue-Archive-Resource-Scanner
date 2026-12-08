import time

import pytest

from src.core.area import Size
from src.locations.space import ScriptSpace
from src.services.scanners.students import process_ocr_results as student_ocr_results
from src.services.workers import run_ocr_batch


def _slow_double(image: int) -> int:
    # Earlier images finish last: completion order is the reverse of submission.
    time.sleep((4 - image) * 0.02)
    return image * 2


def test_results_follow_submission_order():
    results = run_ocr_batch([1, 2, 3], _slow_double, ocr_workers=3)

    assert results == [2, 4, 6]


def test_none_results_are_excluded():
    results = run_ocr_batch([1, 2, 3], lambda image: None if image == 2 else image, 2)

    assert results == [1, 3]


def test_failing_workers_are_excluded_not_fatal():
    def worker(image):
        if image == 2:
            raise RuntimeError("boom")
        return image

    results = run_ocr_batch([1, 2, 3], worker, 2)

    assert results == [1, 3]


def test_empty_batch_returns_empty_list():
    assert run_ocr_batch([], _slow_double) == []


def test_student_empty_capture_returns_empty_list():
    space = ScriptSpace.for_screen(Size(1280, 720))

    assert student_ocr_results([], 2, space) == []


@pytest.mark.parametrize("workers", [1, 2, 4])
def test_batch_worker_count_does_not_change_results(workers):
    assert run_ocr_batch([1, 2, 3], _slow_double, workers) == [2, 4, 6]
