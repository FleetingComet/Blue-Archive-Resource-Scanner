"""Shared stat normalization all exporters."""

from typing import Any

from src.core.config import GameServer

# Highest legal reading per field. Tuned to game current stats (Global):
# legitimate gear 10 survives under cap 10; misreads gets deleted.
GEAR_LEVEL_CAP = 10
TALENT_LEVEL_CAP = 25

# Maximum reachable stat values per field: the single source for planners that
# offer a "set target to MAX" option. Numeric; stringify at the output format.
MAX_STATS: dict[str, int] = {
    "level": 90,
    "ue_level": 60,
    "bond": 100,
    "ex": 5,
    "basic": 10,
    "passive": 10,
    "sub": 10,
    "gear1": 10,
    "gear2": 10,
    "gear3": 10,
    "book_hp": 25,
    "book_atk": 25,
    "book_heal": 25,
    "star": 5,
    "ue": 4,
}
MAX_BOND_GEAR = 2

EX_MAX_LEVEL = 5
DEEP_CONSULTATION_EX_MAX_LEVEL = 6
# TODO: JP Deep Consultation eligibility is hardcoded for now (issue #18).
# NOTE: Replace with a data-driven list (BA-Scanner-Data field / SchaleDB
# support) when available; base-form students only, variants excluded.
DEEP_CONSULTATION_EX_IDS = frozenset({10002, 10010, 10041, 13001})
_DEEP_CONSULTATION_EX_NAMES = frozenset({"Haruna", "Shiroko", "Misaki", "Chise"})


def ex_max_level(
    student_id: Any = None,
    name: str | None = None,
    server: GameServer = GameServer.GLOBAL,
) -> int:
    """EX skill ceiling: Deep Consultation level (6) for eligible JP students, else 5."""
    # TODO: planner "set target to MAX" still uses MAX_STATS["ex"] = 5 for
    # everyone; make targets per-student once eligibility is data-driven.
    try:
        student_id = int(student_id) if student_id is not None else None
    except (TypeError, ValueError):
        student_id = None
    try:
        server = GameServer(server)
    except ValueError:
        server = GameServer.GLOBAL
    if server is not GameServer.JP:
        return EX_MAX_LEVEL
    if student_id in DEEP_CONSULTATION_EX_IDS or name in _DEEP_CONSULTATION_EX_NAMES:
        return DEEP_CONSULTATION_EX_MAX_LEVEL
    return EX_MAX_LEVEL


def parse_bond(value: Any) -> int:
    """Bond level, clamped to the game minimum of 1 for weird readings.

    A newly acquired student starts at bond 1, so a negative, zero or
    non-numeric reading is treated as 1 instead of being exported as-is.
    """
    try:
        level = int(value)
    except (TypeError, ValueError):
        return 1
    return max(1, level)


def sanitize_level(value: str | int, cap: int) -> str:
    """
    Collapse impossible readings to a legal value. Within-cap passes through;
    above-cap collapses to its last digit until legal (79 -> 9, 11 -> 1).
    Blind spot: a true max misread high (real 10 read as 19) is unrecoverable.
    """
    level = int(value)
    while level > cap:
        level %= 10
    return str(level)


# Star grade that unlocks each skill.
SKILL_UNLOCK_STAR = {"ex": 1, "basic": 1, "passive": 2, "sub": 3}


def skill_unlocked(skill: str, star: int | None = None, ue: int = 0) -> bool:
    """True if the skill is unlocked at this star.

    Skills unlock by rarity (star) only. UE does not unlock skills itself;
    owning UE means the rarity must be 5 stars, so ue > 0 counts as 5 here.
    """
    unlock_star = SKILL_UNLOCK_STAR.get(skill)
    if unlock_star is None:
        return False
    effective_star = 5 if ue > 0 else (star if star is not None else 1)
    return effective_star >= unlock_star


def format_skill(value: str | int, max_level: int = 10) -> str:
    """Skill level, M for max (default max_level: 10)."""
    level = int(value)
    return "M" if level == max_level else str(level)


def normalize_stats(raw_stats: dict[str, Any]) -> dict[str, Any]:
    """
    Formats character stat values, locking skills based on effective star grade:
            - 1-Star: Passive & Sub locked ('0')
            - 2-Star: Sub locked ('0')
            - 3-Star+: All skills unlocked ('1')
    Owning Unique Equipment implies 5-Star regardless of the scanned star.
    """
    star_grade = int(raw_stats.get("star", 1))
    ue = int(raw_stats.get("ue", 0))

    if ue > 0:
        star_grade = 5

    default_passive = "1" if skill_unlocked("passive", star_grade, ue) else "0"
    default_sub = "1" if skill_unlocked("sub", star_grade, ue) else "0"
    bond_level = parse_bond(raw_stats.get("bond", 1))

    return {
        "level": str(raw_stats.get("level", "1")),
        "ue_level": str(raw_stats.get("ue_level", "0")),
        "bond": bond_level,
        "ex": str(raw_stats.get("ex", "1")),
        "basic": str(raw_stats.get("basic", "1")),
        "passive": str(raw_stats.get("passive", default_passive)),
        "sub": str(raw_stats.get("sub", default_sub)),
        "gear1": sanitize_level(str(raw_stats.get("gear1", "0")), GEAR_LEVEL_CAP),
        "gear2": sanitize_level(str(raw_stats.get("gear2", "0")), GEAR_LEVEL_CAP),
        "gear3": sanitize_level(str(raw_stats.get("gear3", "0")), GEAR_LEVEL_CAP),
        "bond_gear": str(raw_stats.get("gear_bond", raw_stats.get("bond_gear", "0"))),
        "book_hp": sanitize_level(
            str(raw_stats.get("book_hp", raw_stats.get("talent_hp", "0"))),
            TALENT_LEVEL_CAP,
        ),
        "book_atk": sanitize_level(
            str(raw_stats.get("book_atk", raw_stats.get("talent_atk", "0"))),
            TALENT_LEVEL_CAP,
        ),
        "book_heal": sanitize_level(
            str(raw_stats.get("book_heal", raw_stats.get("talent_healing", "0"))),
            TALENT_LEVEL_CAP,
        ),
        "star": star_grade,
        "ue": ue,
    }


def format_student_line(name: str, stats: dict[str, Any]) -> str:
    """
    Compose the shared line shape:

        Hina (Dress): UE*3-50 MMMM 10/10/10 25/25/25
        Satsuki: 4* MMMM 10/10/10 25/25/25     <- no UE: star grade/rarity instead
    """
    if stats["ue"] > 0:
        prefix = f"UE*{stats['ue']}-{stats['ue_level']}"
    else:
        prefix = f"{stats['star']}*"

    skills = "".join(
        format_skill(stats[key]) for key in ("ex", "basic", "passive", "sub")
    )
    gear = "/".join(
        sanitize_level(stats[key], GEAR_LEVEL_CAP)
        for key in ("gear1", "gear2", "gear3")
    )
    talents = "/".join(
        sanitize_level(stats[key], TALENT_LEVEL_CAP)
        for key in ("book_hp", "book_atk", "book_heal")
    )

    parts = [prefix, skills, gear]

    bond_gear = int(stats["bond_gear"])
    if bond_gear != 0:
        parts.append(f"Bond Gear: {bond_gear}")

    if talents != "0/0/0":
        parts.append(talents)

    return f"{name}: " + " ".join(parts)
