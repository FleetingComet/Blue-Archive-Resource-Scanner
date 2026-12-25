from src.core.paths import Path_Config
from src.utils.data.processors.base import BaseProcessor
from src.utils.data.shapes import Item

# Database names shared by several ids: the id that gets the scanned count.
# 200001 is the redeemable version of the shards, 200003 the ordinary one.
CANONICAL_IDS = {"Credit Card Shards": 200003}


class ItemProcessor(BaseProcessor):
    def __init__(self):
        self.dataclass = Item
        self.data_file = Path_Config.items_data
        self.owned_file = Path_Config.scanned_counts
        self.output_file = Path_Config.items_processed

    def map_data(self, items: list[Item], name_map: dict) -> dict:
        return self.assign_counts(items, name_map, CANONICAL_IDS)
