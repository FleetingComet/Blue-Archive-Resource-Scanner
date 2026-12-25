"""The student detail screen's OCR fields, declared once.

The OCR worker that reads a screenshot and the helper that maps its result to
a stored character both read this table. ``key`` is the one result vocabulary
they share, so a rename cannot leave one side silently reading a stale name.
"""

from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from typing import Any

from src.core.area import Region
from src.enums.extraction_mode import ExtractionMode
from src.locations.space import ScriptSpace
from src.utils.ocr.text_util import normalize_skill_value, normalize_value


@dataclass(frozen=True)
class StudentField:
    """One OCR field of the student detail screen.

    - ``key``: result key, shared by the OCR worker and the mapping helper.
    - ``mode``: extraction strategy (see ``ExtractionMode``).
    - ``region``: reads the field's Region from the resolved script space.
    - ``current_key``: where the value lands in the stored character data
      (``None`` for the character name).
    - ``to_current``: post-processing from raw OCR text to the stored value.
    """

    key: str
    mode: ExtractionMode
    region: Callable[[ScriptSpace], Region]
    current_key: str | None = None
    to_current: Callable[[Any], Any] = normalize_value


def _skill(max_level: int) -> Callable[[Any], Any]:
    return partial(normalize_skill_value, max_level=max_level)


# Table order is the stored-character key order (see ``current_key``), which
# keeps the produced JSON stable across refactors.
NAME_FIELD = StudentField(
    "Name",
    ExtractionMode.NAME,
    lambda s: s.locations.StudentSearchPattern.STUDENT_NAME,
)

CHARACTER_FIELDS: tuple[StudentField, ...] = (
    StudentField(
        "Level",
        ExtractionMode.LEVEL,
        lambda s: s.locations.StudentSearchPattern.LEVEL,
        "level",
    ),
    StudentField(
        "Bond Level",
        ExtractionMode.BOND_LEVEL,
        lambda s: s.locations.StudentSearchPattern.BOND_LEVEL,
        "bond",
    ),
    StudentField(
        "Skill EX",
        ExtractionMode.SKILL_LEVEL,
        lambda s: s.locations.StudentSearchPattern.SKILL.EX,
        "ex",
        # NOTE: default ceiling only - map_student_data_to_character
        # resolves "MAX" per student (Deep Consultation level 6 if eligible).
        _skill(5),
    ),
    StudentField(
        "Skill Basic",
        ExtractionMode.SKILL_LEVEL,
        lambda s: s.locations.StudentSearchPattern.SKILL.BASIC,
        "basic",
        _skill(10),
    ),
    StudentField(
        "Skill Enhanced",
        ExtractionMode.SKILL_LEVEL,
        lambda s: s.locations.StudentSearchPattern.SKILL.ENHANCED,
        "passive",
        _skill(10),
    ),
    StudentField(
        "Skill Sub",
        ExtractionMode.SKILL_LEVEL,
        lambda s: s.locations.StudentSearchPattern.SKILL.SUB,
        "sub",
        _skill(10),
    ),
    StudentField(
        "Gear 1 Tier",
        ExtractionMode.GEAR,
        lambda s: s.locations.StudentSearchPattern.GEAR_SLOT.GEAR_1,
        "gear1",
    ),
    StudentField(
        "Gear 2 Tier",
        ExtractionMode.GEAR,
        lambda s: s.locations.StudentSearchPattern.GEAR_SLOT.GEAR_2,
        "gear2",
    ),
    StudentField(
        "Gear 3 Tier",
        ExtractionMode.GEAR,
        lambda s: s.locations.StudentSearchPattern.GEAR_SLOT.GEAR_3,
        "gear3",
    ),
    StudentField(
        "Gear Bond Tier",
        ExtractionMode.GEAR,
        lambda s: s.locations.StudentSearchPattern.GEAR_SLOT.GEAR_BOND,
        "gear_bond",
    ),
    StudentField(
        "Unique Equipment Level",
        ExtractionMode.UE_LEVEL,
        lambda s: s.locations.StudentSearchPattern.UNIQUE_EQUIPMENT_LEVEL,
        "ue_level",
    ),
    StudentField(
        "Unique Equipment Star Quantity",
        ExtractionMode.UE_STAR,
        lambda s: s.locations.StudentSearchPattern.UNIQUE_EQUIPMENT_STAR_QUANTITY,
        "ue",
    ),
    StudentField(
        "Rarity",
        ExtractionMode.STAR,
        lambda s: s.locations.StudentSearchPattern.STAR_QUANTITY,
        "star",
    ),
    StudentField(
        "Talent_ATK",
        ExtractionMode.TALENT,
        lambda s: s.locations.StudentSearchPattern.TALENT.ATK,
        "talent_atk",
    ),
    StudentField(
        "Talent_HP",
        ExtractionMode.TALENT,
        lambda s: s.locations.StudentSearchPattern.TALENT.HP,
        "talent_hp",
    ),
    StudentField(
        "Talent_HEALING",
        ExtractionMode.TALENT,
        lambda s: s.locations.StudentSearchPattern.TALENT.HEALING,
        "talent_healing",
    ),
)

# Everything the worker extracts, in declaration order.
STUDENT_FIELDS: tuple[StudentField, ...] = (NAME_FIELD, *CHARACTER_FIELDS)
