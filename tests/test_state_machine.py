"""The scan state machine, driven through a fake navigator.

The navigator is the state machine's collaborator seam: these tests record the
operations it is asked to perform (navigation, home/menu handling) and replace
the per-screen scan actions with recorders, so the loop's contract is observed
without a device or OCR.
"""

import dataclasses
import io
import json
from functools import partial
from types import SimpleNamespace

import pytest
from rich.console import Console

import src.core.state as state_module
from src.core.navigator import NavigationResult
from src.core.screen_graph import SCREEN_GRAPH
from src.core.state import ScreenState
from src.enums.screen import Screen


class FakeNavigator:
    def __init__(self):
        self.device = object()
        self.current: Screen | None = None
        self.home = False
        self.calls: list[tuple] = []
        self.navigation_succeeds = True

    def identify_screen(self) -> Screen | None:
        return self.current

    def at_home(self) -> bool:
        return self.home

    def ensure_at_home(self) -> NavigationResult:
        self.calls.append(("ensure_at_home",))
        self.home = True
        self.current = None
        return NavigationResult(success=True, screen_detected="Home")

    def ensure_menu_state(
        self, should_open: bool, max_attempts: int = 5
    ) -> NavigationResult:
        self.calls.append(("ensure_menu_state", should_open))
        return NavigationResult(success=True)

    def navigate_to_target(self, location: str, in_menu_tab: bool) -> NavigationResult:
        self.calls.append(("navigate_to_target", location, in_menu_tab))
        if not self.navigation_succeeds:
            return NavigationResult(success=False, error_msg="boom")
        self.current = next(
            (s for s, spec in SCREEN_GRAPH.items() if spec.menu_location == location),
            self.current,
        )
        self.home = False
        return NavigationResult(success=True, screen_detected=str(self.current))

    def navigations(self) -> list[tuple]:
        return [call for call in self.calls if call[0] == "navigate_to_target"]


@pytest.fixture
def scans(monkeypatch):
    """Replace every declared scan action with a recorder over a result map."""
    results: dict[Screen, bool] = {}
    calls: list[Screen] = []

    for screen, spec in SCREEN_GRAPH.items():
        if spec.scan is None:
            continue

        def fake(device, space, spec, _screen=screen):
            calls.append(_screen)
            return results.get(_screen, True)

        monkeypatch.setitem(SCREEN_GRAPH, screen, dataclasses.replace(spec, scan=fake))

    return SimpleNamespace(results=results, calls=calls)


@pytest.fixture
def make_state(tmp_path, monkeypatch):
    monkeypatch.setattr(state_module, "wait", lambda *args, **kwargs: None)
    monkeypatch.setattr(state_module.time, "sleep", lambda *args: None)
    monkeypatch.setattr(
        state_module, "get_console", lambda: Console(file=io.StringIO())
    )
    # No real console/file logging during tests: the state machine only needs
    # a logger, so the setup itself is replaced.
    monkeypatch.setattr(state_module, "setup_logging", lambda **kwargs: None)

    def _make(enabled: list[Screen], navigator: FakeNavigator | None = None):
        config_file = tmp_path / "screen_config.json"
        config_file.write_text(
            json.dumps({"screens": {screen: {"enabled": True} for screen in enabled}})
        )
        nav = navigator or FakeNavigator()
        return ScreenState(nav, None, str(config_file)), nav

    return _make


def test_successful_scan_is_marked_visited(make_state, scans):
    state, nav = make_state([Screen.EQUIPMENT])
    nav.current = Screen.EQUIPMENT

    assert state.run() is True

    assert state.visited == {Screen.EQUIPMENT}


def test_failed_scan_is_not_visited_or_retried(make_state, scans):
    state, nav = make_state([Screen.EQUIPMENT])
    nav.current = Screen.EQUIPMENT
    scans.results[Screen.EQUIPMENT] = False

    state.run()

    assert Screen.EQUIPMENT not in state.visited
    assert Screen.EQUIPMENT in state.attempted
    assert scans.calls == [Screen.EQUIPMENT]


def test_failed_navigation_is_not_visited(make_state):
    state, nav = make_state([Screen.EQUIPMENT])
    nav.navigation_succeeds = False

    state.run()

    assert Screen.EQUIPMENT not in state.visited
    assert Screen.EQUIPMENT in state.attempted


def test_home_screen_is_detected_from_the_graph(make_state, scans):
    state, nav = make_state([Screen.CURRENCIES])
    nav.home = True

    state.run()

    assert scans.calls == [Screen.CURRENCIES]
    assert nav.navigations() == []
    assert ("ensure_menu_state", False) in nav.calls


def test_container_screen_enters_its_child(make_state, scans):
    state, nav = make_state([Screen.STUDENTS, Screen.STUDENT])
    nav.current = Screen.STUDENTS

    state.run()

    assert scans.calls == [Screen.STUDENT]
    assert state.visited == {Screen.STUDENTS, Screen.STUDENT}


def test_failed_child_scan_does_not_visit_its_container(make_state, scans):
    state, nav = make_state([Screen.STUDENTS, Screen.STUDENT])
    nav.current = Screen.STUDENTS
    scans.results[Screen.STUDENT] = False

    state.run()

    assert Screen.STUDENT not in state.visited
    assert Screen.STUDENTS not in state.visited


def test_screens_that_require_home_go_home_first(make_state, scans):
    state, nav = make_state([Screen.STUDENTS])
    nav.current = Screen.ITEMS  # anywhere else

    state.run()

    assert nav.calls.index(("ensure_at_home",)) < nav.calls.index(
        ("navigate_to_target", "menu_students", False)
    )


def test_post_processing_dispatches_from_the_graph(monkeypatch):
    from main import run_post_processing

    processed: list[Screen] = []

    class RecordingProcessor:
        def __init__(self, screen: Screen):
            self.screen = screen

        def process(self):
            processed.append(self.screen)

    for screen in (Screen.CURRENCIES, Screen.EQUIPMENT):
        spec = SCREEN_GRAPH[screen]
        monkeypatch.setitem(
            SCREEN_GRAPH,
            screen,
            dataclasses.replace(spec, processor=partial(RecordingProcessor, screen)),
        )

    run_post_processing({Screen.EQUIPMENT})

    assert processed == [Screen.EQUIPMENT]
