from enum import StrEnum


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
