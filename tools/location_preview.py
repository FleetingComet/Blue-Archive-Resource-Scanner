"""Draw resolved locations over a screenshot and show it in a window.

Every Region is drawn as a box and every Location as a cross, labelled with
its path in the location tables (e.g. ``StudentSearchPattern.SKILL.EX``), so
anchoring and aspect interpolation can be checked by eye at any resolution.

The first argument picks the source - a shortcut, a bare image path, or the
``source=`` form:

    python -m tools.location_preview desktop          # live game window
    python -m tools.location_preview adb              # live device screenshot
    python -m tools.location_preview screenshot       # newest screenshot file
    python -m tools.location_preview screenshot=shot.png
    python -m tools.location_preview tests/screenshots/1280x720/student_info.png
    python -m tools.location_preview source=desktop

Optional extras:
    --screen 2400x1080     resolve for another size than the image's own
    --group StudentSearchPattern      draw one subtree only
    --filter SKILL        draw paths containing a substring only
    --scale 0.5           shrink the preview window
    --save                write the annotated image to logs/debug/
    --no-window           do not open a window (with --save, e.g. over SSH)

Keys in the window: ``s`` saves the annotated image, ``q``/Esc closes it.
"""

import argparse
import time
from dataclasses import fields, is_dataclass
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np

from src.core.area import Location, Region, Size
from src.core.paths import Path_Config
from src.core.script_transform import ScriptTransform
from src.locations.space import ScriptSpace

_IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".bmp", ".webp")

# One colour per top-level group, cycled.
_COLORS = [
    (0, 255, 0),
    (0, 180, 255),
    (255, 128, 0),
    (255, 0, 255),
    (0, 255, 255),
    (128, 255, 128),
    (255, 255, 0),
    (128, 128, 255),
]


def _parse_size(text: str) -> Size:
    width, _, height = text.lower().partition("x")
    if not (width.isdigit() and height.isdigit()):
        raise argparse.ArgumentTypeError(f"expected WxH, got {text!r}")
    return Size(int(width), int(height))


def _parse_source(token: str) -> tuple[str, Path | None]:
    """Shortcut -> ``(kind, path)``.

    Accepts ``desktop``, ``adb``, ``screenshot[=PATH]``, a bare image path, and
    the ``source=`` prefix. Short aliases: ``d``, ``a``, ``s``/``shot``.
    """
    token = token.removeprefix("source=")
    kind, _, value = token.partition("=")
    kind = kind.lower()

    if kind in ("desktop", "d"):
        return "desktop", None
    if kind in ("adb", "a", "device"):
        return "adb", None
    if kind in ("screenshot", "shot", "s"):
        return "screenshot", Path(value) if value else None
    if Path(token).suffix.lower() in _IMAGE_SUFFIXES:
        return "screenshot", Path(token)

    raise argparse.ArgumentTypeError(
        f"unknown source {token!r}: use desktop, adb, screenshot[=PATH] or an image path"
    )


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "source",
        type=_parse_source,
        help="desktop | adb | screenshot[=PATH] | image path",
    )
    parser.add_argument(
        "--screen",
        type=_parse_size,
        help="resolve locations for this WxH instead of the image's own size",
    )
    parser.add_argument(
        "--group",
        default="",
        help="only draw this subtree, e.g. StudentSearchPattern or SearchPattern.EQUIPMENT",
    )
    parser.add_argument(
        "--filter", default="", help="only draw paths containing this substring"
    )
    parser.add_argument(
        "--scale", type=float, default=1.0, help="window scale (default 1.0)"
    )
    parser.add_argument(
        "--save", action="store_true", help="save the annotated image to logs/debug/"
    )
    parser.add_argument(
        "--no-window",
        action="store_true",
        help="do not open a window (use with --save, e.g. over SSH)",
    )
    return parser.parse_args()


def _newest_screenshot() -> Path:
    root = Path_Config.PROJECT_ROOT / "tests" / "screenshots"
    candidates = list(root.rglob("*.png")) if root.is_dir() else []
    if not candidates:
        raise SystemExit(
            "No screenshots found: pass screenshot=<path> or an image path."
        )
    return max(candidates, key=lambda path: path.stat().st_mtime)


def _capture(kind: str) -> np.ndarray | None:
    from src.core.config import Config, TargetPlatform
    from src.utils.device.factory import create_device

    settings = Config.settings
    platform = TargetPlatform.DESKTOP if kind == "desktop" else TargetPlatform.DEVICE
    device = create_device(settings.model_copy(update={"target_platform": platform}))
    if not device.connect(settings.adb_retries):
        return None
    return device.capture_screenshot()


def _load_image(source: tuple[str, Path | None]) -> np.ndarray:
    kind, path = source

    if kind == "screenshot":
        source_path = path or _newest_screenshot()
        print(f"Reading {source_path}")
        image = cv2.imread(str(source_path))
    else:
        image = _capture(kind)

    if image is None:
        raise SystemExit(
            "No image: check the screenshot path, or run desktop/adb while "
            "the game is visible."
        )
    return image


def _select_group(locations, group: str):
    node = locations
    for part in filter(None, group.split(".")):
        if not hasattr(node, part):
            raise SystemExit(f"Unknown group {group!r} (no {part!r}).")
        node = getattr(node, part)
    return node


def _iter_leaves(node, prefix: str = ""):
    # Handles the current namespace snapshot and a future typed one.
    if isinstance(node, (Location, Region)):  # also dataclasses: keep leaves
        yield prefix, node
    elif isinstance(node, SimpleNamespace):
        for name, value in vars(node).items():
            yield from _iter_leaves(value, f"{prefix}.{name}" if prefix else name)
    elif is_dataclass(node) and not isinstance(node, type):
        for field in fields(node):
            child_prefix = f"{prefix}.{field.name}" if prefix else field.name
            yield from _iter_leaves(getattr(node, field.name), child_prefix)
    else:
        yield prefix, node


def _color_for(path: str) -> tuple[int, int, int]:
    top = path.split(".", 1)[0]
    # Stable across runs (unlike hash(), which is salted per process).
    return _COLORS[sum(map(ord, top)) % len(_COLORS)]


def _draw(
    image: np.ndarray,
    leaves: list[tuple[str, object]],
    transform: ScriptTransform,
) -> np.ndarray:
    out = image.copy()
    for path, value in leaves:
        color = _color_for(path)
        if isinstance(value, Region):
            # Locations are script space; the image is device pixels.
            box = transform.to_device_region(value)
            p1 = (int(box.x), int(box.y))
            p2 = (int(box.right), int(box.bottom))
            cv2.rectangle(out, p1, p2, color, 2)
            label_at = (p1[0], max(12, p1[1] - 4))
        elif isinstance(value, Location):
            point = transform.to_device(value.x, value.y)
            cv2.drawMarker(out, point, color, cv2.MARKER_CROSS, 16, 2)
            label_at = (point[0] + 8, max(12, point[1] - 4))
        else:
            continue
        cv2.putText(
            out,
            path,
            label_at,
            cv2.FONT_HERSHEY_SIMPLEX,
            0.35,
            color,
            1,
            cv2.LINE_AA,
        )
    return out


def _save(annotated: np.ndarray, size: Size, group: str) -> Path:
    folder = Path_Config.LOGS_DIR / "debug"
    folder.mkdir(parents=True, exist_ok=True)
    slug = group.replace(".", "_") or "all"
    path = (
        folder
        / f"{time.strftime('%Y%m%d-%H%M%S')}_locations_{size.width}x{size.height}_{slug}.png"
    )
    cv2.imwrite(str(path), annotated)
    return path


def main() -> None:
    args = _parse_args()
    image = _load_image(args.source)
    height, width = image.shape[:2]
    size = args.screen or Size(width, height)

    space = ScriptSpace.for_screen(size)
    group = _select_group(space.locations, args.group)
    leaves = [
        (path, value)
        for path, value in _iter_leaves(group)
        if isinstance(value, (Location, Region)) and args.filter.lower() in path.lower()
    ]

    # --screen previews another aspect: draw on a canvas of that size.
    if (width, height) != (size.width, size.height):
        image = cv2.resize(image, (size.width, size.height))

    annotated = _draw(image, leaves, space.transform)
    print(
        f"{len(leaves)} locations drawn for {size.width}x{size.height} "
        f"(image {width}x{height})"
    )

    if args.save or args.no_window:
        print(f"Saved: {_save(annotated, size, args.group)}")
    if args.no_window:
        return

    window = "locations"
    cv2.namedWindow(window, cv2.WINDOW_NORMAL)
    if args.scale != 1.0:
        cv2.resizeWindow(window, int(width * args.scale), int(height * args.scale))
    cv2.imshow(window, annotated)

    while True:
        # key = cv2.waitKey(0) & 0xFF
        key = cv2.waitKey(0)
        if key == ord("s"):
            print(f"Saved: {_save(annotated, size, args.group)}")
        elif key in (ord("q"), 27):
            break

    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
