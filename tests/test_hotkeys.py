"""Hotkey strings: one canonical spelling, pynput's form, and the file."""

from src.utils.hotkeys import HotkeySettings, normalize_hotkey, pynput_hotkey


def test_single_keys_normalize():
    assert normalize_hotkey("f5") == "F5"
    assert normalize_hotkey("p") == "P"
    assert normalize_hotkey("pageup") == "PageUp"
    assert normalize_hotkey("esc") == "Esc"


def test_modifiers_normalize_in_a_fixed_order():
    assert normalize_hotkey("shift+ctrl+p") == "Ctrl+Shift+P"
    assert normalize_hotkey("control+alt+f5") == "Ctrl+Alt+F5"


def test_invalid_hotkeys_are_rejected():
    for value in ("", "ctrl+", "+p", "ctrl+ctrl+p", "hyper+p", "f21", None):
        assert normalize_hotkey(value) is None, value


def test_pynput_spelling():
    assert pynput_hotkey("F5") == "<f5>"
    assert pynput_hotkey("P") == "p"
    assert pynput_hotkey("Ctrl+P") == "<ctrl>+p"
    assert pynput_hotkey("Ctrl+Shift+PageUp") == "<ctrl>+<shift>+<page_up>"


def test_hotkey_settings_roundtrip(tmp_path):
    path = tmp_path / "hotkeys.json"
    HotkeySettings(stop="Ctrl+P", pause="F7").save(path)

    loaded = HotkeySettings.load(path)

    assert (loaded.stop, loaded.pause) == ("Ctrl+P", "F7")


def test_missing_or_bad_hotkey_file_uses_defaults(tmp_path):
    assert HotkeySettings.load(tmp_path / "nope.json") == HotkeySettings()

    path = tmp_path / "hotkeys.json"
    path.write_text('{"stop": "bogus", "pause": "hyper+x"}', encoding="utf-8")
    assert HotkeySettings.load(path) == HotkeySettings()


def test_equal_keys_in_the_file_still_load_distinct(tmp_path):
    path = tmp_path / "hotkeys.json"
    path.write_text('{"stop": "F4", "pause": "F4"}', encoding="utf-8")
    assert HotkeySettings.load(path) == HotkeySettings(stop="F4", pause="F5")

    # Colliding with the pause default moves pause to the stop default.
    path.write_text('{"stop": "F5", "pause": "F5"}', encoding="utf-8")
    assert HotkeySettings.load(path) == HotkeySettings(stop="F5", pause="F2")
