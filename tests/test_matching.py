"""Unit tests for the image-matching helpers.

The fixture tests use the real 720p screenshots when they are present; the
synthetic ones build their own artwork so the matcher is testable without any
asset collection.
"""

import json
from pathlib import Path

import cv2
import numpy as np
import pytest

from src.core.area import Size
from src.locations.space import ScriptSpace
from src.utils.data.text_matcher import closest_candidates, find_closest
from src.utils.matching import extract_combat_types, identify_icon, identify_student
from src.utils.matching.template import best_match, match_template, scales_around

FIXTURES = Path(__file__).parent / "screenshots" / "1280x720"


# ---------------------------------------------------------------------------
# Template matching
# ---------------------------------------------------------------------------
def test_best_match_finds_planted_patch():
    rng = np.random.default_rng(0)
    patch = rng.integers(0, 255, (30, 40, 3), dtype=np.uint8)
    roi = rng.integers(0, 255, (200, 220, 3), dtype=np.uint8)
    roi[90:120, 80:120] = patch

    match = best_match(roi, patch, None, [1.0])

    assert match.found
    assert match.location == (80, 90)
    assert match.score > 0.99


def test_best_match_prefers_the_fitting_scale():
    rng = np.random.default_rng(1)
    template = rng.integers(0, 255, (20, 30, 3), dtype=np.uint8)
    scaled = cv2.resize(template, None, fx=1.5, fy=1.5, interpolation=cv2.INTER_AREA)
    roi = rng.integers(0, 255, (120, 140, 3), dtype=np.uint8)
    roi[40:70, 50:95] = scaled

    match = best_match(roi, template, None, [1.0, 1.25, 1.5])

    assert match.scale == 1.5
    assert match.location == (50, 40)


def test_match_rejects_template_larger_than_roi():
    roi = np.zeros((20, 20, 3), dtype=np.uint8)
    template = np.zeros((30, 30, 3), dtype=np.uint8)

    score, location = match_template(roi, template)

    assert score == -1.0
    assert location is None


def test_masked_match_ignores_transparent_border():
    rng = np.random.default_rng(2)
    core = rng.integers(0, 255, (20, 24, 3), dtype=np.uint8)
    template = np.zeros((30, 34, 3), dtype=np.uint8)
    template[5:25, 5:29] = core
    mask = np.zeros((30, 34), dtype=np.uint8)
    mask[5:25, 5:29] = 255

    roi = rng.integers(0, 255, (100, 120, 3), dtype=np.uint8)
    roi[40:60, 50:74] = core

    masked_score, masked_location = match_template(roi, template, mask)
    plain_score, _ = match_template(roi, template)

    # The core sits at (5, 5) inside the template, so the template's top-left
    # is at (45, 35) when the core is placed at (50, 40).
    assert masked_location == (45, 35)
    assert masked_score > plain_score


def test_scales_around_span_and_floor():
    scales = scales_around(1.2, 0.25, 0.05)
    assert scales[0] == pytest.approx(0.95)
    assert scales[-1] == pytest.approx(1.45)
    assert min(scales_around(0.1, 0.3, 0.05)) >= 0.05


# ---------------------------------------------------------------------------
# Text candidates
# ---------------------------------------------------------------------------
def test_closest_candidates_keeps_several():
    choices = ["Leather Boots", "Waterproof Hiking Boots", "Skill Book"]

    candidates = closest_candidates("Waterproof Hiking Boot", choices, limit=2)

    assert candidates[0] == "Waterproof Hiking Boots"
    assert "Waterproof Hiking Boots" in candidates
    assert find_closest("Waterproof Hiking Boot", choices) == "Waterproof Hiking Boots"


# ---------------------------------------------------------------------------
# Fixture-based matchers
# ---------------------------------------------------------------------------
needs_fixtures = pytest.mark.skipif(
    not (FIXTURES / "student_info.png").exists(), reason="720p screenshots missing"
)


@needs_fixtures
def test_student_portrait_matches_fixture(set_game_area):
    space = set_game_area(1280, 720)
    image = cv2.imread(str(FIXTURES / "student_info.png"))

    match = identify_student(image, space, name="Wakamo")

    assert match is not None
    assert match.student_id == 10033
    assert match.margin > 0.2


@needs_fixtures
def test_combat_types_match_fixture(set_game_area):
    space = set_game_area(1280, 720)
    image = cv2.imread(str(FIXTURES / "student_info.png"))

    types = extract_combat_types(image, space)

    assert types.bullet_type == "Mystic"
    assert types.armor_type == "Light"


# ---------------------------------------------------------------------------
# Icon matching against a local collection (synthetic artwork)
# ---------------------------------------------------------------------------
def test_identify_icon_matches_local_artwork(path_config):
    space = ScriptSpace.for_screen(Size(1280, 720))
    icon = "test_icon"

    icon_dir = path_config.local_images / "item" / "icon"
    icon_dir.mkdir(parents=True, exist_ok=True)
    artwork = np.zeros((80, 100, 4), dtype=np.uint8)
    artwork[10:70, 10:90] = (40, 160, 220, 255)
    artwork[30:50, 40:60] = (255, 255, 255, 255)
    assert cv2.imwrite(str(icon_dir / f"{icon}.png"), artwork)
    path_config.items_data.write_text(
        json.dumps([{"id": 1, "name": "Test Item", "icon": icon}]), encoding="utf-8"
    )

    region = space.locations.SearchPattern.ITEM.ICON
    image = np.zeros((720, 1280, 3), dtype=np.uint8)
    scaled = cv2.resize(artwork[:, :, :3], None, fx=0.42, fy=0.42)
    x, y = int(region.x) + 20, int(region.y) + 20
    image[y : y + scaled.shape[0], x : x + scaled.shape[1]] = scaled

    match = identify_icon(image, space, "item", name="test item")

    assert match is not None
    assert match.icon == icon
    assert match.name == "Test Item"


def test_exact_icon_name_beats_a_better_looking_picture(path_config):
    space = ScriptSpace.for_screen(Size(1280, 720))
    icon_dir = path_config.local_images / "item" / "icon"
    icon_dir.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(0)
    for icon in ("gloves", "heat_pack"):
        blocks = rng.integers(0, 255, (8, 10, 3), dtype=np.uint8)
        artwork = cv2.resize(blocks, (100, 80), interpolation=cv2.INTER_NEAREST)
        assert cv2.imwrite(str(icon_dir / f"{icon}.png"), artwork)
    path_config.items_data.write_text(
        json.dumps(
            [
                {"id": 1, "name": "Sports Gloves", "icon": "gloves"},
                {"id": 2, "name": "Heat Pack", "icon": "heat_pack"},
            ]
        ),
        encoding="utf-8",
    )

    # The panel looks exactly like the heat pack.
    region = space.locations.SearchPattern.ITEM.ICON
    image = np.zeros((720, 1280, 3), dtype=np.uint8)
    scaled = cv2.resize(artwork, None, fx=0.42, fy=0.42)
    x, y = int(region.x) + 20, int(region.y) + 20
    image[y : y + scaled.shape[0], x : x + scaled.shape[1]] = scaled

    exact = identify_icon(image, space, "item", name="Sports Gloves")
    assert exact is not None
    assert (exact.name, exact.from_name) == ("Sports Gloves", True)

    # A name that is not exact leaves the decision to the picture.
    misread = identify_icon(image, space, "item", name="Sports Glove")
    assert misread is not None
    assert (misread.name, misread.from_name) == ("Heat Pack", False)


def test_identify_icon_without_artwork_returns_none(path_config):
    space = ScriptSpace.for_screen(Size(1280, 720))
    image = np.zeros((720, 1280, 3), dtype=np.uint8)

    assert identify_icon(image, space, "item", name="nothing") is None


# ---------------------------------------------------------------------------
# Picture first, name decides only when the picture is not sure
# ---------------------------------------------------------------------------
def _plant(image: np.ndarray, region, artwork: np.ndarray, scale: float) -> None:
    """Draw ``artwork`` (BGR) shrunk by ``scale`` at the region's top-left."""
    scaled = cv2.resize(artwork, None, fx=scale, fy=scale)
    x, y = int(region.x), int(region.y)
    image[y : y + scaled.shape[0], x : x + scaled.shape[1]] = scaled


def _student_artwork() -> np.ndarray:
    rng = np.random.default_rng(7)
    return rng.integers(0, 255, (120, 100, 3), dtype=np.uint8)


def _write_student_art(path_config, student_id: int, artwork: np.ndarray) -> None:
    folder = path_config.local_images / "student" / "collection"
    folder.mkdir(parents=True, exist_ok=True)
    assert cv2.imwrite(str(folder / f"{student_id}.png"), artwork)


def _students_db(path_config, rows: list[dict]) -> None:
    path_config.students_data.write_text(json.dumps(rows), encoding="utf-8")


def test_student_picture_wins_over_a_wrong_name(path_config):
    space = ScriptSpace.for_screen(Size(1280, 720))
    artwork = _student_artwork()
    _write_student_art(path_config, 10033, artwork)
    _students_db(
        path_config,
        [
            {"id": 10033, "name": "Wakamo"},
            {"id": 10010, "name": "Shiroko"},
        ],
    )
    image = np.zeros((720, 1280, 3), dtype=np.uint8)
    _plant(
        image,
        space.locations.StudentSearchPattern.PORTRAIT,
        artwork,
        space.transform.scale * 1.2,
    )

    # The OCR name is wrong, but the portrait clearly shows Wakamo.
    match = identify_student(image, space, name="Shiroko")

    assert match is not None
    assert match.student_id == 10033
    assert not match.from_name


def test_picture_contradicted_by_badges_is_not_trusted(path_config):
    """A portrait match that disagrees with the badge colours is dropped."""
    space = ScriptSpace.for_screen(Size(1280, 720))
    artwork = _student_artwork()
    _write_student_art(path_config, 10033, artwork)
    _students_db(
        path_config,
        [
            {
                "id": 10033,
                "name": "Wakamo",
                "BulletType": "Mystic",
                "ArmorType": "Light",
            },
            {
                "id": 10010,
                "name": "Shiroko",
                "BulletType": "Explosive",
                "ArmorType": "Heavy",
            },
        ],
    )
    image = np.zeros((720, 1280, 3), dtype=np.uint8)
    _plant(
        image,
        space.locations.StudentSearchPattern.PORTRAIT,
        artwork,
        space.transform.scale * 1.2,
    )
    # The portrait is Wakamo's, but the badges show Shiroko's types.
    _paint_badges(image, space, "Explosive", "Heavy")

    match = identify_student(image, space, name="")

    assert match.student_id is None


def test_student_name_decides_when_picture_is_blank(path_config):
    space = ScriptSpace.for_screen(Size(1280, 720))
    _write_student_art(path_config, 10033, _student_artwork())
    _students_db(path_config, [{"id": 10033, "name": "Wakamo"}])
    image = np.zeros((720, 1280, 3), dtype=np.uint8)

    match = identify_student(image, space, name="Wakam0")

    assert match is not None
    assert match.from_name
    assert match.student_id == 10033


def test_student_without_picture_or_name_returns_none(path_config):
    space = ScriptSpace.for_screen(Size(1280, 720))
    _students_db(path_config, [{"id": 10033, "name": "Wakamo"}])
    image = np.zeros((720, 1280, 3), dtype=np.uint8)

    match = identify_student(image, space, name="???")

    assert match.student_id is None


def _paint_badges(image: np.ndarray, space, attack: str, armor: str) -> None:
    """Fill the upper badge bar with the attack colour, the lower with armour."""
    from src.constant import ARMOR_COLORS, ATTACK_COLORS
    from src.utils.ocr.color_util import hex_to_bgr

    region = space.locations.StudentSearchPattern.COMBAT_TYPES
    x, y = int(region.x), int(region.y)
    width, height = int(region.width), int(region.height)
    for label, colors, top in (
        (attack, ATTACK_COLORS, 0.25),
        (armor, ARMOR_COLORS, 0.65),
    ):
        b, g, r = hex_to_bgr(colors[label].lstrip("#"))
        y1 = y + int(height * top)
        image[y1 : y1 + int(height * 0.2), x + 5 : x + width - 5] = (b, g, r)


def test_combat_types_pick_between_students_with_the_same_name(path_config):
    """Two styles share one name; only the badges tell them apart."""
    space = ScriptSpace.for_screen(Size(1280, 720))
    _students_db(
        path_config,
        [
            {
                "id": 10033,
                "name": "Wakamo",
                "BulletType": "Mystic",
                "ArmorType": "Light",
            },
            {
                "id": 10043,
                "name": "Wakamo (Swimsuit)",
                "BulletType": "Piercing",
                "ArmorType": "Heavy",
            },
        ],
    )
    image = np.zeros((720, 1280, 3), dtype=np.uint8)
    _paint_badges(image, space, "Piercing", "Heavy")

    match = identify_student(image, space, name="Wakamo .?,")

    # The badges are what pick the style; the name alone would say 10033.
    assert match.from_name
    assert match.student_id == 10043
    assert (match.bullet_type, match.armor_type) == ("Piercing", "Heavy")


def test_name_fallback_prefers_the_exact_name_over_a_lookalike(path_config):
    """'Ayane' must not resolve to 'Akane' just because Akane's id is lower."""
    space = ScriptSpace.for_screen(Size(1280, 720))
    _students_db(
        path_config,
        [
            {
                "id": 13000,
                "name": "Akane",
                "BulletType": "Piercing",
                "ArmorType": "Light",
            },
            {
                "id": 23005,
                "name": "Ayane",
                "BulletType": "Piercing",
                "ArmorType": "Light",
            },
        ],
    )
    image = np.zeros((720, 1280, 3), dtype=np.uint8)
    _paint_badges(image, space, "Piercing", "Light")

    match = identify_student(image, space, name="Ayane")

    assert match.from_name
    assert match.student_id == 23005


def test_icon_name_decides_when_picture_is_blank(path_config):
    space = ScriptSpace.for_screen(Size(1280, 720))
    path_config.items_data.write_text(
        json.dumps([{"id": 1, "name": "Test Item", "icon": "test_icon"}]),
        encoding="utf-8",
    )
    image = np.zeros((720, 1280, 3), dtype=np.uint8)

    match = identify_icon(image, space, "item", name="test itme")

    assert match is not None
    assert match.from_name
    assert match.icon == "test_icon"
    assert match.name == "Test Item"


def test_grid_results_use_the_matched_icon_name(path_config, monkeypatch):
    from src.services.scanners import grids

    path_config.equipment_data.write_text(
        json.dumps([{"id": 1, "name": "Canonical Name", "icon": "icon_x"}]),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        grids,
        "run_ocr",
        lambda images, worker, workers: [
            {"name": "canoncal name", "count": "3", "icon": "icon_x"}
        ],
    )

    results = grids.ocr_captured_items([object()], "Equipment", 1, space=None)

    assert results == {"Canonical Name": 3}
