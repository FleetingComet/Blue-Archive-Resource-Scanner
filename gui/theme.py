"""The Control Panel's theme configuration.

One committed palette for both modes: slate grounds with hairline borders,
archive crimson for the primary action and brand mark, steel blue for
selection/info, ochre for review flags. ttkbootstrap generates the full color
ramps from these anchors.
"""

from __future__ import annotations

import sys

from ttkbootstrap import Theme

FAMILY = "rio"
LIGHT_THEME = f"{FAMILY}-light"
DARK_THEME = f"{FAMILY}-dark"
MUTED_LIGHT = "#57687d"
MUTED_DARK = "#98a9be"

SURFACES = {
    False: {
        "panel": "#e8eaef",
        "bg": "#f3f4f7",
        "card": "#ffffff",
        "border": "#d4d8e1",
    },
    True: {"panel": "#14161b", "bg": "#1b1e25", "card": "#232730", "border": "#303642"},
}

Theme(
    name=FAMILY,
    primary="#b5335a",  # deeper rose-crimson (distinct from danger)
    secondary="#66788f",
    success="#268768",
    info="#337ab7",
    warning="#c0842c",
    danger="#e0433e",  # brighter orange-red for Stop / Remove / errors
    neutral="#8393a8",
    light={"background": "#f3f4f7", "foreground": "#1c2029"},
    dark={"background": "#1b1e25", "foreground": "#e6e9ef"},
).register()


def muted_color(dark: bool) -> str:
    """Secondary text color with >= 4.5:1 contrast on the active ground."""
    return MUTED_DARK if dark else MUTED_LIGHT


def surface_colors(dark: bool) -> dict[str, str]:
    """Layered surface colors (panel, bg, card, border) for the active theme."""
    return SURFACES[dark]


def theme_name(dark: bool) -> str:
    """The registered variant for ``dark`` (the initial ``themename``)."""
    return DARK_THEME if dark else LIGHT_THEME


def theme_mode(dark: bool) -> str:
    """The ttkbootstrap mode word used by ``Window.theme_mode``."""
    return "dark" if dark else "light"


def apply_title_bar(window, dark: bool) -> None:
    """Ask the Windows compositor to paint the title bar to match the theme.

    Tk leaves the non-client area (the title bar) in the system light style even
    when the client area is dark. ``DWMWA_USE_IMMERSIVE_DARK_MODE`` is the
    documented Windows 10/11 switch; the attribute number changed once, so try
    both and ignore platforms/builds that do not support it. The call is purely
    cosmetic, so every failure is swallowed.
    """
    if sys.platform != "win32":
        return
    try:
        import ctypes

        hwnd = ctypes.windll.user32.GetParent(window.winfo_id())
        if not hwnd:
            return
        enabled = ctypes.c_int(1 if dark else 0)
        for attribute in (20, 19):  # new / pre-20H1 DWMWA_USE_IMMERSIVE_DARK_MODE
            result = ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd,
                attribute,
                ctypes.byref(enabled),
                ctypes.sizeof(enabled),
            )
            if result == 0:
                break
    except Exception:  # noqa: BLE001 - cosmetic; old Windows or no DWM
        return
