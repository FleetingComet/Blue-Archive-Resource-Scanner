"""
Usage: python -m tools.text
"""

import argparse
from pathlib import Path
from typing import Any

from rich.console import Console

from src.core.paths import Path_Config
from src.utils.data.roster import read_scanned_students
from src.utils.sync.data_sync_manager import DataSyncManager
from tools.utils.grouping import (
    GROUP_FIELDS,
    parse_group_arg,
    sort_key,
    walk_hierarchy,
)

console = Console()


class TextProcessor:
    """Export scanned student data into text."""

    INDENT = "    "

    def __init__(self):
        self.output_file = Path_Config.OUTPUT_DIR / "students.txt"

    def _render(
        self,
        records: list[dict[str, Any]],
        group_aliases: list[str],
    ) -> list[str]:
        """Render records, inserting hierarchical [headers] for group paths."""
        lines: list[str] = []

        for kind, payload in walk_hierarchy(records, group_aliases):
            if kind == "headers":
                for _alias, depth, value in payload:
                    if depth == 0 and lines:
                        lines.append("")  # spacer between top-level sections
                    lines.append(f"{self.INDENT * depth}[{value}]")
            else:
                lines.append(f"{self.INDENT * len(group_aliases)}{payload['line']}")

        return lines

    def process(
        self,
        sort_mode: str = "order",  # "name" (alphabetical) | "order" (DefaultOrder)
        group_by: list[str] | None = None,
    ) -> Path:
        """
        Converts and merges scanned outputs into a single text output file.

        Args:
            sort_mode: Sort students alphabetically ("name") or by DB DefaultOrder ("order").
            group_by: Grouping dimensions, outermost first; keys of GROUP_FIELDS.
        """
        console.print("[bold yellow]Exporting students...[/bold yellow]")

        group_aliases = group_by or []
        scanned = read_scanned_students()

        records: list[dict[str, Any]] = []
        for student in scanned:
            record: dict[str, Any] = {
                "name": student.name,
                "id": student.id,
                "line": student.line,
                "_order": student.order,
            }
            for alias in group_aliases:
                record[alias] = student.meta.get(GROUP_FIELDS[alias], "Unknown")
            records.append(record)

        remapped = sum(student.remapped for student in scanned)
        if remapped:
            console.print(
                f"[yellow]Remapped {remapped} scan(s) to their base-form ids[/yellow]"
            )

        records.sort(key=lambda r: sort_key(r, sort_mode, group_aliases))

        if group_aliases:
            lines = self._render(records, group_aliases)
        else:
            lines = [record["line"] for record in records]

        self.output_file.parent.mkdir(parents=True, exist_ok=True)
        self.output_file.write_text("\n".join(lines) + "\n", encoding="utf-8")

        console.print(f"[bold green]✓ Exported {len(lines)} entries[/bold green]")
        console.print(f"[dim]{self.output_file}[/dim]")

        return self.output_file


def main():
    parser = argparse.ArgumentParser(
        description="Convert and merge scanner output into text format."
    )

    parser.add_argument(
        "-a",
        "--alphabetical",
        action="store_true",
        help="Sort their name into alphabetical",
    )

    parser.add_argument(
        "-g",
        "--group",
        nargs="?",
        const="type,school",
        metavar="FIELDS",
        help=(
            "Grouping hierarchy, outermost first. Comma-separated from: "
            f"{', '.join(GROUP_FIELDS)}. "
            "Example: -g type,school,club,attack (flag alone = type,school)."
        ),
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
        except Exception:  # noqa: BLE001, S110
            pass

    processor = TextProcessor()
    processor.process(
        sort_mode="name" if args.alphabetical else "order",
        group_by=parse_group_arg(args.group) if args.group else None,
    )


if __name__ == "__main__":
    main()
