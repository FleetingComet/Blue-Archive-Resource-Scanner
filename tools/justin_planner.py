"""
Usage: python -m tools.justin_planner
"""

import argparse
from pathlib import Path
from typing import Any, ClassVar

from rich.console import Console

from src.core.paths import Path_Config
from src.utils.data.io import read_json, write_json
from src.utils.data.stat_normalization import normalize_stats
from src.utils.data.student_matching import index_students, match_meta
from src.utils.sync.data_sync_manager import DataSyncManager

console = Console()


class JustinPlannerProcessor:
    """
    Transforms and merges scanned scanner outputs (Equipment, Items, Students)
    into a unified export file compatible with Justin's Blue Archive Planner.
    """

    CATEGORY_NAME_MAP: ClassVar[dict[str, str]] = {
        "WeaponExpGrowthA": "Spring",
        "WeaponExpGrowthB": "Hammer",
        "WeaponExpGrowthC": "Barrel",
        "WeaponExpGrowthZ": "Needle",
    }

    CURRENCY_NAME_MAP: ClassVar[dict[str, str]] = {
        "1": "Credit",
        "2": "Pyroxene",
    }
    SUPPORTED_CURRENCY_NAMES: ClassVar[frozenset[str]] = frozenset(
        CURRENCY_NAME_MAP.values()
    )

    EQUIPMENT_CATEGORIES: ClassVar[frozenset[str]] = frozenset(
        {
            "Hat",
            "Gloves",
            "Shoes",
            "Bag",
            "Badge",
            "Hairpin",
            "Charm",
            "Watch",
            "Necklace",
        }
    )

    SPECIAL_ITEM_MAP: ClassVar[dict[int, str]] = {
        7: "ArenaCoin",
        8: "RaidToken",
        9: "RareRaidToken",
        60: "JECoin",
        61: "BountyCoin",
        70: "EliminationRaidToken",
        71: "RareEliminationRaidToken",
    }
    """
    | 7 (Total Assault Coin)
    | 8 (Tactical Challenge Coin)
    | 9 (Advanced Total Assault Coin)
    | 60 (Joint Firing Drill Coin)
    | 61 (Bounty Coins)
    | 70 (Grand Assault Coin)
    | 71 (Advanced Grand Assault Coin).
    """

    EXP_ITEM_MAP: ClassVar[dict[int, str]] = {
        10: "XP_1",  # Novice Activity Report
        11: "XP_2",  # Normal Activity Report
        12: "XP_3",  # Advanced Activity Report
        13: "XP_4",  # Superior Activity Report
    }

    MAX_STATS: ClassVar[dict[str, Any]] = {
        "level": "90",
        "ue_level": "60",
        "bond": "100",
        "ex": "5",
        "basic": "10",
        "passive": "10",
        "sub": "10",
        "gear1": "10",
        "gear2": "10",
        "gear3": "10",
        "book_hp": "25",
        "book_atk": "25",
        "book_heal": "25",
        "star": 5,
        "ue": 4,
    }

    DEFAULT_TEMPLATE: ClassVar[dict[str, Any]] = {
        "import_type": "partial",
        "characters": [],
        "owned_materials": {},
    }

    def __init__(self):
        self.equipment_file = Path_Config.final_equipment
        self.items_file = Path_Config.final_items
        self.students_file = Path_Config.final_students
        self.currency_file = Path_Config.final_currencies
        self.input_file = Path_Config.justin_planner_data
        self.output_file = Path_Config.justin_planner_merged_output

    def _transform_equipment(
        self, grouped_data: dict[str, dict[str, Any]]
    ) -> dict[str, Any]:
        """Transforms equipment and growth material keys to Justin Planner format."""
        transformed: dict[str, Any] = {}
        for category, items in grouped_data.items():
            if not isinstance(items, dict):
                continue
            transformed_category = self.CATEGORY_NAME_MAP.get(category, category)
            is_equipment = category in self.EQUIPMENT_CATEGORIES
            for key, value in items.items():
                if category == "Exp":
                    new_key = f"GXP_{key}"
                elif is_equipment and key == "0":
                    new_key = f"G_{category}"
                else:
                    new_key = f"T{key}_{transformed_category}"
                transformed[new_key] = value
        return transformed

    def _transform_items(self, item_data: dict[str, Any]) -> dict[str, Any]:
        """Transforms special item IDs into Justin Planner currency keys."""
        transformed = dict(item_data)

        for mapping in (self.SPECIAL_ITEM_MAP, self.EXP_ITEM_MAP):
            for item_id, planner_key in mapping.items():
                # Support both integer and string JSON keys.
                for candidate in (str(item_id), item_id):
                    if candidate in transformed:
                        transformed[planner_key] = transformed.pop(candidate)
                        break
        return transformed

    def _transform_currencies(self, currencies: dict[str, Any]) -> dict[str, int]:
        """Transforms scanned currency counts into Justin Planner format."""
        transformed: dict[str, int] = {}

        for key, value in currencies.items():
            key_str = str(key)
            planner_key = self.CURRENCY_NAME_MAP.get(key_str)
            if planner_key is None and key_str in self.SUPPORTED_CURRENCY_NAMES:
                planner_key = key_str

            # Ignore unsupported currencies, including AP
            if planner_key is None:
                continue

            try:
                transformed[planner_key] = int(str(value).replace(",", ""))
            except (TypeError, ValueError):
                console.print(
                    f"[yellow]Skipping invalid currency count: {key}={value!r}[/yellow]"
                )

        return transformed

    def _get_target_stats(
        self,
        current_stats: dict[str, Any],
        set_max_target: bool,
        has_bond_gear: bool = False,
    ) -> dict[str, Any]:
        """Generates target stats (MAX stats or matching current stats)."""
        if not set_max_target:
            return dict(current_stats)

        return {
            **current_stats,
            **self.MAX_STATS,
            "bond_gear": "2" if has_bond_gear else "0",
        }

    @staticmethod
    def _resolve_character_id(
        char: dict[str, Any],
        meta: dict[str, Any],
        base_id: Any,
    ) -> str:
        """Canonical id: resolved base form -> name-match id -> raw passthrough."""
        if base_id is not None:
            return str(base_id)
        if isinstance(meta.get("id"), int):
            return str(meta["id"])
        return str(char.get("id", ""))

    def _merge_character(
        self,
        char: dict[str, Any],
        by_id: dict,
        by_name: dict,
        existing_chars_map: dict[str, dict[str, Any]],
        set_max_target: bool,
    ) -> bool:
        """Merge one scanned character into existing_chars_map. Returns True if remapped."""
        meta, base_id = match_meta(char, by_id, by_name)
        char_id = self._resolve_character_id(char, meta, base_id)
        remapped = str(char.get("id", "")) != char_id

        current_stats = normalize_stats(char.get("current", {}))
        has_bond_gear = bool(meta.get("hasBondGear", False))

        existing = existing_chars_map.get(char_id)
        if existing is not None:
            # Preserve user's custom target/settings; refresh current + metadata.
            existing["current"] = current_stats
            existing["hasBondGear"] = has_bond_gear
        else:
            existing_chars_map[char_id] = {
                "id": char_id,
                "name": meta.get("name") or char.get("name", ""),
                "current": current_stats,
                "target": self._get_target_stats(
                    current_stats, set_max_target, has_bond_gear
                ),
                "hasBondGear": has_bond_gear,
            }
        return remapped

    def process(
        self,
        set_max_target: bool = False,
        base_file_path: str | Path | None = None,
    ) -> Path:
        """
        Converts and merges scanned outputs into a single Justin Planner output file.

        Args:
            set_max_target: If True, sets new characters' target stats to MAX (90, EX 5, 10/10/10, etc.).
            base_file_path: Path to an existing Justin Planner JSON to merge into.
        """
        console.print("[bold yellow]Processing Justin Planner Export...[/bold yellow]")

        equipment_raw = read_json(self.equipment_file)
        items_raw = read_json(self.items_file)
        currencies_raw = read_json(self.currency_file)
        students_raw = read_json(self.students_file)

        # Shared lookups: dual-style scans resolve to their base form
        by_id, by_name = index_students()

        # Transform materials
        transformed_equipment = self._transform_equipment(equipment_raw)
        transformed_items = self._transform_items(items_raw)
        transformed_currencies = self._transform_currencies(currencies_raw)
        new_materials = {
            **transformed_equipment,
            **transformed_items,
            **transformed_currencies,
        }

        # Load base/existing Planner file or default template
        base_path = base_file_path or self.input_file
        planner_data = read_json(base_path)
        if not planner_data:
            planner_data = dict(self.DEFAULT_TEMPLATE)

        # Merge Owned Materials
        planner_data["owned_materials"] = {
            **planner_data.get("owned_materials", {}),
            **new_materials,
        }

        existing_chars_map: dict[str, dict[str, Any]] = {}
        for char in planner_data.get("characters", []):
            if not isinstance(char, dict) or "id" not in char:
                continue
            meta, base_id = match_meta(char, by_id, by_name)
            char_id = self._resolve_character_id(char, meta, base_id)
            if char_id in existing_chars_map:
                console.print(
                    f"[yellow]Duplicate character id {char_id} in base file;"
                    " keeping first occurrence.[/yellow]"
                )
                continue
            # Preserve the original dict so user targets/settings survive.
            existing_chars_map[char_id] = char

        remapped = 0
        for char in students_raw.get("characters", []):
            if self._merge_character(
                char, by_id, by_name, existing_chars_map, set_max_target
            ):
                remapped += 1

        planner_data["characters"] = list(existing_chars_map.values())

        write_json(self.output_file, planner_data)
        if remapped:
            console.print(
                f"[yellow]Remapped {remapped} scan(s) to their base-form ids[/yellow]"
            )
        console.print(
            f"[bold green]✔ Successfully exported Justin Planner data to:[/bold green] \n{self.output_file}"
        )
        return self.output_file


def main():
    parser = argparse.ArgumentParser(
        description="Convert and merge scanner output into Justin Planner format."
    )
    parser.add_argument(
        "-m",
        "--max-target",
        action="store_true",
        help="Set target stats to MAX for newly added characters.",
    )
    parser.add_argument(
        "-f",
        "--file",
        type=str,
        default=None,
        help="Path to an existing Justin Planner export file to merge with. Leave it empty for default path",
    )
    parser.add_argument(
        "-o",
        "--online",
        action="store_true",
        help="Download the latest community-maintained data before processing.",
    )
    args = parser.parse_args()

    # try update processed data
    if args.online:
        try:
            DataSyncManager().update_from_online()
        except Exception as exc:  # noqa: BLE001
            console.print(f"[yellow]Online update skipped: {exc}[/yellow]")

    processor = JustinPlannerProcessor()
    processor.process(set_max_target=args.max_target, base_file_path=args.file)


if __name__ == "__main__":
    main()
