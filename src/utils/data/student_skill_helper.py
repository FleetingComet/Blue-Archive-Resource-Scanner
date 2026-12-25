import re

from src.core.config import Config
from src.utils.data.stat_normalization import ex_max_level
from src.utils.ocr.student_fields import CHARACTER_FIELDS, NAME_FIELD
from src.utils.ocr.text_util import normalize_skill_value


def map_student_data_to_character(student_data):
    """
    Transform the extracted student_data into the structure needed
    for the 'characters' JSON entry.

    Reads exactly the keys declared in the student field table - the same
    entries the OCR worker writes from - so a missing or renamed field fails
    loudly with a KeyError instead of silently falling back to a default.

    Returns a tuple of (name, current_data) where current_data is a dict.
    """
    name = student_data[NAME_FIELD.key]

    current_data = {}
    for field in CHARACTER_FIELDS:
        if field.current_key == "ex":
            # NOTE: "MAX" text resolves to this student's EX ceiling
            # (Deep Consultation level 6 for eligible students, else 5);
            # numeric reads such as "Lv.6" pass through unchanged.
            ceiling = ex_max_level(
                student_data.get("id"), name, server=Config.settings.server
            )
            current_data[field.current_key] = normalize_skill_value(
                student_data[field.key], ceiling
            )
        else:
            current_data[field.current_key] = field.to_current(student_data[field.key])

    return name, current_data


def get_talent_level(text: str):
    """
    Extract the number after "Lv."

    Args:
        text (str): extract text from ocr

    Returns:
        _str_: stripped text
    """
    match = re.search(r"\[?\s*Lv\.?\s*(\d+)", text, re.IGNORECASE)
    return str(match.group(1)) if match else None
