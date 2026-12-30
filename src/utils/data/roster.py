"""Canonical scanned-student records shared by every roster exporter.

One place resolves a scanned character to its canonical identity, metadata,
normalized stats and ordering; exporters only map that record to their own
output schema.
"""

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from src.core.paths import Path_Config
from src.utils.data.io import read_json_or
from src.utils.data.stat_normalization import format_student_line, normalize_stats
from src.utils.data.student_matching import (
    effective_order,
    index_students,
    match_meta,
    resolve_base_id,
)


@dataclass(frozen=True)
class ScannedStudent:
    """One scanned character, resolved against the processed-students DB."""

    id: str  # canonical (base-form) id
    raw_id: str  # id exactly as captured
    name: str  # DB name when known, else the captured name
    raw_name: str
    stats: dict[str, Any]  # output of normalize_stats
    meta: dict[str, Any]  # DB row, {} when unmatched
    order: int  # DB DefaultOrder, UNKNOWN_ORDER when unmatched

    @property
    def remapped(self) -> bool:
        """The scan was an alternate form and resolved to another id."""
        return self.raw_id != self.id

    @property
    def has_bond_gear(self) -> bool:
        return bool(self.meta.get("hasBondGear", False))

    @property
    def line(self) -> str:
        """Shared one-line summary, e.g. ``Hina (Dress): UE*3-50 MMMM ...``."""
        return format_student_line(self.name, self.stats)


def canonical_id(
    char: dict[str, Any], meta: dict[str, Any], base_id: int | None
) -> str:
    """Canonical id: resolved base form -> name-match id -> raw passthrough."""
    if base_id is not None:
        return str(base_id)
    meta_id = meta.get("id")
    if isinstance(meta_id, int):
        return str(meta_id)
    return str(char.get("id", ""))


def scanned_students(path: Path | None = None) -> Iterator[ScannedStudent]:
    """Yield one resolved record per scanned character.

    Reads ``students_processed.json`` (or ``path``) and the processed-students DB.
    """
    payload = read_json_or(path or Path_Config.students_processed, {})
    characters = payload.get("characters", []) if isinstance(payload, dict) else payload

    by_id, by_name = index_students()

    for char in characters:
        meta, base_id = match_meta(char, by_id, by_name)
        # A name-only match may land on an alternate style row: canonicalise it
        # through the same style link as an id match, name included.
        if base_id is None and isinstance(meta.get("id"), int):
            base_id = resolve_base_id(meta["id"], by_id)
        if base_id is not None and base_id in by_id:
            meta = by_id[base_id]
        yield ScannedStudent(
            id=canonical_id(char, meta, base_id),
            raw_id=str(char.get("id", "")),
            name=meta.get("name") or char.get("name", ""),
            raw_name=str(char.get("name", "")),
            stats=normalize_stats(char.get("current", {})),
            meta=meta,
            order=effective_order(meta),
        )


def read_scanned_students(path: Path | None = None) -> list[ScannedStudent]:
    """Materialise :func:`scanned_students` for callers that iterate twice."""
    return list(scanned_students(path))
