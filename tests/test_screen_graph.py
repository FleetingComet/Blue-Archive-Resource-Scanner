import json

import pytest

from src.core.screen_graph import (
    KNOWN_SCREENS,
    SCREEN_GRAPH,
    USER_FACING_SCREENS,
    child_screens,
    with_child_screens,
)
from src.enums.screen import Screen


def test_graph_covers_every_screen_and_keys_match():
    assert set(SCREEN_GRAPH) == set(Screen)
    for screen, spec in SCREEN_GRAPH.items():
        assert spec.screen is screen


def test_parents_exist_in_the_graph():
    for spec in SCREEN_GRAPH.values():
        if spec.parent is not None:
            assert spec.parent in SCREEN_GRAPH


def test_student_is_the_only_sub_screen():
    assert child_screens(Screen.STUDENTS) == [Screen.STUDENT]
    assert SCREEN_GRAPH[Screen.STUDENT].parent is Screen.STUDENTS
    assert child_screens(Screen.ITEMS) == []


def test_user_facing_excludes_sub_screens():
    assert Screen.STUDENT not in USER_FACING_SCREENS
    assert set(USER_FACING_SCREENS) == {
        Screen.EQUIPMENT,
        Screen.ITEMS,
        Screen.STUDENTS,
        Screen.CURRENCIES,
    }


def test_known_screens_include_sub_screens():
    assert Screen.STUDENT in KNOWN_SCREENS


def test_skip_rule_derives_from_the_graph():
    assert SCREEN_GRAPH[Screen.STUDENTS].skip_if_visited == [Screen.STUDENT]
    assert SCREEN_GRAPH[Screen.STUDENT].skip_if_visited == []


def test_every_leaf_screen_declares_its_scan_action():
    for screen, spec in SCREEN_GRAPH.items():
        if child_screens(screen):
            # Container screens are entered, not scanned.
            assert spec.scan is None, screen
        else:
            assert callable(spec.scan), screen


def test_post_processing_is_declared_per_screen():
    declared = {s for s, spec in SCREEN_GRAPH.items() if spec.processor is not None}

    assert declared == {
        Screen.CURRENCIES,
        Screen.EQUIPMENT,
        Screen.ITEMS,
        Screen.STUDENTS,
    }


def test_home_and_menu_rules_are_declared_per_screen():
    home = {s for s, spec in SCREEN_GRAPH.items() if spec.home_screen}
    starts_from_home = {s for s, spec in SCREEN_GRAPH.items() if spec.requires_home}

    assert home == {Screen.CURRENCIES}
    assert starts_from_home == {Screen.CURRENCIES, Screen.STUDENTS}


def test_with_child_screens_enables_children_once():
    enabled = with_child_screens([Screen.STUDENTS])

    assert enabled == [Screen.STUDENTS, Screen.STUDENT]
    assert with_child_screens(enabled) == enabled


def test_with_child_screens_leaves_unrelated_screens_alone():
    assert with_child_screens([Screen.ITEMS]) == [Screen.ITEMS]


def test_write_screen_config_enables_child_with_parent(tmp_path, monkeypatch):
    from src.utils.cli import config_utils

    config_file = tmp_path / "screen_config.json"
    monkeypatch.setattr(config_utils, "SCREEN_CONFIG", config_file)

    config_utils.write_screen_config([Screen.STUDENTS])

    written = json.loads(config_file.read_text())
    assert written[Screen.STUDENTS]["enabled"] is True
    assert written[Screen.STUDENT]["enabled"] is True
    assert written[Screen.ITEMS]["enabled"] is False


def test_write_screen_config_roundtrips_through_loader(tmp_path, monkeypatch):
    from src.utils.cli import config_utils

    config_file = tmp_path / "screen_config.json"
    monkeypatch.setattr(config_utils, "SCREEN_CONFIG", config_file)

    config_utils.write_screen_config([Screen.EQUIPMENT])
    enabled = config_utils.load_screens_from_config()

    assert enabled == [Screen.EQUIPMENT]


@pytest.mark.parametrize("screen", list(Screen))
def test_scan_state_config_injects_children(tmp_path, screen):
    from src.core.state import ScreenState

    screens = {s: {"enabled": s is screen} for s in Screen}
    config_file = tmp_path / "screen_config.json"
    config_file.write_text(json.dumps({"screens": screens}))

    injected = ScreenState._load_config(str(config_file))

    assert screen in injected
    for child in child_screens(screen):
        assert child in injected


def test_scan_state_config_keys_are_typed_screens(tmp_path):
    from src.core.state import ScreenState

    config_file = tmp_path / "screen_config.json"
    config_file.write_text(
        json.dumps({"screens": {Screen.EQUIPMENT: {"enabled": True}}})
    )

    loaded = ScreenState._load_config(str(config_file))

    assert list(loaded) == [Screen.EQUIPMENT]
    assert all(type(screen) is Screen for screen in loaded)
    assert loaded[Screen.EQUIPMENT] is SCREEN_GRAPH[Screen.EQUIPMENT]


def test_scan_state_config_ignores_unknown_screen_names(tmp_path):
    from src.core.state import ScreenState

    config_file = tmp_path / "screen_config.json"
    config_file.write_text(
        json.dumps(
            {
                "screens": {
                    "Bogus": {"enabled": True},
                    Screen.EQUIPMENT: {"enabled": True},
                }
            }
        )
    )

    loaded = ScreenState._load_config(str(config_file))

    assert list(loaded) == [Screen.EQUIPMENT]


def test_load_screens_from_config_returns_typed_screens(tmp_path, monkeypatch):
    from src.utils.cli import config_utils

    config_file = tmp_path / "screen_config.json"
    monkeypatch.setattr(config_utils, "SCREEN_CONFIG", config_file)
    config_file.write_text(
        json.dumps(
            {Screen.EQUIPMENT: {"enabled": True}, Screen.STUDENT: {"enabled": True}}
        )
    )

    loaded = config_utils.load_screens_from_config()

    # Sub-screens ride along with their parent and are never listed alone.
    assert loaded == [Screen.EQUIPMENT]
    assert all(type(screen) is Screen for screen in loaded)
