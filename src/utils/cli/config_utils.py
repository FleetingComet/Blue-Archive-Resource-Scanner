from src.constant import (
    USER_FACING_SCREENS,
    Screen,
    enabled_screens_from_config,
    with_child_screens,
)
from src.core.paths import Path_Config
from src.utils.data.io import read_json, write_json

SCREEN_CONFIG = Path_Config.CONFIG_DIR / "screen_config.json"


def load_screens_from_config() -> list[Screen]:
    """Read enabled screens from screen_config.json, as typed screens."""
    if not SCREEN_CONFIG.exists():
        return []

    try:
        screens = read_json(SCREEN_CONFIG)
    except ValueError:
        return []

    enabled = enabled_screens_from_config(screens)
    return [screen for screen in enabled if screen in USER_FACING_SCREENS]


def write_screen_config(enabled_screens: list[Screen]) -> None:
    """Persist which screens are enabled.

    The screen graph owns everything else about a screen (menu location, grid
    type, scan action, ...), so the file only records the user's toggles.
    Sub-screens follow their parent.
    """
    enabled = set(with_child_screens(enabled_screens))

    write_json(
        SCREEN_CONFIG,
        {screen: {"enabled": screen in enabled} for screen in Screen},
    )
