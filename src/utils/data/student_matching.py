"""Processed-students DB access and dual-style id resolution."""

from functools import lru_cache
from pathlib import Path
from typing import Any

from src.core.config import GameServer, current_server
from src.core.paths import Path_Config
from src.utils.data.game_tables import read_table
from src.utils.data.text_matcher import find_closest

UNKNOWN_ORDER = 10**9  # sorts below every known DefaultOrder
# How well an OCR name must match a database name to be trusted. One rule,
# shared by scan-time matching and the processor fallback.
NAME_THRESHOLD = 0.8


@lru_cache(maxsize=8)
def _index_at(
    path: str, mtime_ns: int, server_value: str
) -> tuple[dict[int, dict[str, Any]], dict[str, dict[str, Any]], dict[str, list[int]]]:
    # Names are keyed by this server's name, so a server change
    # gets a fresh index instead of the previous server's names.
    by_id: dict[int, dict[str, Any]] = {}
    by_name: dict[str, dict[str, Any]] = {}
    by_name_ids: dict[str, list[int]] = {}
    server = GameServer.parse(server_value)
    for row in read_table(Path(path)):
        sid: int | None = None
        if (raw_id := row.get("id")) is not None:
            try:
                sid = int(raw_id)
                by_id[sid] = row
            except (TypeError, ValueError):
                pass
        if name := server.name_of(row):
            # First row wins: dual forms share one name, base form comes first.
            by_name.setdefault(name, row)
            if sid is not None:
                by_name_ids.setdefault(name, []).append(sid)
    return by_id, by_name, by_name_ids


def _full_index(
    path: Path | None = None,
) -> tuple[dict[int, dict[str, Any]], dict[str, dict[str, Any]], dict[str, list[int]]]:
    """The one shared student index (re-read when the file or server changes)."""
    target = path or Path_Config.students_data
    try:
        mtime_ns = target.stat().st_mtime_ns
    except OSError:
        return {}, {}, {}
    return _index_at(str(target), mtime_ns, current_server().value)


def index_students(
    path: Path | None = None,
) -> tuple[dict[int, dict[str, Any]], dict[str, dict[str, Any]]]:
    """Index the processed DB by id and by exact name.

    The returned dicts are shared - read them, don't modify them.
    """
    by_id, by_name, _ = _full_index(path)
    return by_id, by_name


def student_name_index(
    path: Path | None = None,
) -> tuple[dict[str, list[int]], dict[int, dict[str, Any]]]:
    """Every id per exact server name, plus rows by id (the shared index)."""
    by_id, _, by_name_ids = _full_index(path)
    return by_name_ids, by_id


def find_student_id(name: str | None, by_name_ids: dict[str, list[int]]) -> int | None:
    """Student id for an OCR name: exact first, then the one fuzzy rule."""
    if not name:
        return None
    if ids := by_name_ids.get(name):
        return ids[0]
    matched = find_closest(name, by_name_ids.keys(), NAME_THRESHOLD)
    if matched and (ids := by_name_ids.get(matched)):
        return ids[0]
    return None


def resolve_base_id(raw_id: Any, by_id: dict[int, dict[str, Any]]) -> int | None:
    """
    Resolve a scanned id to its canonical DB row (StyleId null or 0).

    Dual-mode students are TWO rows sharing one name that link to EACH
    OTHER via LinkedCharacterId; exactly one row has StyleId 0:

        10098  Hoshino (Armed)  StyleId: 0  ->  10099
        10099  Hoshino (Armed)  StyleId: 1  ->  10098

    Plain students have StyleId: null, LinkedCharacterId: null and resolve
    to themselves. Cycle guard is a corrupt-data backstop only.
    """
    current = raw_id
    seen: set[int] = set()
    while current is not None:
        try:
            key = int(current)
        except (TypeError, ValueError):
            return None
        if key in seen:
            return key
        seen.add(key)

        meta = by_id.get(key)
        if meta is None:
            return None

        if not meta.get("StyleId") or meta.get("LinkedCharacterId") is None:
            return key
        current = meta["LinkedCharacterId"]
    return None


def iter_style_ids(raw_id: Any, by_id: dict[int, dict[str, Any]]) -> list[int]:
    """
    Every id belonging to the same physical student: the canonical base
    plus any linked alternate styles (transitive, cycle-safe, base first).
    Single element for plain students; [] for unknown ids.

    Used by exporters that must emit one entry PER FORM (schaledb),
    as opposed to justin_planner / midokuni which use resolve_base_id.
    """
    base = resolve_base_id(raw_id, by_id)
    if base is None:
        return []

    ordered = [base]
    seen = {base}
    frontier = [base]
    while frontier:
        current = frontier.pop()
        partner_raw = by_id[current].get("LinkedCharacterId")
        try:
            partner = int(partner_raw) if partner_raw is not None else None
        except (TypeError, ValueError):
            partner = None
        if partner and partner not in seen and partner in by_id:
            seen.add(partner)
            ordered.append(partner)
            frontier.append(partner)
    return ordered


def match_meta(
    char: dict[str, Any],
    by_id: dict[int, dict[str, Any]],
    by_name: dict[str, dict[str, Any]],
) -> tuple[dict[str, Any], int | None]:
    """
    Match a scanned character to DB metadata.
    Order: id -> dual-mode base redirect -> exact name.
    Returns (metadata, resolved base id); ({}, None) if unmatched.
    """
    raw_id = char.get("id")
    if raw_id is not None:
        base_id = resolve_base_id(raw_id, by_id)
        if base_id is not None and (meta := by_id.get(base_id)):
            return meta, base_id
    return by_name.get(char.get("name", ""), {}), None


def effective_order(meta: dict[str, Any]) -> int:
    """DefaultOrder with a below-everything fallback for unknown students."""
    order = meta.get("DefaultOrder")
    return order if isinstance(order, int) else UNKNOWN_ORDER
