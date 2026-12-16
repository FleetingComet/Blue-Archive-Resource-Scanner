# Adding a roster exporter

Exporters live in `tools/`. They turn the scanner's output into a format
another app can import (planners, roster URLs, HTML reports). This guide lists
the rules every exporter follows, so a new one stays small.

## 1. Start from the roster, never from raw JSON

`src/utils/data/roster.py` is the one entry point for scanned students. It
reads `output/students_final_values.json`, matches each scan against the
processed-student DB, maps dual-style students to their base form, normalizes
stats, and gives you one record per scanned character:

```python
from src.utils.data.roster import read_scanned_students

for student in read_scanned_students():
    student.id        # canonical (base-form) id, str
    student.raw_id    # id exactly as captured
    student.name      # DB name when known, else the captured name
    student.stats     # normalize_stats() output (level, star, gear1..3, ex, ...)
    student.meta      # DB row ({School, BulletType, DefaultOrder, ...}) or {}
    student.order     # DB DefaultOrder, UNKNOWN_ORDER when unmatched
    student.remapped  # the scan was an alternate form resolved to another id
    student.has_bond_gear
    student.line      # "Hina (Dress): UE*3-50 MMMM 10/10/10 25/25/25"
```

Do not read `Path_Config.final_students` yourself, and do not redo id
resolution (`match_meta`, `resolve_base_id`, `normalize_stats`). If several
exporters need a field that a record does not have, add it to `ScannedStudent`
instead of to one exporter.

## 2. Reuse the shared helpers

| Need | Use |
| --- | --- |
| Paths to inputs/outputs | `src.core.paths.Path_Config` |
| JSON read/write | `src.utils.data.io.read_json` (strict: `None` if missing, `CorruptJSONError` if damaged) / `read_json_or` (default only for a missing file) / `write_json` / `write_text` |
| Grouping, sorting, hierarchy rendering | `tools.utils.grouping` (`GROUP_FIELDS`, `parse_group_arg`, `sort_key`, `walk_hierarchy`) |
| Max stat values | `MAX_STATS`, `MAX_BOND_GEAR` from `src.utils.data.stat_normalization` |
| Per-style ids | `src.utils.data.student_matching.iter_style_ids` |
| Data sync (`--online`) | `src.utils.sync.data_sync_manager.DataSyncManager` |

If two exporters need the same logic and it is not in one of these modules
yet, put it in `src/utils/data/` first, then use it from both.

## 3. The exporter shape

Every exporter is a class. Its paths are built in `__init__`, `process()` does
the work and returns the path it wrote, and `main()` holds the argparse setup:

```python
"""
Usage: python -m tools.my_exporter
"""

import argparse
from pathlib import Path

from rich.console import Console

from src.core.paths import Path_Config
from src.utils.data.roster import read_scanned_students
from src.utils.sync.data_sync_manager import DataSyncManager

console = Console()


class MyExporter:
    """Transforms scanned students into <target> format."""

    def __init__(self, output_filename: str = "my_export.json"):
        self.output_file = Path_Config.OUTPUT_DIR / output_filename

    def process(self) -> Path:
        console.print("[bold yellow]Processing My Export...[/bold yellow]")

        entries = []
        remapped = 0
        for student in read_scanned_students():
            remapped += student.remapped
            entries.append(
                {
                    "id": student.id,
                    "name": student.name,
                    "level": int(student.stats["level"]),
                }
            )

        if remapped:
            console.print(
                f"[yellow]Remapped {remapped} scan(s) to their base-form ids[/yellow]"
            )

        self.output_file.parent.mkdir(parents=True, exist_ok=True)
        self.output_file.write_text("...", encoding="utf-8")
        console.print(f"[bold green]✓ Exported {len(entries)} entries[/bold green]")
        return self.output_file


def main():
    parser = argparse.ArgumentParser(description="Convert scanner output into ...")
    parser.add_argument(
        "-o",
        "--online",
        action="store_true",
        help="Download the latest community-maintained data before processing.",
    )
    args = parser.parse_args()

    if args.online:
        try:
            DataSyncManager().update_from_online()
        except Exception:  # noqa: BLE001
            pass

    MyExporter().process()


if __name__ == "__main__":
    main()
```

Guidelines:

- One exporter per file. The file name is the CLI module (`python -m tools.my_exporter`).
- Write outputs under `Path_Config.OUTPUT_DIR` (gitignored). Never write into the repo root.
- Print a short summary, not a wall of text. Use `rich` like the other tools.
- Keep target-specific constants (`CATEGORY_NAME_MAP`, `BASE_URL`, ...) as class
  attributes, so the whole mapping is in one place.

## 4. Test it

Put tests in `tests/`. The `path_config` fixture (`tests/conftest.py`) points
every `Path_Config` path at a per-test `tmp_path`, so you can write a small
`students_processed.json` and `students_final_values.json`, and check the
exported file without touching real data:

```python
import json


def test_my_export(path_config):
    path_config.students_processed.write_text(json.dumps([{"id": 10098, "name": "Hoshino"}]))
    path_config.final_students.write_text(
        json.dumps({"characters": [{"id": 10098, "current": {"star": 5}}]})
    )

    from tools.my_exporter import MyExporter

    exporter = MyExporter()
    output = exporter.process()

    assert output.exists()
```

Run the suite with `pytest -q`. The screenshot tests in
`tests/test_ocr_screenshots.py` also run when `tests/screenshots/` has
fixtures.

## 5. Show it in the GUI (optional)

The GUI Tools tab reads `gui/registry.py`. Add a `Tool(...)` entry with the
module name, its argparse options as `Option(...)` values, and the files it
`reads` / `writes` through `Path_Config`. If you skip this, the exporter still
works from the command line.

## Checklist

- [ ] Uses `read_scanned_students()` instead of raw `final_students.json`
- [ ] Paths come from `Path_Config`; output goes to `OUTPUT_DIR`
- [ ] Grouping/sorting uses `tools.utils.grouping` (if applicable)
- [ ] Max values come from `stat_normalization` (if applicable)
- [ ] `process()` returns the written path; `main()` supports `--online`
- [ ] At least one test using the `path_config` fixture
- [ ] Added to `gui/registry.py` (optional)
- [ ] Docstring starts with `Usage: python -m tools.<name>`
