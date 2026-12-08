import argparse
import logging
import sys

from src.constant import Screen
from src.core.config import Config
from src.core.navigator import ScreenNavigator
from src.core.paths import Path_Config
from src.core.state import ScreenState
from src.locations.space import ScriptSpace
from src.utils.data.processors.currency import CurrencyProcessor
from src.utils.data.processors.equipment import EquipmentProcessor
from src.utils.data.processors.item import ItemProcessor
from src.utils.data.processors.student import StudentProcessor
from src.utils.device.factory import create_device
from src.utils.device.interfaces import DeviceController
from src.utils.sync.data_sync_manager import DataSyncManager

logger = logging.getLogger("BA-Scanner")


def run_post_processing(visited_screens: set[str]):
    """
    Only runs processors if the corresponding screen
    was actually successfully scanned.
    """
    processor_map = {
        Screen.EQUIPMENT: EquipmentProcessor,
        Screen.ITEMS: ItemProcessor,
        Screen.STUDENTS: StudentProcessor,
        Screen.CURRENCIES: CurrencyProcessor,
    }

    for screen_name, ProcessorClass in processor_map.items():
        if screen_name in visited_screens:
            try:
                logger.info(f"Post-processing {screen_name} data...")
                ProcessorClass().process()
            except Exception as e:  # noqa: BLE001
                logger.error(f"Failed to process {screen_name}: {e}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--offline", action="store_true", help="Skip data sync and any network calls"
    )
    args = parser.parse_args()

    Path_Config.OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    # Sync Data
    # Sync if CLI is NOT offline AND settings say Enable Sync is True
    if not args.offline and Config.settings.enable_sync:
        try:
            DataSyncManager().update_from_online()
        except Exception:  # noqa: BLE001, S110
            pass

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
