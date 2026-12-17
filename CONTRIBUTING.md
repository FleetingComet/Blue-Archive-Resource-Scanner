## Contributing

Interested in contributing to the project? Check out the [open issues](https://github.com/FleetingComet/BA-Scanner/issues) to see where you can help.

### Getting Started

A basic understanding of Python is recommended. To get started with development, you'll need the following:

- **Development Tools**: [VSCode](https://code.visualstudio.com/) or another code editor of your choice.
- **Testing Setup**: A working emulator or Android device to test your changes.

If you’re new to Python, you can explore the following resource:

- [Python Beginner’s Guide](https://wiki.python.org/moin/BeginnersGuide)

#### Steps to Contribute

1. **Fork and Clone**: Fork the repository and clone it to your local machine.
2. **Open the Project**: Load the project in VSCode or your preferred editor.
3. **Create a Branch**: If working on a specific issue, create a new branch for your changes. Use the issue name for better organization:
   ```bash
   git checkout -b issue-name
   ```
4. **Make Your Changes**: Implement your fixes or features.
5. **Commit and Push**: Commit your changes with a descriptive message, then push your branch to your fork.
6. **Create a Pull Request**: Open a pull request against the main repository and describe your changes.

---

## Project Structure

```md
Blue-Archive-Scanner/
├── assets/ # Reference images & processed game data
├── config/ # Auto-generated configs
│ ├── settings.json # Launcher saves ADB, multipliers, update prefs here
│ ├── screen_config.json # Enabled screens & grid coordinates
│ └── hotkeys.json # Global stop / pause keys
├── logs/ # Runtime & Scanner logs
├── output/ # Scan results & Justin Planner exports
├── src/ # The scanner package
│ ├── core/ # Coordinates, settings, navigation, scan loop, pause switch
│ ├── enums/ # Small shared enums
│ ├── locations/ # Where things are on screen (regions, search patterns)
│ ├── services/ # One scanner per screen, plus OCR helpers
│ ├── utils/ # OCR, talking to the device, matching, logging, data helpers
│ └── constant.py # Which screens exist and what each one does
├── gui/ # Tkinter control panel (window, panels, components, services)
├── tests/ # pytest suite
├── app.py # Primary entry point: `python -m app` (GUI) / `--tui` (terminal)
├── launch.py # Interactive setup wizard (the terminal flow behind --tui)
├── main.py # Scan driver, run as a child by the GUI/TUI (supports --no-update)
├── requirements.txt
└── pyproject.toml / uv.lock # Dependencies, managed with UV
```

- **`.pyproject.toml and uv.lock`**: I use [UV](https://github.com/astral-sh/uv) for streamlined management of Python packages and dependencies. This tool helps automate tasks such as setting up virtual environments and installing packages.
  - **Using UV**: - Create and set up a virtual environment with Python 3.13.0
    `bash
uv venv --python 3.13.0
` - Activate the virtual environment
    `bash
.\.venv\Scripts\activate
` - Install dependencies listed in the requirements.txt file
    `bash
uv pip install -r requirements.txt
`

---

## How the Scanner Works

### Searching for Images

When the app capture a screenshot, the following steps occur:

1. **Capture**: A screenshot is taken at the device's native resolution (ADB: the device screen; desktop: the game window's client area).
2. **Region Extraction**: The image is cropped to predefined regions (`src/locations/search.py`) based on the target element (name, count, skill level, etc.). Regions are written in script space and mapped onto the real screen (see [Handling Locations and Regions](#handling-locations-and-regions)).
3. **Preprocessing**:
   - Color filtering isolates specific UI elements (e.g., removing backgrounds for `ue_star`, retaining heart colors for `number_in_circle`).
   - Images are converted to binary/grayscale and scaled if too small.
4. The cropped image is processed differently depending on the type of element being detected:
   - **gear**: The cropped image is converted to grayscale and matched against known gear tier image patterns.
   - **star**: The cropped image is analyzed to detect star shapes, which may indicate rarity or rating.
   - **ue_star**: Specific background colors are removed from the cropped image to isolate blue stars, then the image is matched using a blue star detection algorithm.
   - **ue_level**: Non-white colors are removed from the cropped image to isolate level numbers for easier OCR.
   - **number_in_circle**: Only a specific color (hex `3c4e66`) is retained to help extract numbers displayed inside colored circles.
   - **Other types**: The image may be pre-processed in other ways depending on the context.
5. **Text Extraction**: The processed crop is passed to the selected OCR engine through the factory (`src/utils/ocr/engine_factory.py`, `get_engine`). Every engine implements the same interface (`src/utils/ocr/engines/ocr_engine.py`); **RapidOCR** (`src/utils/ocr/engines/rapidocr.py`) is the one available today. It runs inference directly on the NumPy array and returns extracted text, without requiring external binaries or config flags.
6. **Normalization & Matching**: Extracted text is cleaned (`src/utils/ocr/text_util.py`), normalized (e.g., `"Lv.8"` -> `8`, `"MAX"` -> `5` or `10`), and fuzzy-matched against local asset databases to map in-game items to your inventory.

### Handling Locations and Regions

Think of the game screen as a picture drawn on a fixed 1280x720 sheet. Every region and tap point in the code is written on that sheet - we call it **script space**. The real screen has its own size - **device space**. The code converts between the two only at the edges, with `ScriptTransform` (`src/core/script_transform.py`):

- it uses one scale for both directions: `min(width / 1280, height / 720)`;
- script `(0, 0)` is the top-left of the game area, not of the screen (very wide screens have bars on the side);
- `to_device` / `to_script` convert points and boxes; `to_device_length` / `to_script_length` convert plain lengths.

Where to add locations: the tables in `src/locations/` (`screens.py`, `entrypoint.py`, `search.py`). Each entry is one of:

- a plain `Region` or `Location`;
- `Anchored` - a Region/Location plus the screen edge it is measured from (center/right/bottom; left/top if not given);
- `AspectTarget` - values for 16:9, 18:9 (optional) and the widest screen; the code picks between them based on how wide your screen is.

`ScriptSpace.for_screen(size)` does the math once per screen. Read the results as `space.locations.<Path>` (e.g. `space.locations.EntryPointButtons.MENU_TAB`). Don't use the raw table values anywhere else - they are only input.

Two rules that save you from the usual bugs:

- if a value came back in real pixels (an image match, something measured on a screenshot), convert it with `to_script` before tapping it;
- `DeviceController.tap` / `swipe` already convert - don't convert twice.

More detail: [`docs/dev/coordinates.md`](docs/dev/coordinates.md) and [`docs/dev/locations.md`](docs/dev/locations.md).

---

# Handling Screen Navigation

How the scan loop moves between screens: [`docs/dev/scan_loop.md`](docs/dev/scan_loop.md).
