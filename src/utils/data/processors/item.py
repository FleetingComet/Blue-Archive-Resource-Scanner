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

        result = {}
        for item in items:
            # Ask with the database name, not only the item's own name: an
            # owned name that is a fuzzy variant of a sibling ("Low-Purity"
            # vs "High-Purity") can claim the owned entry first, and with
            # available_names it would then be gone for the real item.
            value = self.get_closest_value(item.name, name_map)
            if not value:
                value = self.get_closest_value(
                    item.name, name_map, available_names=available_names
                )
            result[item.id] = value
        return result
