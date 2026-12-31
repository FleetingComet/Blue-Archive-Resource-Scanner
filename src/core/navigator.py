from dataclasses import dataclass

from src.constants.templates import (
    DIALOG_CLOSE_TEMPLATE,
    HOME_BUTTON_TEMPLATE,
    MENU_BUTTON_TEMPLATE,
    MENU_BUTTON_TEMPLATES,
    MENU_TAB_OPEN_TEMPLATE,
    SCREEN_TITLE_TEMPLATES,
    STUDENTS_LIST_TEMPLATE,
)
from src.core.area import Location, Region
from src.core.config import Config
from src.core.screen_graph import KNOWN_SCREENS
from src.enums.extraction_mode import ExtractionMode
from src.enums.screen import Screen
from src.locations.space import ScriptSpace
from src.utils.data.text_matcher import find_closest
from src.utils.device.interfaces import DeviceController
from src.utils.log import get_logger
from src.utils.matching import templates
from src.utils.ocr.extract import crop_image
from src.utils.ocr.ocr_helper import extract_text
from src.utils.ocr.preprocessor import preprocess_image_for_ocr
from src.utils.wait_utils import wait, wait_until

logger = get_logger("navigator")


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

        # A real dialog is in the way (the menu tab panel has the same
        # close glyph/symbol, hence the guard): dismiss it, then re-read the
        # screen underneath instead of the blocked one.
        if (
            self.is_dialog_open(image)
            and not self._menu_tab_title_visible(image)
            and self.dismiss_dialog()
        ):
            image = self._get_screenshot()
            if image is None:
                return None

        detected = self._identify_screen_by_title(image)
        if detected is not None:
            return detected

        text = self._ocr_region(image, self.space.locations.EntryPointTitles.PAGE)
        first_word = text.split()[0] if text.split() else ""
        matched = find_closest(first_word, self.KNOWN_SCREENS)
        detected = Screen(matched) if matched else None
        logger.debug(
            f"[dim]identify_screen: OCR fallback raw={text!r} -> matched={detected!r}[/dim]"
        )
        return detected

    def _identify_screen_by_title(self, image) -> Screen | None:
        """Page-title templates first; None leaves the caller to OCR."""
        crop = crop_image(
            image, self.space.locations.EntryPointTitles.PAGE, self.space.transform
        )
        candidates = {
            screen: SCREEN_TITLE_TEMPLATES[screen] for screen in self.KNOWN_SCREENS
        }
        result = templates.best_of(crop, candidates, scale=self.space.transform.scale)
        if result is None:
            # The list and detail titles are near-identical (one letter in
            # global, the same word in JP), so best_of leaves this family
            # undecided. The student-list subheader bar separates them.
            title = templates.score(
                crop, candidates[Screen.STUDENTS], scale=self.space.transform.scale
            )
            if title.score >= 0.6:
                return self._students_family_screen(image, title.score)
            return None
        detected, score, runner_up = result
        logger.debug(
            f"[dim]identify_screen: title template {detected!r} "
            f"score={score:.3f} runner_up={runner_up:.3f}[/dim]"
        )
        if detected is Screen.STUDENTS:
            return self._students_family_screen(image, score)
        return detected

    def _students_family_screen(self, image, title_score: float) -> Screen:
        """Students list vs student detail, by the list subheader bar."""
        has_list_bar = templates.check(
            image,
            STUDENTS_LIST_TEMPLATE,
            scale=self.space.transform.scale,
            threshold=0.8,
        )
        detected = Screen.STUDENTS if has_list_bar else Screen.STUDENT
        logger.debug(
            f"[dim]identify_screen: student family title={title_score:.3f} "
            f"list_bar={has_list_bar} -> {detected!r}[/dim]"
        )
        return detected

    def _check_asset_in_region(
        self, region: Region, asset_name: str, threshold: float
    ) -> bool:
        """Generic helper for template matching in a specific region.

        ``asset_name`` is a template path relative to
        ``assets/images/templates/`` (resolved per server, see
        ``src/utils/matching/templates.py``).
        """
        img = self._get_screenshot()
        if img is None:
            return False

        return templates.check_in_region(
            img,
            asset_name,
            region,
            self.space.transform,
            threshold=threshold,
        )

    def at_home(self) -> bool:
        """
        Check if the user is currently at the home screen by image matching.
        Returns True if the menu button is detected.
        """
        return self._check_asset_in_region(
            self.space.locations.Home.MENU_REGION, MENU_BUTTON_TEMPLATE, 0.65
        )

    def at_page(self) -> bool:
        """
        Check if the user is currently at the main page by image matching.
        Returns True if the home button is detected.
        """
        return self._check_asset_in_region(
            self.space.locations.Page.MENU_REGION, HOME_BUTTON_TEMPLATE, 0.8
        )

    def ensure_at_home(self) -> NavigationResult:
        """
        Ensure device is on the Home screen.
        Repeatedly taps the home button until the Home screen is confirmed.
        """
        if self.at_home():
            return NavigationResult(success=True, screen_detected="Home")

        button = self.determine_button("home")
        if button is None:
            return NavigationResult(success=False, error_msg="No home button location")

        max_attempts = 10

        for attempt in range(max_attempts):
            point = button.random_point()
            self.device.tap(int(point.x), int(point.y))
            wait(2.0, nav=True)

            # if wait_until(self.at_home, timeout=5.0, nav=True):
            if self.at_home():
                logger.debug(
                    f"[green]ensure_at_home: reached Home on attempt {attempt}[/green]"
                )
                return NavigationResult(success=True, screen_detected="Home")

        logger.debug(f"ensure_at_home: failed after {max_attempts} attempts")
        return NavigationResult(success=False, error_msg="Failed to reach Home")

    def ensure_menu_state(
        self, should_open: bool, max_attempts: int = 5
    ) -> NavigationResult:
        """Toggles the Menu Tab until the target state is reached."""
        if self.is_menu_tab_open() == should_open:
            return NavigationResult(success=True, screen_detected="MenuStateOK")

        action = "Opening" if should_open else "Closing"
        logger.info(f"{action} Menu Tab")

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
        logger.error(error_msg)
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
        if location in MENU_BUTTON_TEMPLATES:
            image = self._get_screenshot()
            if image is None:
                return None

            matched = templates.find(
                image,
                MENU_BUTTON_TEMPLATES[location],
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
        button: Region | None = self.determine_button("menu")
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

        if self._menu_tab_title_visible(image):
            logger.debug("is_menu_tab_open: title template matched -> True")
            return True

        text = self._ocr_region(
            image, self.space.locations.EntryPointTitles.MENU_TAB
        ).lower()
        keywords = Config.settings.menu_tab_keywords
        is_open = any(kw in text for kw in keywords)
        logger.debug(f"is_menu_tab_open: OCR fallback text={text!r} -> {is_open}")
        return is_open

    def _menu_tab_title_visible(self, image) -> bool:
        """Menu tab title template anywhere in ``image``.

        Whole-screen because the panel's height (and so its title's
        position) varies with its contents.
        """
        return templates.check(
            image,
            MENU_TAB_OPEN_TEMPLATE,
            scale=self.space.transform.scale,
            threshold=0.8,
        )

    def _find_dialog_close(self, image) -> Region | None:
        """The dialog close glyph in ``image``, in device pixels."""
        return templates.find(
            image,
            DIALOG_CLOSE_TEMPLATE,
            scale=self.space.transform.scale,
            threshold=0.8,
        )

    def is_dialog_open(self, image=None) -> bool:
        """Whether a dialog's close glyph is on screen."""
        if image is None:
            image = self._get_screenshot()
        if image is None:
            return False
        return self._find_dialog_close(image) is not None

    def dismiss_dialog(self, max_attempts: int = 2) -> bool:
        """Tap the dialog close glyph until no dialog remains.

        The tap point is the matched glyph region's jittered centre
        (``Region.random_point``), never the exact centre, so repeated
        dismissals do not land on one identical pixel. The menu tab
        panel carries the same glyph: when it is open this is a no-op,
        because closing it is menu-state handling, not dialog dismissal.
        """
        for _ in range(max_attempts):
            image = self._get_screenshot()
            if image is None:
                return False
            if self._menu_tab_title_visible(image):
                logger.debug("dismiss_dialog: menu tab open, not a dialog")
                return False
            matched = self._find_dialog_close(image)
            if matched is None:
                return True

            point = self.space.transform.to_script_region(matched).random_point()
            logger.debug(f"dismiss_dialog: tapping close glyph at {point}")
            self.device.tap(int(point.x), int(point.y))
            wait(1.0, nav=True)

            if not self.is_dialog_open():
                return True
        return False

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
