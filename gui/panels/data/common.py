"""Constants and helpers shared by the Data tab."""

from __future__ import annotations

from gui import scanner_files

GENERIC_NODE_LIMIT = 2000
_TAB_EDITOR, _TAB_RAW = 0, 1
PREVIEW_SIZE = 72
_PICKER_THUMB = 28
INSPECTOR_MIN_WIDTH = 340
INSPECTOR_MAX_WIDTH = 410
INSPECTOR_SHARE = 0.31
_PROCESSED_TABS: tuple[tuple[str, str], ...] = (
    (scanner_files.STUDENTS_PROCESSED, "Students"),
    (scanner_files.EQUIPMENT_PROCESSED, "Equipment"),
    (scanner_files.ITEMS_PROCESSED, "Items"),
    (scanner_files.CURRENCIES_PROCESSED, "Currencies"),
)
_RAW_TABS: tuple[tuple[str, str], ...] = (
    (scanner_files.STUDENTS_RAW, "Students"),
    (scanner_files.COUNTS_RAW, "Items & Gear"),
    (scanner_files.CURRENCIES_RAW, "Currencies"),
)


def _elide_middle(text: str, limit: int = 84) -> str:
    if len(text) <= limit:
        return text
    keep = (limit - 1) // 2
    return f"{text[:keep]}…{text[-keep:]}"


def _equipment_cell_key(entry: dict) -> tuple[str, str] | None:
    """Inverse of gui.gamedata.equipment(): map an equipment.json row to (category, key)."""
    category = str(entry.get("category") or "").strip()
    if not category:
        return None
    if category == "Exp":
        raw_id = entry.get("id")
        return (category, str(raw_id)) if raw_id is not None else None
    if category.startswith("WeaponExpGrowth"):
        icon = str(entry.get("icon") or "")
        if "_" in icon:
            suffix = icon.rsplit("_", 1)[-1]
            if suffix.isdecimal():
                return (category, str(int(suffix) + 1))
        return None
    icon = str(entry.get("icon") or "")
    if icon.endswith("_piece"):
        return None  # skip crafting blueprint pieces
    tier = entry.get("tier")
    return (category, str(tier)) if tier is not None else None
