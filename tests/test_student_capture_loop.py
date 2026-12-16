"""The student capture loop: when it stops and what it keys on."""

import numpy as np

from src.services.scanners import students as scanner
from src.utils.matching.students import StudentMatch


class _NeverWrapsDevice:
    """A device whose 'Next' never returns to the first student."""

    def __init__(self):
        self.taps = 0

    def capture_screenshot(self):
        return np.zeros((720, 1280, 3), dtype=np.uint8)

    def tap(self, x, y):
        self.taps += 1


def _run(monkeypatch, space, keys):
    """Run the loop with the given per-capture keys; return the fake device."""
    seen = iter(keys)
    monkeypatch.setattr(scanner, "extract_from_region", lambda *a, **k: "")
    monkeypatch.setattr(
        scanner, "identify_student", lambda *a, **k: StudentMatch(next(seen), 0, 0)
    )
    # The OCR step is not what these tests are about; keep it cheap and empty.
    monkeypatch.setattr(scanner, "process_ocr_results", lambda *a, **k: [])
    # Nor are the waits between taps.
    monkeypatch.setattr(scanner, "wait", lambda *a, **k: None)

    device = _NeverWrapsDevice()
    assert scanner.get_student_info(device, space) is False
    return device


def test_capture_loop_stops_at_the_limit(monkeypatch, set_game_area):
    """An unreadable name/portrait never repeats: the loop must still end."""
    monkeypatch.setattr(scanner, "MAX_STUDENT_CAPTURES", 5)

    device = _run(monkeypatch, set_game_area(1280, 720), [None] * 5)

    # One tap per capture: the limit is reached by counting captures, so the
    # loop can never run past it even though 'Next' always moves on.
    assert device.taps == 5


def test_capture_loop_ignores_an_unreadable_first_student(monkeypatch, set_game_area):
    """A blank key on the first capture must not disable the wrap-around check."""
    # Nothing readable first, then Shiroko, Wakamo, and Shiroko again.
    device = _run(monkeypatch, set_game_area(1280, 720), [None, 10010, 10033, 10010])

    # Unreadable, Shiroko (anchor), Wakamo, Shiroko again -> 3 taps.
    assert device.taps == 3


def test_capture_loop_keys_on_the_portrait_id(monkeypatch, set_game_area):
    """Two styles of one student share a name but not an id: the id ends it."""
    device = _run(monkeypatch, set_game_area(1280, 720), [10033, 10043, 10033])

    # First capture sets the key, the second is a different style (captured),
    # the third is the first id again -> 2 taps.
    assert device.taps == 2
