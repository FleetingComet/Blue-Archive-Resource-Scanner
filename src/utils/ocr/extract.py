import numpy as np

from src.constant import Screen
from src.core.area import Region
from src.core.config import Config
from src.core.image import crop_image
from src.core.paths import Path_Config
from src.core.script_transform import ScriptTransform
from src.enums.extraction_mode import ExtractionMode
from src.locations.space import ScriptSpace
from src.utils.data.text_matcher import find_closest
from src.utils.log import get_logger
from src.utils.ocr.color_util import (
    retain_colors,
)
from src.utils.ocr.matchers import find_template_location
from src.utils.ocr.ocr_helper import extract_text, extract_text_talent
from src.utils.ocr.preprocessor import preprocess_image_for_ocr
from src.utils.ocr.star_util import count_blue_stars_adaptive, count_stars
from src.utils.ocr.text_util import get_tier_level

logger = get_logger("extract")


def crop_image_legacy(image, region: Region):
    """Crop the image to the specified region."""
    return image[region.y : region.bottom, region.x : region.right]


def _clean_text(text: str) -> str:
    """One line, with the typographic quotes the OCR likes replaced."""
    return (
        text.replace("\r", "")
        .replace("\n", " ")
        .replace("\u2018", "'")
        .replace("\u2019", "'")
    )


def _read_text(crop_img: np.ndarray, mode: ExtractionMode | None):
    """Default reader: preprocess, OCR, then convert the text for the mode."""
    processed_img = preprocess_image_for_ocr(crop_img, mode)
    if processed_img is None:
        return None

    if mode == ExtractionMode.MULTI_LINE_NAME:
        return extract_multiline_text(processed_img)

    text = extract_text(processed_img)
    if text is None:
        return None

    if mode == ExtractionMode.GEAR:
        return get_tier_level(text)

    if mode == ExtractionMode.SKILL_LEVEL and find_closest(text.upper(), ["MAX"]):
        return "MAX"

    return _clean_text(text)


def _read_stars(crop_img: np.ndarray, transform: ScriptTransform):
    """STAR: count the yellow rarity stars."""
    cleaned, _ = retain_colors(crop_img, ["fee424"], tolerance=20)
    return count_stars(cleaned)


def _read_ue_stars(crop_img: np.ndarray, transform: ScriptTransform):
    """UE_STAR: count the unique-equipment stars (they are blue)."""
    return count_blue_stars_adaptive(crop_img, debug=False)


def _read_talent(crop_img: np.ndarray, transform: ScriptTransform):
    """TALENT: keep the yellow/white text, then read the talent level."""
    masked, _ = retain_colors(crop_img, ["fffc00", "ffffff"], tolerance=6)
    return extract_text_talent(masked)


def _read_skill_level(crop_img: np.ndarray, transform: ScriptTransform):
    """SKILL_LEVEL: the "MAX" template first, then the text (which may say MAX)."""
    template_path = Path_Config.TEMPLATES_DIR / "max.png"
    matched = find_template_location(
        crop_img, template_path, threshold=0.78, scale=transform.scale
    )
    if matched is not None:
        return "MAX"
    return _read_text(crop_img, ExtractionMode.SKILL_LEVEL)


# Readers that do more than plain text OCR, keyed by mode.
_SPECIAL_READERS = {
    ExtractionMode.STAR: _read_stars,
    ExtractionMode.UE_STAR: _read_ue_stars,
    ExtractionMode.TALENT: _read_talent,
    ExtractionMode.SKILL_LEVEL: _read_skill_level,
}


def extract_from_region(
    image,
    region: Region,
    transform: ScriptTransform,
    mode: ExtractionMode = None,
):
    """Read one region of the screen with the method its mode asks for.

    Modes (the full enum is in src/enums/extraction_mode.py):
        STAR: rarity stars, counted as yellow shapes.
        UE_STAR: unique-equipment stars, counted as blue shapes.
        TALENT: talent level, from the yellow/white text.
        SKILL_LEVEL: skill level - the "MAX" template first, then OCR.
        GEAR: gear tier from the OCR text ("T8" -> 8).
        MULTI_LINE_NAME: item name - split into lines, OCR each, join.
        NAME / TEXT: single-line label, cleaned up.
        LEVEL, NUMBER, BOND_LEVEL, UE_LEVEL: plain OCR of one value, each
            with its own preprocessing.

    Modes with a reader in ``_SPECIAL_READERS`` use it; the rest go through
    ``_read_text``. Returns the value, or None when nothing was read.
    """
    crop_img = crop_image(image, region, transform)

    if crop_img is None:
        value = None
    elif (reader := _SPECIAL_READERS.get(mode)) is not None:
        value = reader(crop_img, transform)
    else:
        value = _read_text(crop_img, mode)

    logger.debug(
        f"extract_from_region: {mode.name if mode else 'DEFAULT'} "
        f"region={region} -> {value!r}"
    )
    return value


def extract_item_name(
    image, space: ScriptSpace, grid_type: str = Screen.EQUIPMENT
) -> str:
    """
    Extract the item name from a predetermined region in the screenshot.
    """
    pattern = (
        space.locations.SearchPattern.EQUIPMENT.NAME
        if grid_type == Screen.EQUIPMENT
        else space.locations.SearchPattern.ITEM.NAME
    )
    return extract_from_region(
        image,
        pattern,
        space.transform,
        mode=ExtractionMode.MULTI_LINE_NAME,
    )


def extract_owned_count(
    image_path: str, space: ScriptSpace, grid_type: str = Screen.EQUIPMENT
) -> str:
    """
    Extract the owned count from a predetermined region in the screenshot.
    """
    pattern = (
        space.locations.SearchPattern.EQUIPMENT.OWNED
        if grid_type == Screen.EQUIPMENT
        else space.locations.SearchPattern.ITEM.OWNED
    )

    return extract_from_region(
        image_path,
        pattern,
        space.transform,
    )


def split_text_lines(
    binary_image: np.ndarray,
    min_gap=2,
    min_line_height=3,
    min_pixels_per_row=20,
):
    """
    Split a thresholded image into horizontal text-line regions.

    Args:
        binary_image: Thresholded/preprocessed image where text pixels are non-zero.
        min_gap: Number of consecutive empty rows required to separate lines.
        min_line_height: Minimum height required for a detected line.
        min_pixels_per_row: Minimum number of non-zero pixels for a row
            to be considered part of a text line.

    Returns:
        List of (y_start, y_end) tuples.
    """
    row_pixel_count = np.count_nonzero(binary_image, axis=1)
    row_has_text = row_pixel_count >= min_pixels_per_row

    logger.debug(f"row_pixel_count={row_pixel_count}")
    logger.debug(f"row_has_text={row_has_text}")

    lines = []
    start = None
    gap = 0

    for y, has_text in enumerate(row_has_text):
        if has_text:
            if start is None:
                start = y
            gap = 0

        elif start is not None:
            gap += 1

            if gap >= min_gap:
                end = y - gap

                if end - start >= min_line_height:
                    lines.append((start, end))

                start = None

    # Handle text that reaches the bottom of the image.
    if start is not None:
        end = len(row_has_text) - 1

        if end - start >= min_line_height:
            lines.append((start, end))

    logger.debug(f"line_bounds={lines}")

    return lines


def extract_multiline_text(processed_img: np.ndarray):

    logger.debug(
        f"[dim]extract_multiline_text: image shape={processed_img.shape}[/dim]"
    )

    line_bounds = split_text_lines(processed_img)

    # No lines detected -> OCR the entire region.
    if not line_bounds:
        text = extract_text(processed_img)
        return text.strip() if text else None

    lines = []

    for y_start, y_end in line_bounds:
        pad = 2

        y1 = max(0, y_start - pad)
        y2 = min(processed_img.shape[0], y_end + pad)

        band = processed_img[y1:y2, :]

        if Config.settings.debug:
            logger.debug(f"OCR band: y={y1}:{y2}, shape={band.shape}")

        text = extract_text(band)

        if text and text.strip():
            text = text.strip()
            lines.append(text)

            logger.debug(f"OCR line={text!r}")

    logger.debug(f"OCR lines={lines}")

    return " ".join(lines) if lines else None
