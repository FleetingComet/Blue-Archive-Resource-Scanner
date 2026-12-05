from src.core.paths import Path_Config
from src.utils.data.processors.base import BaseProcessor
from src.utils.data.shapes import Item


class ItemProcessor(BaseProcessor):
    def __init__(self):
        self.dataclass = Item
        self.processed_file = Path_Config.items_processed
        self.owned_file = Path_Config.scanned_counts
        self.output_file = Path_Config.final_items

    def map_data(self, items: list[Item], name_map: dict) -> dict:
        available_names = set(name_map)

        return {
            item.id: self.get_closest_value(
                item.name,
                name_map,
                available_names=available_names,
            )
            for item in items
        }
