"""Read the game's JSON tables once per file version.

The returned lists are shared; callers should read them, not modify them.
"""

from functools import lru_cache
from pathlib import Path
from typing import Any

from src.core.paths import Path_Config
from src.utils.data.io import read_json_or


def _as_int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


@lru_cache(maxsize=16)
def _read_at(path: str, mtime_ns: int) -> tuple[dict[str, Any], ...]:
    rows = read_json_or(Path(path), [])
    if not isinstance(rows, list):
        return ()
    return tuple(row for row in rows if isinstance(row, dict))


def read_table(path: Path | str) -> tuple[dict[str, Any], ...]:
    """Rows of one table, re-read only when the file changes."""
    target = Path(path)
    try:
        mtime_ns = target.stat().st_mtime_ns
    except OSError:
        return ()
    return _read_at(str(target), mtime_ns)


@lru_cache(maxsize=16)
def _by_id_at(path: str, mtime_ns: int) -> dict[int, dict[str, Any]]:
    return {
        key: row
        for row in _read_at(path, mtime_ns)
        if (key := _as_int(row.get("id"))) is not None
    }


def by_id(path: Path | str) -> dict[int, dict[str, Any]]:
    """Rows of one table indexed by integer id (shared, read-only)."""
    target = Path(path)
    try:
        mtime_ns = target.stat().st_mtime_ns
    except OSError:
        return {}
    return _by_id_at(str(target), mtime_ns)


# Named shortcuts for the four data tables.
def students() -> tuple[dict[str, Any], ...]:
    return read_table(Path_Config.students_data)


def students_by_id() -> dict[int, dict[str, Any]]:
    return by_id(Path_Config.students_data)


def items() -> tuple[dict[str, Any], ...]:
    return read_table(Path_Config.items_data)


def items_by_id() -> dict[int, dict[str, Any]]:
    return by_id(Path_Config.items_data)


def equipment() -> tuple[dict[str, Any], ...]:
    return read_table(Path_Config.equipment_data)


def currencies() -> tuple[dict[str, Any], ...]:
    return read_table(Path_Config.currency_data)
