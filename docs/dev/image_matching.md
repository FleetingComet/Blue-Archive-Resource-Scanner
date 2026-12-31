# Image matching

OCR reads text. Matching reads pictures. It answers a different question:
"which known picture is this?" - a student portrait, an item icon, or the
coloured type badges.

It is used as a second opinion, not a replacement, but the picture is asked
first, unless OCR read a name exactly:

- An exact OCR name that belongs to one student/item wins at once. A student
  name shared by several ids (dual forms) still needs the picture.
- Matching compares the picture against every known artwork.
- If it is confident, its answer wins, even when OCR read a different name.
  Badges never veto a confident picture.
- If it is not sure (low score, or two pictures almost identical), the OCR
  name decides by fuzzy-matching it against the database. The read
  attack/armour badges never pick a student (verified in the real data:
  linked Forms always share the same badge types, so badges cannot tell
  them apart); `identify_student` returns them as data only.
- If neither can decide, the student match comes back with no id (and the
  icon match as `None`), so the OCR answer is kept.

After tapping Next in the student list, the screen switches at once but the
portrait pops in later (measured: empty-background frames for up to ~200ms).
The scan loop waits until the portrait has changed, its sharpness has jumped
up from the empty level, and two shots look the same before capturing
(`_wait_for_next_portrait` in `src/services/scanners/students.py`; the yes/no
part is `PortraitWait`, fed one portrait crop at a time).

```mermaid
flowchart TD
    A[Picture matched?] -->|confident| B[Use the picture's answer]
    A -->|low score or close runner-up| C[OCR name + combat types]
    C -->|a name matches| D[Use the name's answer, from_name=True]
    C -->|nothing usable| E[Keep the OCR answer]
```

Everything lives in `src/utils/matching/`.

## The pieces

| File             | What it does                                                                 |
| ---------------- | ---------------------------------------------------------------------------- |
| `artwork.py`     | Finds artwork files in `assets/images/local` and loads them (decoded and scaled copies are cached). |
| `template.py`    | The low-level matching helpers (compare a small picture inside a bigger one). |
| `identifier.py`  | The shared two-pass search: quick look at every candidate, careful look at the shortlist. |
| `students.py`    | Matches a student portrait to a student id.                                   |
| `items.py`       | Matches an item/equipment icon to an icon name.                               |
| `combat_types.py`| Reads attack/armour type from the badge colours.                              |

All of them return plain dataclasses (`StudentMatch`, `IconMatch`,
`CombatTypes`, `ArtworkMatch`) or `None`. They never raise for missing
artwork - a broken or empty artwork folder just means "no match".

## Two passes, not one

Comparing one picture against a whole collection is the expensive part, so it
runs in two steps (`identifier.best_artwork`):

1. **Quick pass**: every artwork is compared at one likely scale, on a shrunk
   copy of the region (`_QUICK_PASS_SHRINK`). It only has to be good enough to
   order the candidates.
2. **Careful pass**: the best few (`_SHORTLIST_SIZE`) are compared across the
   whole scale range at full size. The score and margin that decide anything
   come from here.

Students and items pass their own settings; the search itself exists once.

## Artwork layout

The files are named after the ids in `assets/data/*.json`:

```
assets/images/local/
  student/collection/10033.webp      <- student id 10033
  item/icon/item_icon_raidcoin.webp  <- item icon name
  equipment/icon/equipment_icon_necklace_tier8_piece.webp
```

`.webp`, `.png`, `.jpg` and `.jpeg` are all accepted.

## How to use it

The normal way, through the worker functions:

```python
from src.core.area import Size
from src.locations.space import ScriptSpace
from src.utils.matching import identify_student, identify_icon, extract_combat_types

space = ScriptSpace.for_screen(Size(width, height))  # once per screen

match = identify_student(image, space, name="Wakamo")
if match:
    print(match.student_id, match.score, match.margin)

match = identify_icon(image, space, "equipment", name="green leaf necklace blueprint")
if match:
    print(match.icon, match.name)

types = extract_combat_types(image, space)
print(types.bullet_type, types.armor_type)
```

- `name=` is optional. An exact name belonging to one student decides at
  once (a name shared by dual forms does not). Otherwise the name is the OCR
  hint, used only when the picture is not confident: the closest name
  decides. The attack/armour badge colours `identify_student` reads are
  returned as data (`bullet_type`/`armor_type`) and never pick a student.
  `identify_icon` uses an exact database name at once, without the picture.
- `kind` for `identify_icon` is `"item"` or `"equipment"`.

`identify_student` always returns a `StudentMatch`: `student_id` is None when
nothing could decide, and `bullet_type` / `armor_type` are always filled with
what the badges showed (the worker saves them even when no student matched).
`from_name` says who decided: False for the picture, True for the name.
The worker rewrites the OCR'd name with the database spelling when the picture
identified the student.

The low-level helpers, if you need your own matcher:

```python
from src.utils.matching.artwork import best_artwork_match, icon_artwork
from src.utils.matching.template import scales_around

scales = scales_around(space.transform.scale * 0.42, 0.15, 0.05)
match = best_artwork_match(crop, icon_artwork("item", "item_icon_raidcoin"), scales)
```

Images are ordinary OpenCV numpy arrays (`cv2.imread` style, BGR). `mask` is
the alpha channel when the file has one, else `None`.

## Where it looks

Regions are declared in `src/locations/search.py`, like every other location:

- `StudentSearchPattern.PORTRAIT` - the student portrait.
- `StudentSearchPattern.COMBAT_TYPES` - the attack/armour badges (read inside
  `identify_student` and returned as data; they never pick a student).
- `SearchPattern.EQUIPMENT.ICON` / `SearchPattern.ITEM.ICON` - the detail
  panel icon.

They are **Aspect target**s: one value for 16:9, one for 18:9 and one for the
widest screens, blended by the **Wide factor**. If the game UI moves, adjust
these regions - not the matcher code.

## Why the scale numbers look odd

```python
PORTRAIT_SCALE = 1.2
SCALE_SPAN = 0.25
SCALE_STEP = 0.05
```

The artwork is not drawn at the same size as the UI. `PORTRAIT_SCALE = 1.2`
means "the portrait is about 1.2 times the UI scale". The real search uses
`space.transform.scale * 1.2`, so it follows the resolution automatically
(720p, 1080p, 2K, ... all work).

- `SCALE_SPAN` - how far around that guess we look (here `1.2 ± 0.25`).
- `SCALE_STEP` - how fine the steps are (more steps = slower but finer).

Widen the span if the right picture is never found. Lower the step if the
score is close but not quite high enough.

## Score, margin and falling back

Every picture match returns a score (higher is better) and a margin (best minus
second best).

- A low score means "this does not really look like that picture".
- A small margin means "two pictures look almost the same". For example,
  equipment tier 7 and tier 8 icons are nearly identical at that size.

When the score is too low or the margin too small, the matcher does not give
up: it fuzzy-matches the OCR name against the database and returns that answer
with `from_name=True`. Only when there is no usable name either does it return
`None` and the raw OCR answer is kept.

The limits are constants at the top of `students.py` / `items.py`
(`MIN_SCORE`, `MIN_MARGIN`, `NAME_THRESHOLD`).

## Adding a new matcher

1. Put the target's region in `src/locations/search.py`.
2. Add artwork lookup (or reuse `icon_artwork`/`student_artwork`) in `artwork.py`.
3. Write a small module next to `students.py`: crop the region, search it with
   `identifier.best_artwork`, check score and margin, fall back to
   `closest_key` / `closest_candidates` on the OCR name when unsure, and
   return a dataclass or `None`.
4. Export it from `__init__.py`.
5. Add a fixture test in `tests/test_matching.py`.

The matchers only read and cache, so they are safe to call from the OCR
worker threads.

## Tests

- `tests/test_matching.py` - unit tests (synthetic artwork plus the real
  screenshots when they are present).
- `tests/test_ocr_screenshots.py` - runs the whole worker on the
  `tests/screenshots/<WxH>/` images; `expected.json` can assert matched fields
  (`id`, `BulletType`, `ArmorType`) exactly like OCR fields.
