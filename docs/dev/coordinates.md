# Coordinates: script space <-> device space

The code writes every Region and Location in **script space**, a fixed
1280x720 canvas. The screen uses **device space**, its real pixel size. Only
the edges of the program convert between them, through `ScriptTransform`
(`src/core/script_transform.py`).

`ScriptTransform.for_screen(Size(w, h))` builds the mapping from the screen
size:

- `scale = min(w / 1280, h / 720)` - one number converts both axes. On screens
  narrower than 16:9 it matches the width; on wider screens it matches the
  height.
- The **game area** is the whole screen, unless the screen is wider than
  `MAX_GAME_ASPECT` (2348/1080, about 2.174:1). Then the game is pillarboxed
  (side bars) to that ratio.
- `wide_factor` goes from 0 at 16:9 to 1 at the widest ratio.
  `WIDE_FACTOR_AT_18_9` is the 18:9 middle point.

Script `(0, 0)` is the top-left of the game area, not of the screen. On a
pillarboxed screen the game area starts to the right of the left bar.

## Script -> device

`to_device(x, y)` and `to_device_region(region)` go from script to device:

    device_x = round(game_area.x + x * scale)
    device_y = round(game_area.y + y * scale)

Use this for anything the device receives: tap points, swipe paths, crop
boxes.

## Device -> script

`to_script(x, y)` and `to_script_region(region)` go back:

    script_x = round((x - game_area.x) / scale)
    script_y = round((y - game_area.y) / scale)

It is the exact inverse of `to_device`, except for rounding: converting there
and back lands within one script pixel. Convert back when a value arrives in
device pixels:

- template matching returns device pixels, so convert a match back before
  using it as a tap point;
- coordinates read from a screenshot or image;
- pointer or window coordinates measured on the device.

## Regions and lengths

- `to_device_region` / `to_script_region` convert both corners, then rebuild
  width and height. Rounding can move a region by a pixel.
- `to_device_length` / `to_script_length` convert plain lengths by
  multiplying or dividing by `scale`. They are not rounded.

## The hardware seam

`DeviceController` implementations (`src/utils/device/`) are where the code
meets the hardware: `tap` and `swipe` take script coordinates and convert
once. Never convert twice - if a value already came back from `to_script`, do
not subtract the game area origin again.
