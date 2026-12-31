from src.core.config import current_server
from src.core.paths import Path_Config
from src.utils.data.processors.base import BaseProcessor
from src.utils.data.shapes import Student
from src.utils.data.stat_normalization import normalize_stats
from src.utils.data.student_matching import find_student_id


class StudentProcessor(BaseProcessor):
    def __init__(self):
        self.dataclass = Student
        self.data_file = Path_Config.students_data
        self.owned_file = Path_Config.scanned_students
        self.output_file = Path_Config.students_processed

    def map_data(self, students: list[Student], owned_data: dict) -> dict:
        # Scanned names are read off the configured server's client, so key by
        # that server's name (English fallback). First id per name wins (the
        # base form comes first); the shared fuzzy rule assigns the rest.
        server = current_server()
        by_name_ids: dict[str, list[int]] = {}
        english_names: dict[str, str] = {}
        for s in students:
            by_name_ids.setdefault(server.name_of(s), []).append(s.id)
            english_names[str(s.id)] = s.name

        mapped = {"characters": []}
        for char in owned_data.get("characters", []):
            # The image matcher can identify the student directly; only fall
            # back to matching the OCR name when no id was saved.
            if char.get("id") is not None:
                student_id = str(char["id"])
            else:
                found = find_student_id(char["name"], by_name_ids)
                student_id = str(found) if found is not None else "N/A"
            mapped["characters"].append(
                {
                    "id": student_id,
                    "name": english_names.get(student_id, char["name"]),
                    "current": normalize_stats(char.get("current", {})),
                }
            )
        return mapped
