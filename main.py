import argparse
import sys

from src.core.config import Config
from src.core.navigator import ScreenNavigator
from src.core.paths import Path_Config
from src.core.run_control import run_control
from src.core.screen_graph import SCREEN_GRAPH
from src.core.state import ScreenState
from src.enums.screen import Screen
from src.locations.space import ScriptSpace
from src.utils.device.factory import create_device
from src.utils.device.interfaces import DeviceController
from src.utils.log import get_logger, setup_logging
from src.utils.update.data_update_manager import DataUpdateManager

logger = get_logger("main")


def run_post_processing(visited_screens: set[Screen]):
    """
    Only runs processors if the corresponding screen
    was actually successfully scanned.

    Each screen declares its own processor in the screen graph, so this is a
    graph walk, not a second table to keep in sync.
    """
    for spec in SCREEN_GRAPH.values():
        if spec.processor is None or spec.screen not in visited_screens:
            continue
        try:
            logger.info(f"Post-processing {spec.screen} data...")
            spec.processor().process()
        except Exception as e:  # noqa: BLE001
            logger.error(f"Failed to process {spec.screen}: {e}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--no-update",
        action="store_true",
        help="Don't update the community data (no network calls)",
    )
    args = parser.parse_args()

    setup_logging(debug=Config.settings.debug)
    # Pause/resume commands arrive on stdin (the GUI writes them there).
    run_control.listen()
    Path_Config.OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    # Update the community data first, unless the CLI opted out.
    if not args.no_update and Config.settings.update_data_on_start:
        try:
            DataUpdateManager().update()
        except Exception as exc:  # noqa: BLE001
            logger.warning(f"Data update failed ({exc}) - using the saved data.")

    # Create device controller based on platform
    try:
        device = create_device(Config.settings)
    except ValueError as e:
        logger.error(f"❌ {e}")
        sys.exit(1)

    if not device.connect(Config.settings.adb_retries):
        logger.error("❌ Failed to connect to ADB.")
        sys.exit(1)

    space = ScriptSpace.resolve(device.transform)
    mainpage(device, space)


def mainpage(device: DeviceController, space: ScriptSpace):
    """
    Handles navigation and starts the matching process.
    Logic:
      - If the current screen is None (meaning we're either on Home or on a Page),
        if we're on a Page then a. go Home if that certain screen is finished, b. start immediately.
      - Then loop through each screen defined.
      - Skip already visited screens.
      - If not on the target screen, navigate to it.
        For "Students" and "Student", these are accessed without using the Menu Tab.
      - If navigation is successful, call the matching process (or get info).
    """
    navigator = ScreenNavigator(device, space)
    state = ScreenState(navigator, space)

    if state.run():
        run_post_processing(state.visited)
    else:
        logger.warning("⚠️ Matching process failed or was interrupted.")


if __name__ == "__main__":
    main()
