from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from src.core.area import Size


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


@dataclass(frozen=True)
class ScreenSpec:
    """One node of the screen graph.

    ``parent`` is the single fact behind sub-screen behaviour: a screen with a
    parent is not user-facing, is enabled alongside its parent, is skipped once
    visited, and is entered from its parent rather than the menu.
    """

    screen: Screen
    menu_location: str
    grid_type: str
    uses_menu_tab: bool = False
    parent: Screen | None = None
    known_to_navigator: bool = True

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
        ScreenSpec(Screen.CURRENCIES, "currencies", "currencies"),
        ScreenSpec(
            Screen.EQUIPMENT,
            "menu_equipment",
            Screen.EQUIPMENT,
            uses_menu_tab=True,
        ),
        ScreenSpec(Screen.ITEMS, "menu_items", Screen.ITEMS, uses_menu_tab=True),
        ScreenSpec(Screen.STUDENTS, "menu_students", Screen.STUDENTS),
        ScreenSpec(
            Screen.STUDENT,
            "first_student",
            Screen.STUDENT,
            parent=Screen.STUDENTS,
        ),
    )
}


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
# Default config entries for config/screen_config.json, derived from the graph.
SCREEN_DEFAULTS: dict[Screen, dict] = {
    s: {
        "menu_location": spec.menu_location,
        "grid_type": spec.grid_type,
        "uses_menu_tab": spec.uses_menu_tab,
        **({"skip_if_visited": children} if (children := spec.skip_if_visited) else {}),
    }
    for s, spec in SCREEN_GRAPH.items()
}
SCRIPT_SIZE: Size = Size(1280, 720)

TEMPLATE_BUTTONS = {
    "menu_students": Path("assets/images/templates/Icons/student_page.png"),
    "menu_equipment": Path("assets/images/templates/Icons/equipment_page.png"),
    "menu_items": Path("assets/images/templates/Icons/item_page.png"),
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
