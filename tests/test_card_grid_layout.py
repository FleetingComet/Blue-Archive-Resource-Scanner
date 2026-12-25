"""Placement math for the Data tab's card grid."""

from gui.components.card import CARD_PAD
from gui.components.card_grid import _COLUMN_PITCH, _card_placements, _visible_range


def test_single_row():
    positions, height = _card_placements([200, 220], columns=4)
    assert positions == [(CARD_PAD, CARD_PAD), (CARD_PAD + _COLUMN_PITCH, CARD_PAD)]
    assert height == 220 + 2 * CARD_PAD


def test_row_height_uses_tallest_card():
    positions, height = _card_placements([200, 240, 210, 200, 180], columns=4)
    next_row = 240 + 2 * CARD_PAD
    assert positions[:4] == [
        (CARD_PAD + col * _COLUMN_PITCH, CARD_PAD) for col in range(4)
    ]
    assert positions[4] == (CARD_PAD, next_row)
    assert height == next_row + 180 + CARD_PAD


def test_empty():
    assert _card_placements([], columns=4) == ([], 0)


def test_columns_clamped_to_at_least_one():
    positions, height = _card_placements([200, 210], columns=0)
    second_row = CARD_PAD + 200 + CARD_PAD
    assert positions[1] == (CARD_PAD, second_row)
    assert height == second_row + 210 + CARD_PAD


def test_top_offset_for_scrolled_window():
    positions, _ = _card_placements([240, 240], columns=2, top=3 * (240 + 16))
    assert positions == [
        (CARD_PAD, 8 + 3 * 256),
        (CARD_PAD + _COLUMN_PITCH, 8 + 3 * 256),
    ]


def test_visible_range_top():
    assert _visible_range(0.0, 0.4, 20, overscan=2) == (0, 10)


def test_visible_range_middle():
    assert _visible_range(0.4, 0.6, 20, overscan=2) == (6, 14)


def test_visible_range_bottom():
    assert _visible_range(0.8, 1.0, 20, overscan=2) == (14, 20)


def test_visible_range_empty():
    assert _visible_range(0.0, 1.0, 0, overscan=2) == (0, 0)
