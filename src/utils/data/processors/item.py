from src.core.paths import Path_Config
from src.utils.data.processors.base import BaseProcessor
from src.utils.data.shapes import Item
from src.utils.data.text_matcher import assign_names


class ItemProcessor(BaseProcessor):
    def __init__(self):
        self.dataclass = Item
        self.data_file = Path_Config.items_data
        self.owned_file = Path_Config.scanned_counts
        self.output_file = Path_Config.items_processed

    def map_data(self, items: list[Item], name_map: dict) -> dict:
        pairs = assign_names(name_map, [item.name for item in items])
        # pop: a name shared by two ids must not be counted twice.
        return {item.id: name_map.get(pairs.pop(item.name, None), 0) for item in items}
