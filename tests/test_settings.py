import pytest
from pydantic import ValidationError

from src.constants.game_language import GLOBAL_LANGUAGE_LABELS
from src.core.config import AppSettings, GameServer, TargetPlatform, apply_updates


def test_desktop_settings_roundtrip_without_adb():
    settings = AppSettings(
        target_platform=TargetPlatform.DESKTOP,
        adb_serial="",
        adb_retries=3,
    )

    reloaded = AppSettings(**settings.model_dump())

    assert reloaded.target_platform is TargetPlatform.DESKTOP
    assert reloaded.adb_serial is None


def test_null_adb_serial_from_an_old_file_still_loads():
    settings = AppSettings(target_platform="desktop", adb_serial=None)

    assert settings.adb_serial is None


def test_change_set_merges_onto_previous_settings():
    previous = AppSettings(
        language="ko",
        local_image_dir="art",
        data_update_retries=7,
        wait_multiplier=1.5,
        update_data_on_start=True,
    )
    changes = {"wait_multiplier": 2.0, "update_data_on_start": False}

    updated = apply_updates(previous, changes)

    assert updated.wait_multiplier == 2.0
    assert updated.update_data_on_start is False
    # Options the wizard does not ask about survive.
    assert updated.language == "ko"
    assert updated.local_image_dir == "art"
    assert updated.data_update_retries == 7


def test_change_set_is_validated():
    with pytest.raises(ValidationError):
        apply_updates(AppSettings(), {"adb_retries": "not a number"})


def test_change_set_rejects_unknown_keys():
    with pytest.raises(ValueError, match="wait_multplier"):
        apply_updates(AppSettings(), {"wait_multplier": 2.0})


@pytest.mark.parametrize(
    ("language", "keyword"),
    [("en", "menu"), ("ko", "메뉴"), ("th", "เมนู"), ("zh-TW", "選單")],
)
def test_global_language_controls_menu_keywords(language, keyword):
    settings = AppSettings(server=GameServer.GLOBAL, language=language)

    assert settings.language_label == GLOBAL_LANGUAGE_LABELS[language]
    assert settings.menu_tab_keywords == (keyword,)


@pytest.mark.parametrize(
    ("server", "keyword", "label"),
    [
        (GameServer.JP, "メニュー", "Japanese (automatic)"),
        (GameServer.CN, "菜单", "Chinese (automatic)"),
    ],
)
def test_server_language_is_automatic(server, keyword, label):
    settings = AppSettings(server=server, language="th")

    assert settings.language == "th"
    assert settings.language_label == label
    assert settings.menu_tab_keywords == (keyword,)
    assert apply_updates(settings, {"server": "global"}).menu_tab_keywords == ("เมนู",)


@pytest.mark.parametrize(("old", "new"), [("kr", "ko"), ("zh", "zh-TW"), ("jp", "en")])
def test_legacy_language_settings_load(old, new):
    assert AppSettings(language=old).language == new
