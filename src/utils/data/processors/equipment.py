from collections import defaultdict

from src.core.paths import Path_Config
from src.utils.data.processors.base import BaseProcessor
from src.utils.data.shapes import Equipment
from src.utils.data.text_matcher import assign_names


class EquipmentProcessor(BaseProcessor):
    def __init__(self):
        self.dataclass = Equipment
        self.data_file = Path_Config.equipment_data
        self.owned_file = Path_Config.scanned_counts
        self.output_file = Path_Config.equipment_processed

    def map_data(self, equipment_list: list[Equipment], name_map: dict) -> dict:
        grouped = defaultdict(dict)
        pairs = assign_names(
            scanned=name_map, known=[item.name for item in equipment_list]
        )
        for item in equipment_list:
            category = item.category
            key = item.id if category == "Exp" else item.tier

            value = name_map.get(pairs.get(item.name), 0)

            if "WeaponExpGrowth" in category:
                icon_key = int(item.icon.split("_")[-1]) + 1
                grouped[category][icon_key] = value
            else:
                grouped[category][key] = value
        return grouped
