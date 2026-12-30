from dataclasses import MISSING, fields
from pathlib import Path
from typing import Any

from src.core.config import current_server
from src.utils.data.io import read_json, read_json_or, write_json
from src.utils.data.text_matcher import assign_names
from src.utils.log import get_logger

logger = get_logger("processors")


class BaseProcessor:
    dataclass: type[Any] | None = None
    data_file: Path | None = None
    owned_file: Path | None = None
    output_file: Path | None = None

    def load_data(self) -> list[dict]:
        data = read_json(self.data_file)

        return data if isinstance(data, list) else []

    def load_owned_data(self) -> dict:
        return read_json_or(self.owned_file, {})

    def process_json(self, raw_data: list[dict]) -> list[Any]:
        if not self.dataclass:
            return []
        known = {field.name for field in fields(self.dataclass)}
        return [
            self.dataclass(**{k: v for k, v in item.items() if k in known})
            for item in raw_data
            if self.validate_item(item)
        ]

    def validate_item(self, item: dict) -> bool:
        if not self.dataclass:
            return False

        # Only fields without a default are required: optional fields such as
        # name_jp/name_cn may be absent from a row (older data, test fixtures).
        required = [
            field.name
            for field in fields(self.dataclass)
            if field.default is MISSING and field.default_factory is MISSING
        ]
        return all(name in item for name in required)

    def save_result(self, result: Any):
        write_json(self.output_file, result)

    def assign_counts(
        self,
        items: list[Any],
        name_map: dict,
        canonical_ids: dict[str, int] | None = None,
    ) -> dict[int, int]:
        """Scanned count per item id: pair names once, share a name with one id only."""
        # Scanned names come from the configured server's client, so pair
        # against that server's name (English fallback in name_of).
        server = current_server()
        known = [server.name_of(item) for item in items]
        pairs = assign_names(scanned=name_map, known=known)
        # Canonical ids are keyed by English name; translate to this server's.
        by_english = {item.name: server.name_of(item) for item in items}
        canonical = {
            by_english.get(name, name): item_id
            for name, item_id in (canonical_ids or {}).items()
        }
        owners = {server.name_of(item): item.id for item in reversed(items)} | canonical
        return {
            item.id: (
                name_map.get(pairs.get(server.name_of(item)), 0)
                if owners[server.name_of(item)] == item.id
                else 0
            )
            for item in items
        }

    def map_data(self, data_items: list[Any], owned_data: dict) -> Any:
        raise NotImplementedError

    def process(self):
        data = self.load_data()
        items = self.process_json(data)
        owned_data = self.load_owned_data()
        result = self.map_data(items, owned_data)
        self.save_result(result)
        logger.info(f"Data saved to {self.output_file}")
