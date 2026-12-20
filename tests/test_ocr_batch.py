import time

import pytest

from src.core.area import Size
from src.locations.space import ScriptSpace
from src.services.ocr_batch import OcrResult, run_ocr, run_ocr_batch
from src.services.scanners.students import ocr_captured_students as student_ocr_results


def _slow_double(image: int) -> int:
    # Earlier images finish last: completion order is the reverse of input.
    time.sleep((4 - image) * 0.02)
    return image * 2


def test_one_result_per_input():
    results = run_ocr_batch([1, 2, 3], _slow_double, ocr_workers=3)

    assert [result.index for result in results] == [0, 1, 2]
    assert [result.data for result in results] == [2, 4, 6]
    assert not any(result.failed for result in results)


def test_no_data_and_failure_are_distinct_results():
    def worker(image):
        if image == 2:
            return None
        if image == 3:
            raise RuntimeError("boom")
        return image

    results = run_ocr_batch([1, 2, 3], worker, 2)

    # One result per input, in input order, even with failures.
    assert [result.index for result in results] == [0, 1, 2]
    assert results[0] == OcrResult(index=0, data=1)
    # No data: the worker ran and produced nothing.
    assert results[1].data is None and not results[1].failed
    # Failure: the worker raised, with the traceback kept.
    assert results[2].data is None and results[2].failed


def test_an_result_cannot_carry_both_data_and_error():
    with pytest.raises(ValueError):
        OcrResult(index=0, data=1, error="boom")


def test_failure_carries_index_and_traceback(caplog):
    def worker(image):
        raise RuntimeError("boom")

    with caplog.at_level("ERROR"):
        results = run_ocr_batch([7], worker, 1)

    assert results[0].index == 0
    assert "Traceback" in results[0].error
    assert "RuntimeError: boom" in results[0].error
    assert "image 0" in caplog.text


def test_shared_filter_keeps_only_successes():
    def worker(image):
        if image == 2:
            return None
        if image == 3:
            raise RuntimeError("boom")
        return image

    assert run_ocr([1, 2, 3], worker, 1) == [1]


def test_empty_batch_returns_no_results():
    assert run_ocr_batch([], _slow_double) == []


def test_student_empty_capture_returns_empty_list():
    space = ScriptSpace.for_screen(Size(1280, 720))

    assert student_ocr_results([], 2, space) == []


@pytest.mark.parametrize("workers", [1, 2, 4])
def test_batch_worker_count_does_not_change_results(workers):
    results = run_ocr_batch([1, 2, 3], _slow_double, workers)

    assert [result.data for result in results] == [2, 4, 6]
