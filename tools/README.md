# Exporters

The scripts in this folder convert scanned data into formats other apps can import.

---

## Justin163 Planner

Use the Justin163 Planner exporter to convert your scanned data and generate a file compatible with the planner:

```bash
python -m tools.justin_planner
```

The script will generate:

* **`output/justin_data_final.json`**: The converted and/or merged data compatible with Justin Planner.

### Using an Existing Justin Planner Export

If you already have a Justin163 Planner export and want to merge it with the converted data:

1. Download your existing Justin Planner save (`blue-archive-planner.json`).
2. Place it in:
   **`input/blue-archive-planner.json`**
3. Run the exporter:

   ```bash
   python -m tools.justin_planner
   ```

The exporter will automatically use `input/blue-archive-planner.json` when available.

Alternatively, you can specify a different Justin Planner export using the `--file` option:

```bash
python -m tools.justin_planner --file path/to/blue-archive-planner.json
```

### Optional Arguments

The exporter supports the following options:

| Option                | Description                                                                                                           |
| --------------------- | --------------------------------------------------------------------------------------------------------------------- |
| `-m`, `--max-target`  | Set target stats to **MAX** for newly added characters.                                                               |
| `-f`, `--file <path>` | Path to an existing Justin Planner export to merge with. Uses the default `input/justin_data.json` path when omitted. |
| `-u`, `--update`      | Download the latest community-maintained data before processing.                                                      |

For example:

```bash
python -m tools.justin_planner -m -u
```

After processing, import the generated file **`output/justin_data_final.json`** into Justin163 Planner.

---

## Midokuni Roster URL Format

Use the Midokuni exporter to convert your scanned data into a roster URL compatible with Midokuni:

```bash
python -m tools.midokuni
```

The exporter will generate the Midokuni roster URL after processing your scanned data.

### Optional Arguments

The exporter supports the following options:

| Option                        | Description                                                      |
| ----------------------------- | ---------------------------------------------------------------- |
| `-s`, `--state <blue\|black>` | Set all characters to the specified state.                       |
| `-u`, `--update`              | Download the latest community-maintained data before processing. |

For example:

```bash
python -m tools.midokuni -s blue -u
```

---

## Schale DB Import Format

Use the Schale DB exporter to convert your scanned data into a format compatible with Schale DB:

```bash
python -m tools.schaledb
```

The exporter will generate the Schale DB import data after processing your scanned data.

### Optional Arguments

The exporter supports the following options:

| Option           | Description                                                      |
| ---------------- | ---------------------------------------------------------------- |
| `-l`, `--lock`   | Set the `lock` field to **true** for all characters.             |
| `-u`, `--update` | Download the latest community-maintained data before processing. |

For example, to mark all characters as locked:

```bash
python -m tools.schaledb --lock
```

You can also combine both options:

```bash
python -m tools.schaledb -l -u
```

---

## YuzuTrends Planner

Use the YuzuTrends exporter to convert your scanned data into YuzuTrends' native planner format:

```bash
python -m tools.yuzu_trends
```

The script writes **`output/yuzu_trends_planner.json`**.

### Optional Arguments

| Option            | Description                                                      |
| ----------------- | ---------------------------------------------------------------- |
| `-m`, `--max-target` | Set target stats to **MAX** for every character.                |
| `-u`, `--update`  | Download the latest community-maintained data before processing. |

---

## HTML Roster

Use the HTML exporter to turn your scanned students into a self-contained HTML page:

```bash
python -m tools.html
```

The script writes **`output/students.html`**. Without `--image-base` the portraits show as grey placeholders.

### Optional Arguments

| Option                | Description                                                                 |
| --------------------- | --------------------------------------------------------------------------- |
| `-a`, `--alphabetical`| Sort by name instead of the default game order.                             |
| `-g`, `--group [FIELDS]` | Grouping hierarchy, outermost first. Flag alone = `type,school`.        |
| `--image-base <url>`  | Base URL for `{id}.webp` / `{School}.png` images.                           |
| `-u`, `--update`      | Download the latest community-maintained data before processing.            |

Group fields: `type`, `school`, `club`, `attack`, `armor` (e.g. `-g type,school,club`).

---

## Text Roster

Use the text exporter to turn your scanned students into a plain text file:

```bash
python -m tools.text
```

The script writes **`output/students.txt`**.

### Optional Arguments

| Option                | Description                                                                 |
| --------------------- | --------------------------------------------------------------------------- |
| `-a`, `--alphabetical`| Sort by name instead of the default game order.                             |
| `-g`, `--group [FIELDS]` | Grouping hierarchy, outermost first (same fields as the HTML roster). Flag alone = `type,school`. |
| `-u`, `--update`      | Download the latest community-maintained data before processing.            |

---

# Other tools

## Update data

Runs the same data update the scanner does at startup, without opening the app:

```bash
python -m tools.update_data
python -m tools.update_data --type items
python -m tools.update_data --no-retries
```

`--type` updates one dataset (default: all), `--no-retries` tries each download once.

## Location preview

Draws the resolved locations over a screenshot, so regions can be checked by eye at any resolution:

```bash
python -m tools.location_preview adb
python -m tools.location_preview desktop
python -m tools.location_preview tests/screenshots/1280x720/student_info.png
```

Sources: `desktop` (live game window), `adb` (live device), `screenshot` (newest screenshot file), `screenshot=path.png`, or a plain image path. Extras: `--screen WxH`, `--group <name>`, `--filter <text>`, `--scale <n>`, `--save`, `--no-window`. In the preview window, `s` saves the image and `q` / Esc closes it.
