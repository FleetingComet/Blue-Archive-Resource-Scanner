"""Persisted window state: geometry, page, log layout and theme.

Stored in ``config/gui_state.json``; every field is optional and validated on
load, so a missing or damaged file just means defaults.
"""

from __future__ import annotations

import json
import re
import sys
import tkinter as tk

from src.core.paths import Path_Config

STATE_FILE = Path_Config.CONFIG_DIR / "gui_state.json"


def load() -> dict:
    try:
        data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save(data: dict) -> None:
    try:
        STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        STATE_FILE.write_text(json.dumps(data), encoding="utf-8")
    except OSError:
        pass


def desktop_bounds(root: tk.Misc) -> tuple[int, int, int, int]:
    """Desktop ``(x, y, width, height)``, spanning every monitor when known."""
    if sys.platform == "win32":
        try:
            import ctypes

            metrics = ctypes.windll.user32.GetSystemMetrics
            x, y, width, height = metrics(76), metrics(77), metrics(78), metrics(79)
            if width > 0 and height > 0:
                return x, y, width, height
        except Exception:  # noqa: BLE001, S110 - fall back to Tk's own view
            pass
    return 0, 0, root.winfo_screenwidth(), root.winfo_screenheight()


def centered_geometry(geometry: str, bounds: tuple[int, int, int, int]) -> str | None:
    """Center a ``WxH[+X+Y]`` geometry on the desktop; None if unparseable.

    Only the size is kept from ``geometry``: the position is always computed
    fresh, so the window opens centered and a saved position pointing at a
    monitor that is gone can never hide the GUI. Sizes are clamped to fit.
    """
    match = re.fullmatch(r"(\d+)x(\d+)(?:([+-]\d+)([+-]\d+))?", geometry.strip())
    if match is None:
        return None

    origin_x, origin_y, screen_w, screen_h = bounds
    width = min(max(int(match.group(1)), 400), screen_w)
    height = min(max(int(match.group(2)), 300), screen_h)
    x = origin_x + max(0, (screen_w - width) // 2)
    y = origin_y + max(0, (screen_h - height) // 2)
    # Tk wants "-1100" (not "+-1100") for a monitor left of the origin.
    return f"{width}x{height}{x:+d}{y:+d}"
