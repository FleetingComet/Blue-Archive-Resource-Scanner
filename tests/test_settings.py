import pytest
from pydantic import ValidationError

from src.core.config import AppSettings, TargetPlatform, apply_updates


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
        language="jp",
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
    assert updated.language == "jp"
    assert updated.local_image_dir == "art"
    assert updated.data_update_retries == 7


def test_change_set_is_validated():
    with pytest.raises(ValidationError):
        apply_updates(AppSettings(), {"adb_retries": "not a number"})


def test_change_set_rejects_unknown_keys():
    with pytest.raises(ValueError, match="wait_multplier"):
        apply_updates(AppSettings(), {"wait_multplier": 2.0})
