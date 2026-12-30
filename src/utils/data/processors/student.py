from src.core.config import current_server
from src.core.paths import Path_Config
from src.utils.data.processors.base import BaseProcessor
from src.utils.data.shapes import Student
from src.utils.data.stat_normalization import normalize_stats
from src.utils.data.text_matcher import find_closest


class StudentProcessor(BaseProcessor):
    def __init__(self):
        self.dataclass = Student
        self.data_file = Path_Config.students_data
        self.owned_file = Path_Config.scanned_students
        self.output_file = Path_Config.students_processed

    def _get_student_id(
        self, name: str, name_to_id: dict[str, str], threshold=0.8
    ) -> str:
        # Exact match
        if name in name_to_id:
            return name_to_id[name]

        # Fuzzy match
        matched_name = find_closest(name, name_to_id.keys(), threshold)
        return name_to_id.get(matched_name, "N/A") if matched_name else "N/A"

    def map_data(self, students: list[Student], owned_data: dict) -> dict:
        # Build O(1) lookup map. Scanned names are read off the configured
        # server's client, so key by that server's name (English fallback).
        server = current_server()
        name_to_id = {server.name_of(s): str(s.id) for s in students}

        mapped = {"characters": []}
        for char in owned_data.get("characters", []):
            # The image matcher can identify the student directly; only fall
            # back to matching the OCR name when no id was saved.
            student_id = (
                str(char["id"])
                if char.get("id") is not None
                else self._get_student_id(char["name"], name_to_id)
            )
            mapped["characters"].append(
                {
                    "id": student_id,
                    "name": char["name"],
                    "current": normalize_stats(char.get("current", {})),
                }
            )
        return mapped
