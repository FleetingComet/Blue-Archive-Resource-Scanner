from src.core.paths import Path_Config
from src.utils.data.processors.base import BaseProcessor
from src.utils.data.shapes import Item
from src.utils.data.text_matcher import assign_names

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
        pairs = assign_names(scanned=name_map, known=[item.name for item in items])
        # One id per name, so a shared name is never counted twice.
        owners = {item.name: item.id for item in reversed(items)} | CANONICAL_IDS
        return {
            item.id: (
                name_map.get(pairs.get(item.name), 0)
                if owners[item.name] == item.id
                else 0
            )
            for item in items
        }
