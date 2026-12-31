from pathlib import Path

import cv2
import numpy as np
import pytest

from src.core.area import Size
from src.core.config import Config, GameServer
from src.core.navigator import ScreenNavigator
from src.core.paths import Path_Config
from src.core.screen_graph import KNOWN_SCREENS
from src.enums.screen import Screen
from src.locations.space import ScriptSpace
from src.utils.matching import templates


@pytest.fixture
def template_root(tmp_path, monkeypatch):
    monkeypatch.setattr(Path_Config, "TEMPLATES_DIR", tmp_path)
    return tmp_path


def write_template(root: Path, relative: str, image=None) -> Path:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    if image is None:
        path.touch()
    else:
        success, encoded = cv2.imencode(".png", image)
        assert success
        path.write_bytes(encoded.tobytes())
    return path


@pytest.mark.parametrize("language", ["ko", "th", "zh-TW"])
def test_global_language_overrides_and_falls_back(template_root, monkeypatch, language):
    localized = write_template(template_root, f"global/{language}/screens/items.png")
    english = write_template(template_root, "global/screens/items.png")
    common = write_template(template_root, "common/buttons/menu.png")
    monkeypatch.setattr(Config.settings, "language", language)

    assert templates.resolve("screens/items.png") == localized
    assert templates.resolve("buttons/menu.png") == common
    localized.unlink()
    assert templates.resolve("screens/items.png") == english


def test_other_servers_and_english_ignore_global_language_overrides(
    template_root, monkeypatch
):
    write_template(template_root, "global/ko/screens/items.png")
    english = write_template(template_root, "global/screens/items.png")
    japanese = write_template(template_root, "jp/screens/items.png")
    monkeypatch.setattr(Config.settings, "language", "ko")
    monkeypatch.setattr(Config.settings, "server", GameServer.JP)

    assert templates.resolve("screens/items.png") == japanese
    japanese.unlink()
    assert templates.resolve("screens/items.png") == english
    monkeypatch.setattr(Config.settings, "server", GameServer.GLOBAL)
    monkeypatch.setattr(Config.settings, "language", "en")
    assert templates.resolve("screens/items.png") == english


@pytest.mark.parametrize("language", ["ko", "th", "zh-TW"])
def test_matching_uses_selected_language(template_root, monkeypatch, language):
    rng = np.random.default_rng(42)
    title = rng.integers(0, 256, (12, 24, 3), dtype=np.uint8)
    other = rng.integers(0, 256, (12, 24, 3), dtype=np.uint8)
    write_template(template_root, f"global/{language}/screens/items.png", title)
    write_template(template_root, "global/screens/items.png", other)
    write_template(template_root, "global/screens/equipment.png", other)
    monkeypatch.setattr(Config.settings, "language", language)

    result = templates.best_of(
        title, {"items": "screens/items.png", "equipment": "screens/equipment.png"}
    )
    assert result is not None
    assert result[0] == "items"
    assert result[1] == pytest.approx(1.0, abs=1e-5)


@pytest.mark.parametrize("language", ["ko", "th", "zh-TW"])
def test_navigator_detects_localized_titles_and_menu(
    template_root, monkeypatch, language
):
    rng = np.random.default_rng(123)

    def tile(height, width):
        return rng.integers(0, 256, (height, width, 3), dtype=np.uint8)

    titles = {screen: tile(20, 80) for screen in KNOWN_SCREENS}
    list_bar = tile(20, 100)
    menu = tile(20, 70)
    for screen, title in titles.items():
        write_template(
            template_root,
            f"global/{language}/screens/{screen.value.lower()}.png",
            title,
        )
    write_template(
        template_root, f"global/{language}/screens/students_list.png", list_bar
    )
    write_template(template_root, f"global/{language}/menu_tab_open.png", menu)
    monkeypatch.setattr(Config.settings, "language", language)

    navigator = ScreenNavigator.__new__(ScreenNavigator)
    navigator.space = ScriptSpace.for_screen(Size(1280, 720))
    navigator.KNOWN_SCREENS = KNOWN_SCREENS
    for screen in (Screen.STUDENTS, Screen.STUDENT, Screen.EQUIPMENT, Screen.ITEMS):
        image = tile(180, 350)
        image[9:29, 103:183] = titles[screen]
        if screen is Screen.STUDENTS:
            image[94:114, 36:136] = list_bar
        assert navigator._identify_screen_by_title(image) is screen
        assert not navigator._menu_tab_title_visible(image)
        image[140:160, 200:270] = menu
        assert navigator._menu_tab_title_visible(image)
