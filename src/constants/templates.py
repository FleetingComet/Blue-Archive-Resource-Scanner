"""Paths relative to assets/images/templates, resolved per server at runtime."""

from src.enums.screen import Screen

MENU_BUTTON_TEMPLATES: dict[str, str] = {
    "menu_students": "buttons/menu_students.png",
    "menu_equipment": "buttons/menu_equipment.png",
    "menu_items": "buttons/menu_items.png",
}

SCREEN_TITLE_TEMPLATES: dict[Screen, str] = {
    screen: f"screens/{screen.value.lower()}.png" for screen in Screen
}

STUDENTS_LIST_TEMPLATE = "screens/students_list.png"
MENU_BUTTON_TEMPLATE = "buttons/menu.png"
HOME_BUTTON_TEMPLATE = "buttons/home.png"
MENU_TAB_OPEN_TEMPLATE = "menu_tab_open.png"
DIALOG_CLOSE_TEMPLATE = "dialog_close.png"
MAX_TEMPLATE = "max.png"
