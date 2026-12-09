import re

from src.utils.ocr.student_fields import CHARACTER_FIELDS, NAME_FIELD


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

    current_data = {
        field.current_key: field.to_current(student_data[field.key])
        for field in CHARACTER_FIELDS
    }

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
