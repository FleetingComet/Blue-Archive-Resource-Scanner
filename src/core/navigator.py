import logging
from dataclasses import dataclass

from src.constant import KNOWN_SCREENS, MENU_TAB_KEYWORDS, TEMPLATE_BUTTONS, Screen
from src.core.area import Location, Region
from src.core.config import Config
from src.core.paths import Path_Config
from src.enums.ExtractionMode import ExtractionMode
from src.locations.space import ScriptSpace
from src.utils.data.text_matcher import find_closest
from src.utils.device.interfaces import DeviceController
from src.utils.ocr.extract import crop_image
from src.utils.ocr.matchers import find_template_location
from src.utils.ocr.ocr_helper import extract_text
from src.utils.ocr.preprocessor import preprocess_image_for_ocr
from src.utils.wait_utils import wait, wait_until

logger = logging.getLogger("BA-Scanner")


@dataclass
class NavigationResult:
    success: bool
    screen_detected: str = ""
    error_msg: str | None = None


class ScreenNavigator:

    def __init__(self, device: DeviceController, space: ScriptSpace):
        """
        Initialize the ScreenNavigator with an DeviceController.
        """
        self.device: DeviceController = device
        self.space = space
        self.BUTTON_MAP = {
            "home": space.locations.EntryPointButtons.HOME,
            "first_student": space.locations.StudentList.FIRST_STUDENT,
            "menu": space.locations.EntryPointButtons.MENU_TAB,
        }

        self.KNOWN_SCREENS = KNOWN_SCREENS

    def _get_screenshot(self):
        """Get screenshot from DeviceController"""
        return self.device.capture_screenshot()

    def identify_screen(self) -> Screen | None:
        """
        Returns the detected screen (fuzzy matched) or None if not found.
        """
        wait(0.5, nav=True)
        image = self._get_screenshot()

        if image is None:
            return None

        text = self._ocr_region(image, self.space.locations.EntryPointTitles.PAGE)
        first_word = text.split()[0] if text.split() else ""
        matched = find_closest(first_word, self.KNOWN_SCREENS)
        detected = Screen(matched) if matched else None
        logger.debug(
            f"[dim]identify_screen: raw={text!r} -> matched={detected!r}[/dim]"
        )
        return detected

    def _check_asset_in_region(
        self, region: Region, asset_name: str, threshold: float
    ) -> bool:
        """Generic helper for template matching in a specific region."""
        img = self._get_screenshot()
        if img is None:
            return False

        crop = crop_image(img, region, self.space.transform)
        asset_path = Path_Config.IMAGES_DIR / f"{asset_name}.png"

        return (
            find_template_location(
                crop, asset_path, threshold, scale=self.space.transform.scale
            )
            is not None
        )

    def at_home(self) -> bool:
        """
        Check if the user is currently at the home screen by image matching.
        Returns True if the menu button is detected.
        """
        return self._check_asset_in_region(
            self.space.locations.Home.MENU_REGION, "menu_button", 0.65
        )

    def at_page(self) -> bool:
        """
        Check if the user is currently at the main page by image matching.
        Returns True if the home button is detected.
        """
        return self._check_asset_in_region(
            self.space.locations.Page.MENU_REGION, "home_button", 0.8
        )

    def ensure_at_home(self) -> NavigationResult:
        """
        Ensure device is on the Home screen.
        Repeatedly taps the home button until the Home screen is confirmed.
        """
        if self.at_home():
            return NavigationResult(success=True, screen_detected="Home")

        button = self.determine_button("home")

        max_attempts = 10

        for attempt in range(max_attempts):
            self.device.tap(int(button.random_point().x), int(button.random_point().y))
            wait(2.0, nav=True)

            # if wait_until(self.at_home, timeout=5.0, nav=True):
            if self.at_home():
                logger.debug(
                    f"[green]ensure_at_home: reached Home on attempt {attempt}[/green]"
                )
                return NavigationResult(success=True, screen_detected="Home")

        logger.debug(f"[red]ensure_at_home: failed after {max_attempts} attempts[/red]")
        return NavigationResult(success=False, error_msg="Failed to reach Home")

    def ensure_menu_state(
        self, should_open: bool, max_attempts: int = 5
    ) -> NavigationResult:
        """Toggles the Menu Tab until the target state is reached."""
        if self.is_menu_tab_open() == should_open:
            return NavigationResult(success=True, screen_detected="MenuStateOK")

        action = "Opening" if should_open else "Closing"
        logger.info(f"[bold yellow]{action} Menu Tab[/bold yellow]")

        for _ in range(max_attempts):
            self.press_menu_tab()
            wait(1.5, nav=True)

            # if wait_until(
            #     lambda: self.is_menu_tab_open() == should_open, timeout=3, nav=True
            # ):
            if self.is_menu_tab_open() == should_open:
                logger.info(
                    f"[green]Successfully {'opened' if should_open else 'closed'} Menu Tab[/green]"
                )
                return NavigationResult(
                    success=True, screen_detected="MenuStateAdjusted"
                )

        error_msg = f"Failed to {'open' if should_open else 'close'} Menu Tab after {max_attempts} attempts"
        logger.error(f"[red]{error_msg}[/red]")
        return NavigationResult(success=False, error_msg=error_msg)

    def navigate_to_target(self, location: str, in_menu_tab: bool) -> NavigationResult:
        """Navigate to a target button location with state verification."""

        res = self.ensure_menu_state(in_menu_tab)
        if not res.success:
            return res

        point = self._resolve_tap_point(location)
        if point is None:
            return NavigationResult(
                success=False, error_msg=f"Could not find {location}"
            )

        self.device.tap(int(point.x), int(point.y))
        wait(2.0, nav=True)

        detected = self.identify_screen()
        logger.debug(
            f"[dim]navigate_to_target: wanted={location!r}, detected={detected!r}[/dim]"
        )
        return NavigationResult(
            success=detected is not None, screen_detected=str(detected or "")
        )

    def _resolve_tap_point(self, location: str) -> Location | None:
        """Script-space tap point for a named button or template."""
        if location in TEMPLATE_BUTTONS:
            image = self._get_screenshot()
            if image is None:
                return None

            matched = find_template_location(
                image,
                Path_Config.PROJECT_ROOT / TEMPLATE_BUTTONS[location],
                threshold=0.8,
                scale=self.space.transform.scale,
            )
            if matched is None:
                return None

            # The match is measured in device-space screenshot pixels:
            # convert it back through the session transform before tapping.
            return self.space.transform.to_script_region(matched).random_point()

        button = self.determine_button(location)
        return button.random_point() if button else None

    def press_menu_tab(self):
        """
        Tap the menu tab button to open the menu tab.
        """
        button: Region = self.determine_button("menu")
        if button:
            point = button.random_point(2)
            self.device.tap(int(point.x), int(point.y))
            # wait(0.8, nav=True)
            wait_until(self.is_menu_tab_open, timeout=3, nav=True)

    def is_menu_tab_open(self) -> bool:
        """
        Checks if 'Menu Tab' text is visible in the menu tab region.
        Returns True if open, False otherwise.
        """
        image = self._get_screenshot()
        if image is None:
            return False

        text = self._ocr_region(
            image, self.space.locations.EntryPointTitles.MENU_TAB
        ).lower()
        keywords = MENU_TAB_KEYWORDS[Config.settings.language]
        is_open = any(kw in text for kw in keywords)
        logger.debug(f"[dim]is_menu_tab_open: text={text!r} -> {is_open}[/dim]")
        return is_open

    def determine_button(self, name: str) -> Region | None:
        return self.BUTTON_MAP.get(name)

    def _ocr_region(
        self, image, region: Region, mode: ExtractionMode = ExtractionMode.TEXT
    ) -> str:
        """Crop → preprocess → OCR → normalise to a single line."""
        crop = crop_image(image, region, self.space.transform)
        pre = preprocess_image_for_ocr(crop, mode=mode)
        if pre is None:
            return ""
        return extract_text(pre).replace("\r", "").replace("\n", " ").strip()
