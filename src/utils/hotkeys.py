"""Hotkey settings: the string form stored in ``config/hotkeys.json``.

A hotkey is written as optional modifiers plus one key, joined by ``+``:
``"F5"``, ``"P"``, ``"Ctrl+Shift+P"``. Modifiers are always spelled ``Ctrl``,
``Alt``, ``Shift`` (in that order) and a letter key is upper-case, so one
physical hotkey has exactly one spelling in the file.

This module only knows the vocabulary - it never imports pynput - so settings
validate on machines without a keyboard hook (and in tests). The listener
converts the canonical string to pynput's syntax where it starts the hook.

The two global hotkeys are stored in ``config/hotkeys.json``
(``HotkeySettings``), apart from the scanner's own settings.
"""

import json
import re
from dataclasses import dataclass
from pathlib import Path

from src.core.paths import Path_Config

MODIFIERS = ("Ctrl", "Alt", "Shift")

# Friendly name -> pynput Key member name (used by pynput_hotkey).
NAMED_KEYS = {
    "Esc": "esc",
    "Space": "space",
    "Enter": "enter",
    "Tab": "tab",
    "Backspace": "backspace",
    "Delete": "delete",
    "Insert": "insert",
    "Home": "home",
    "End": "end",
    "PageUp": "page_up",
    "PageDown": "page_down",
    "Up": "up",
    "Down": "down",
    "Left": "left",
    "Right": "right",
}

_MODIFIER_ALIASES = {
    "ctrl": "Ctrl",
    "control": "Ctrl",
    "alt": "Alt",
    "shift": "Shift",
}
_NAMED_BY_LOWER = {name.lower(): name for name in NAMED_KEYS}
_FUNCTION_RE = re.compile(r"f(\d{1,2})")
MAX_FUNCTION_KEY = 20


def normalize_hotkey(value: object) -> str | None:
    """Canonical spelling of ``value``, or None when it is not a hotkey."""
    parts = [part.strip() for part in str(value or "").split("+")]
    if not parts or any(not part for part in parts):
        return None

    *modifier_parts, key_part = parts
    modifiers: set[str] = set()
    for part in modifier_parts:
        modifier = _MODIFIER_ALIASES.get(part.lower())
        if modifier is None or modifier in modifiers:
            return None
        modifiers.add(modifier)

    key = _normalize_key(key_part)
    if key is None:
        return None
    return "+".join([*(m for m in MODIFIERS if m in modifiers), key])


def _normalize_key(part: str) -> str | None:
    if len(part) == 1 and part.isprintable():
        return part.upper()

    lowered = part.lower()
    if lowered in _NAMED_BY_LOWER:
        return _NAMED_BY_LOWER[lowered]

    match = _FUNCTION_RE.fullmatch(lowered)
    if match and 1 <= int(match.group(1)) <= MAX_FUNCTION_KEY:
        return f"F{int(match.group(1))}"
    return None


@dataclass
class HotkeySettings:
    """The two global hotkeys, stored in ``config/hotkeys.json``."""

    stop: str = "F2"
    pause: str = "F5"

    @classmethod
    def load(cls, path: Path | None = None) -> "HotkeySettings":
        """Read the file; a missing or broken one means the defaults."""
        path = Path(path) if path is not None else Path_Config.HOTKEYS_FILE
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return cls()
        if not isinstance(data, dict):
            return cls()
        defaults = cls()
        stop = normalize_hotkey(data.get("stop")) or defaults.stop
        pause = normalize_hotkey(data.get("pause")) or defaults.pause
        if stop == pause:
            # One key can't do both jobs: keep stop, reset pause to its default
            # (or the stop default, if that is the key that collided).
            pause = defaults.pause if stop != defaults.pause else defaults.stop
        return cls(stop=stop, pause=pause)

    def save(self, path: Path | None = None) -> None:
        path = Path(path) if path is not None else Path_Config.HOTKEYS_FILE
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps({"stop": self.stop, "pause": self.pause}, indent=2) + "\n",
            encoding="utf-8",
        )


def pynput_hotkey(hotkey: str) -> str:
    """pynput's spelling of a canonical hotkey, for ``GlobalHotKeys``.

    ``"Ctrl+P"`` becomes ``"<ctrl>+p"``, ``"F5"`` becomes ``"<f5>"``.
    """
    *modifier_parts, key_part = hotkey.split("+")
    parts = [f"<{modifier.lower()}>" for modifier in modifier_parts]

    if len(key_part) == 1:
        parts.append(key_part.lower())
    elif key_part.startswith("F") and key_part[1:].isdigit():
        parts.append(f"<f{int(key_part[1:])}>")
    else:
        parts.append(f"<{NAMED_KEYS[key_part]}>")
    return "+".join(parts)
