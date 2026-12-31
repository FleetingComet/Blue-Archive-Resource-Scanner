import pytest
from pydantic import ValidationError

from src.constants.game_language import CN_LANGUAGE_LABEL, GLOBAL_LANGUAGE_LABELS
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


def test_jp_language_is_automatic():
    settings = AppSettings(server=GameServer.JP, language="th")

    assert settings.language == "ja"
    assert settings.language_label == "Japanese (automatic)"
    assert settings.menu_tab_keywords == ("メニュー",)
    assert apply_updates(settings, {"server": "global"}).menu_tab_keywords == ("menu",)


@pytest.mark.parametrize("language", ["zh-CN", "zh-TW", "th"])
def test_cn_uses_simplified_chinese(language):
    settings = AppSettings(server=GameServer.CN, language=language)

    assert settings.language == "zh-CN"
    assert settings.language_label == CN_LANGUAGE_LABEL
    assert settings.menu_tab_keywords == ("菜单",)
    assert AppSettings(**settings.model_dump()).language == "zh-CN"


def test_cn_defaults_to_simplified():
    assert AppSettings(server=GameServer.CN).language == "zh-CN"
    assert AppSettings(server=GameServer.CN, language="th").language == "zh-CN"


@pytest.mark.parametrize(("old", "new"), [("kr", "ko"), ("zh", "zh-TW")])
def test_legacy_language_settings_load(old, new):
    assert AppSettings(language=old).language == new


def test_japanese_language_uses_ja_and_server_keeps_jp():
    settings = AppSettings(language="jp", server="jp")

    assert settings.language == "ja"
    assert settings.server is GameServer.JP
    assert AppSettings(**settings.model_dump()).language == "ja"
