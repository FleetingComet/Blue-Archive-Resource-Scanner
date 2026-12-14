"""Image matching against the local artwork collection.

Text extraction answers "what does the label say"; these helpers answer "which
known picture is this". They are deliberately independent of OCR: a matcher
takes a screen, a script-space region and (optionally) a hint - the text OCR
already read - and returns the artwork identity that best explains the pixels.

Artwork comes from ``assets/images/local`` (the same tree the GUI shows):
students are ``student/collection/<id>.webp``, items and equipment are
``item/icon/<icon>.webp`` and ``equipment/icon/<icon>.webp``. Matching is plain
template matching with alpha masks; scales are searched around the session's
UI scale because the in-game artwork is not drawn at exactly 1:1 with the
script space.
"""

from src.utils.matching.artwork import (
    artwork_root,
    icon_artwork,
    load_artwork,
    student_artwork,
)
from src.utils.matching.combat_types import CombatTypes, extract_combat_types
from src.utils.matching.items import IconMatch, identify_icon
from src.utils.matching.students import StudentMatch, identify_student

__all__ = [
    "CombatTypes",
    "IconMatch",
    "StudentMatch",
    "artwork_root",
    "extract_combat_types",
    "icon_artwork",
    "identify_icon",
    "identify_student",
    "load_artwork",
    "student_artwork",
]
