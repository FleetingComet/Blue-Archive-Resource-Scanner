from collections.abc import Callable, Iterable
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

from src.core.area import Size
from src.utils.data.processors.base import BaseProcessor
from src.utils.data.processors.currency import CurrencyProcessor
from src.utils.data.processors.equipment import EquipmentProcessor
from src.utils.data.processors.item import ItemProcessor
from src.utils.data.processors.student import StudentProcessor
from src.utils.log import get_logger

if TYPE_CHECKING:
    from src.locations.space import ScriptSpace
    from src.utils.device.interfaces import DeviceController


class Screen(StrEnum):
    """
    Navigable UI screens.

    Values are the exact keys used in ``config/screen_config.json`` and in
    scan output, so they stay JSON/str-compatible while making typos fail
    loudly instead of silently disabling a screen.
    """

    CURRENCIES = "Currencies"
    EQUIPMENT = "Equipment"
    ITEMS = "Items"
    STUDENTS = "Students"
    STUDENT = "Student"  # sub-screen of STUDENTS


ScanAction = Callable[["DeviceController", "ScriptSpace", "ScreenSpec"], bool]


def _scan_currencies(device, space, spec) -> bool:
    # Scanner modules import the script space, which imports this module, so
    # they are loaded at call time to keep this module a leaf.
    from src.services.scanners.currencies import get_currencies

    return get_currencies(device, space)


def _scan_grid(device, space, spec) -> bool:
    from src.services.scanners.grids import item_grid

    return item_grid(device, space, grid_type=spec.grid_type)


def _scan_students(device, space, spec) -> bool:
    from src.services.scanners.students import get_student_info

    return get_student_info(device, space)


@dataclass(frozen=True)
class ScreenSpec:
    """One node of the screen graph.

    ``parent`` is the single fact behind sub-screen behaviour: a screen with a
    parent is not user-facing, is enabled alongside its parent, is skipped once
    visited, and is entered from its parent rather than the menu.

    Behaviour lives here too: ``scan`` is what reading the screen does,
    ``processor`` is the post-processing it feeds, and the home/menu rules
    (``home_screen``, ``requires_home``, ``uses_menu_tab``) are what the state
    machine follows instead of special-casing screens by name.
    """

    screen: Screen
    menu_location: str
    grid_type: str
    uses_menu_tab: bool = False
    parent: Screen | None = None
    known_to_navigator: bool = True
    # Scan action: returns True when the screen was read successfully.
    scan: ScanAction | None = None
    # Post-processing entry: run when this screen was successfully scanned.
    processor: type[BaseProcessor] | None = None
    # Home/menu rules.
    home_screen: bool = False  # what you are on while at Home; no menu path
    requires_home: bool = False  # go Home and close the menu before entering

    @property
    def user_facing(self) -> bool:
        return self.parent is None

    @property
    def skip_if_visited(self) -> list[Screen]:
        """Skip this screen once any of its sub-screens has been visited."""
        return child_screens(self.screen)


SCREEN_GRAPH: dict[Screen, ScreenSpec] = {
    spec.screen: spec
    for spec in (
        ScreenSpec(
            Screen.CURRENCIES,
            "currencies",
            "currencies",
            scan=_scan_currencies,
            processor=CurrencyProcessor,
            home_screen=True,
            requires_home=True,
        ),
        ScreenSpec(
            Screen.EQUIPMENT,
            "menu_equipment",
            Screen.EQUIPMENT,
            uses_menu_tab=True,
            scan=_scan_grid,
            processor=EquipmentProcessor,
        ),
        ScreenSpec(
            Screen.ITEMS,
            "menu_items",
            Screen.ITEMS,
            uses_menu_tab=True,
            scan=_scan_grid,
            processor=ItemProcessor,
        ),
        ScreenSpec(
            Screen.STUDENTS,
            "menu_students",
            Screen.STUDENTS,
            processor=StudentProcessor,
            requires_home=True,
        ),
        ScreenSpec(
            Screen.STUDENT,
            "first_student",
            Screen.STUDENT,
            parent=Screen.STUDENTS,
            scan=_scan_students,
        ),
    )
}


def enabled_screens_from_config(screens: dict) -> dict[Screen, None]:
    """Enabled screens from a ``screen_config.json`` mapping, in file order.

    The graph is the schema: on-disk names become typed screens and entries
    the graph does not know are ignored. The returned dict is an ordered set
    (sub-screens are added by ``with_child_screens``).
    """
    enabled: dict[Screen, None] = {}
    for name, info in screens.items():
        try:
            screen = Screen(name)
        except ValueError:
            get_logger("constant").warning(
                f"Ignoring unknown screen in config: {name!r}"
            )
            continue
        if info.get("enabled", False):
            enabled[screen] = None
    return enabled


def child_screens(screen: Screen) -> list[Screen]:
    """Sub-screens entered through ``screen``."""
    screen = Screen(screen)  # JSON-loaded configs use plain strings
    return [s for s, spec in SCREEN_GRAPH.items() if spec.parent is screen]


def with_child_screens(screens: Iterable[Screen]) -> list[Screen]:
    """Every enabled screen also enables its sub-screens."""
    result = list(dict.fromkeys(Screen(s) for s in screens))
    for name in list(result):
        for child in child_screens(name):
            if child not in result:
                result.append(child)
    return result


# Screens the user explicitly toggles; sub-screens follow their parent.
USER_FACING_SCREENS: list[Screen] = [
    s for s, spec in SCREEN_GRAPH.items() if spec.user_facing
]
# Screens that can appear as a page title the navigator identifies.
KNOWN_SCREENS: list[Screen] = [
    s for s, spec in SCREEN_GRAPH.items() if spec.known_to_navigator
]
SCRIPT_SIZE: Size = Size(1280, 720)

# Safety stop for the student capture loop: it normally ends when the first
# student is seen again, but an unreadable name/portrait would never repeat and
# tapping Next forever. There are far fewer students than this.
MAX_STUDENT_CAPTURES = 500

# Menu-tab buttons, as paths relative to assets/images/templates/ (see
# src/utils/matching/templates.py for per-server resolution).
TEMPLATE_BUTTONS = {
    "menu_students": "buttons/menu_students.png",
    "menu_equipment": "buttons/menu_equipment.png",
    "menu_items": "buttons/menu_items.png",
}

MENU_TAB_KEYWORDS: dict[str, tuple[str, ...]] = {
    "en": ("menu",),
    "jp": ("メニュー",),
    "kr": ("메뉴",),
    "zh": ("菜单", "選單"),
}

# Element/armour colour coding, shared by the HTML report and the GUI cards.
ATTACK_COLORS = {
    "Explosive": "#920008",
    "Piercing": "#bd8901",
    "Corrosive": "#137973",
    "Mystic": "#226f9b",
    "Sonic": "#9945a8",
    "Normal": "#485582",
}
ARMOR_COLORS = {
    "Light": "#920008",
    "Heavy": "#bd8901",
    "Composite": "#137973",
    "Special": "#226f9b",
    "Elastic": "#9945a8",
    "Normal": "#485582",
}
