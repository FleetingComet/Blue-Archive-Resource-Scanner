import json

import pytest

from src.constant import (
    KNOWN_SCREENS,
    SCREEN_DEFAULTS,
    SCREEN_GRAPH,
    USER_FACING_SCREENS,
    Screen,
    child_screens,
    with_child_screens,
)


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


def test_defaults_derive_skip_rule_from_the_graph():
    assert SCREEN_DEFAULTS[Screen.STUDENTS]["skip_if_visited"] == [Screen.STUDENT]
    assert "skip_if_visited" not in SCREEN_DEFAULTS[Screen.STUDENT]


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

    injected = ScreenState._load_config(None, str(config_file))

    assert screen in injected
    for child in child_screens(screen):
        assert child in injected
