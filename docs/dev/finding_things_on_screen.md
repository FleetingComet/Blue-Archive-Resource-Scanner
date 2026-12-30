# Finding things on screen

1. Capture: `device.capture_screenshot()` returns the screen in device pixels
   (desktop: the window's client area; adb: the device screen).
2. Crop: `crop_image(image, region, transform)` (`src/core/image.py`) converts
   the script-space region to device pixels once, then cuts that part out.
3. Read: `extract_from_region` picks a method based on `ExtractionMode`:
   - OCR (clean up the image, then `extract_text`);
   - template match (for example the skill "MAX");
   - shape counting (stars);
   - or one of the talent/gear/multi-line variants.
4. Clean up the text: `src/utils/ocr/text_util.py` turns OCR output into values
   (`"Lv.81"` -> 81).
5. Match: the extracted text is normalized where a mode needs it
   (`get_tier_level` for gear, `find_closest` for values like "MAX").
6. Identify: when local artwork exists, `src/utils/matching/` matches the
   portrait/icon against `assets/images/local` **first** (unless OCR read a
   name exactly - one item, or one student - which decides at once) - every
   artwork is ranked (`best_match`, quick pass then careful pass) and a
   confident winner decides. When the score is low or the winner is too close
   to the runner-up, the OCR name decides instead (fuzzy-matched against the
   database: `closest_candidates` for students, `closest_key` for icons;
   student badges are kept as data and never pick a student). After tapping
   Next, the student scan first waits for the portrait to pop in and settle
   (changed + sharpness jump + stable), since the screen switches before the
   portrait texture arrives. Matching adds the student id, the colour-coded
   attack/armour types, and the exact item icon. See
   `docs/dev/image_matching.md`.
