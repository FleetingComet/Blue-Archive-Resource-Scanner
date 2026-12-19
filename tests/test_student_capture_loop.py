"""The student capture loop: when it stops and what it keys on."""

import json

import numpy as np

from src.services.scanners import students as scanner
from src.utils.matching.students import StudentMatch
from src.utils.ocr.student_fields import STUDENT_FIELDS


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
    # Nor is the wait between taps: reuse the capture we already have.
    monkeypatch.setattr(
        scanner, "_wait_for_next_profile", lambda device, image, space: image
    )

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


def test_wait_for_next_profile_stops_once_settled(monkeypatch, set_game_area):
    """Polling ends as soon as the new profile has stopped changing."""
    space = set_game_area(1280, 720)
    previous, first_frame, settled = object(), object(), object()
    shots = iter([first_frame, settled, settled])
    device = _NeverWrapsDevice()
    device.capture_screenshot = lambda: next(shots)
    # Any two distinct objects count as different pictures.
    monkeypatch.setattr(scanner, "_portrait_differs", lambda a, b, s: a is not b)

    assert scanner._wait_for_next_profile(device, previous, space) is settled


def _record(name: str, student_id: int) -> dict:
    """A worker result satisfying every field the mapping helper reads."""
    record = {field.key: "" for field in STUDENT_FIELDS}
    record["Name"] = name
    record["id"] = student_id
    return record


def _save(monkeypatch, path_config, space, records) -> dict:
    """Run the save step over ``records`` and return the written document."""
    monkeypatch.setattr(scanner, "extract_from_region", lambda *a, **k: "")
    monkeypatch.setattr(
        scanner, "identify_student", lambda *a, **k: StudentMatch(1, 0, 0)
    )
    monkeypatch.setattr(
        scanner, "_wait_for_next_profile", lambda device, image, space: image
    )
    monkeypatch.setattr(scanner, "process_ocr_results", lambda *a, **k: records)

    assert scanner.get_student_info(_NeverWrapsDevice(), space) is True
    return json.loads(path_config.scanned_students.read_text(encoding="utf-8"))


def test_a_duplicate_record_does_not_drop_the_rest(
    monkeypatch, path_config, set_game_area
):
    """One repeated capture must not discard every student after it."""
    # A, A again (a stale capture), then B: B must still be saved.
    saved = _save(
        monkeypatch,
        path_config,
        set_game_area(1280, 720),
        [_record("A", 1), _record("A", 1), _record("B", 2)],
    )

    assert [char["name"] for char in saved["characters"]] == ["A", "B"]


def test_a_wrong_id_keeps_the_student_without_it(
    monkeypatch, path_config, set_game_area
):
    """A student matched to an already-seen id is kept, minus the bad id."""
    # B was matched to A's id - a lookalike name, not a repeat.
    saved = _save(
        monkeypatch,
        path_config,
        set_game_area(1280, 720),
        [_record("A", 1), _record("B", 1)],
    )

    assert [char["name"] for char in saved["characters"]] == ["A", "B"]
    assert saved["characters"][1].get("id") is None
