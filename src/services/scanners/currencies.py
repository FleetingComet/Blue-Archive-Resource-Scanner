
from src.core.paths import Path_Config
from src.enums.extraction_mode import ExtractionMode
from src.locations.space import ScriptSpace
from src.utils.data.io import update_count
from src.utils.device.interfaces import DeviceController
from src.utils.ocr.extract import extract_from_region
from src.utils.log import get_logger

logger = get_logger("currencies")

CURRENCY_NAMES = ("AP", "CREDIT", "PYROXENE")


def get_currencies(device: DeviceController, space: ScriptSpace) -> bool:
    image = device.capture_screenshot()

    if image is None:
        return False

    owned_currencies_file = Path_Config.scanned_currencies

    for name in CURRENCY_NAMES:
        region = getattr(space.locations.SearchPattern, name)
        how_many = extract_from_region(
            image, region, space.transform, mode=ExtractionMode.NUMBER
        )  # reuse
        logger.info(
            f"[bold yellow]Detected[/bold yellow] [bold]Currency[/bold] {name}: [cyan]{how_many}[/cyan]"
        )

        if name == "AP":
            AP = how_many.split("/", 1)
            AP = {"Remaining": AP[0], "Max": AP[-1]}
            update_count(owned_currencies_file, name.title(), AP)
        else:
            update_count(owned_currencies_file, name.title(), how_many)

    return True
