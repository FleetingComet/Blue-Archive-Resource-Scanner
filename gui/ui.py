"""Shared UI helpers: fonts, icon buttons, dialogs, the run bar and the page scaffold.

Needs ttkbootstrap 2.x (theme-aware ``icon=`` with Bootstrap Icons names).
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from tkinter import font as tkfont

import ttkbootstrap as ttk
from ttkbootstrap.dialogs import Messagebox
from ttkbootstrap.widgets.scrolled import ScrolledFrame, ScrolledText

from gui.theme import muted_color, surface_colors

__all__ = [
    "CARD",
    "CARD_LABEL",
    "CARD_MUTED",
    "MONO_FONT",
    "MUTED",
    "OUTCOME_STYLE",
    "PANEL",
    "PANEL_LABEL",
    "PANEL_MUTED",
    "CommandPreview",
    "Page",
    "RailNav",
    "RunStrip",
    "ScrolledText",
    "apply_muted",
    "apply_role_styles",
    "ask_save_discard_cancel",
    "button",
    "center_on_parent",
    "confirm",
    "heading",
    "local_hotkey",
    "panel_status_style",
    "show_error",
]

MONO_FONT = ("Consolas" if sys.platform == "win32" else "DejaVu Sans Mono", 10)
MUTED = "Muted.TLabel"  # dim helper text; contrast follows the active theme

# Surface styles for the outer shell (top bar, sidebar, status bar) and lifted
# summary tiles inside pages.
PANEL = "Panel.TFrame"
PANEL_LABEL = "Panel.TLabel"
PANEL_MUTED = "PanelMuted.TLabel"
CARD = "Card.TFrame"
CARD_LABEL = "Card.TLabel"
CARD_MUTED = "CardMuted.TLabel"

PANEL_STATUS_STYLES = {
    "success": "PanelSuccess.TLabel",
    "warning": "PanelWarning.TLabel",
    "danger": "PanelDanger.TLabel",
    "info": "PanelInfo.TLabel",
}

# Process outcome tag -> ttkbootstrap colour name (shared by every status text).
OUTCOME_STYLE = {
    "ok": "success",
    "warn": "warning",
    "error": "danger",
    "info": "info",
}


def heading(size: int = 14) -> tuple:
    """Bold variant of the theme's UI font (needs a running Tk root)."""
    return (tkfont.nametofont("TkDefaultFont").actual("family"), size, "bold")


def panel_status_style(colour: str) -> str:
    """Colored label style that shares the PANEL background (no box mismatch)."""
    return PANEL_STATUS_STYLES.get(colour, PANEL_LABEL)


def apply_role_styles(style: ttk.Style | None = None) -> None:
    """Configure toolbutton styles for student roles to ensure consistent text colors."""
    if style is None:
        style = ttk.Style()
    for name, color in (("Striker", "#ff2d51"), ("Special", "#4c6cb3")):
        for base in ("Toolbutton", "secondary.Toolbutton"):
            style_name = f"{name}.{base}"
            style.configure(style_name, foreground=color)
            style.map(
                style_name,
                foreground=[("disabled", style.colors.border), ("!disabled", color)],
            )


def apply_muted() -> None:
    """Apply the visual tokens; runs at startup and on every theme switch."""
    style = ttk.Style()
    bg = style.colors.bg
    try:
        bg_lum = (int(bg[1:3], 16) + int(bg[3:5], 16) + int(bg[5:7], 16)) / 3
    except Exception:  # noqa: BLE001
        bg_lum = 0
    dark = bg_lum < 100
    surf = surface_colors(dark)
    muted = muted_color(dark)

    style.configure(MUTED, foreground=muted)

    # Outer shell surfaces (top bar, sidebar, status bar).
    style.configure(PANEL, background=surf["panel"])
    style.configure(PANEL_LABEL, background=surf["panel"], foreground=style.colors.fg)
    style.configure(PANEL_MUTED, background=surf["panel"], foreground=muted)
    for colour_name, style_name in PANEL_STATUS_STYLES.items():
        style.configure(
            style_name,
            background=surf["panel"],
            foreground=getattr(style.colors, colour_name),
        )

    # Lifted summary tiles / cards.
    style.configure(
        CARD,
        background=surf["card"],
        bordercolor=surf["border"],
        relief="solid",
        borderwidth=1,
    )
    style.configure(CARD_LABEL, background=surf["card"], foreground=style.colors.fg)
    style.configure(CARD_MUTED, background=surf["card"], foreground=muted)

    # One spacing and type vocabulary across controls, tabs, and tables.
    style.configure("TButton", padding=(10, 5))
    style.configure("TEntry", padding=(6, 4))
    style.configure("TCombobox", padding=(6, 4))
    style.configure("TCheckbutton", padding=(2, 2))
    style.configure("TNotebook.Tab", padding=(14, 6))
    style.configure("TLabelframe.Label", font=heading(9), foreground=muted)
    style.configure(
        "Treeview",
        rowheight=28,
        font=("TkDefaultFont", 10),
        background=bg,
        fieldbackground=bg,
        foreground=style.colors.fg,
        bordercolor=surf["border"],
    )
    style.configure(
        "Treeview.Heading",
        font=heading(9),
        padding=(8, 6),
    )
    style.map(
        "Treeview",
        background=[("selected", style.colors.info)],
        foreground=[("selected", "#ffffff")],
    )
    apply_role_styles(style)


def button(
    master,
    text: str = "",
    icon: str | None = None,
    *,
    style: str = "outline",
    bootstyle: str | None = None,
    tip: str | None = None,
    command: Callable[[], None] | None = None,
    **options,
) -> ttk.Button:
    """A themed button with an optional Bootstrap icon and tooltip.

    No ``text`` makes it an icon-only button (give it a ``tip``). The icon
    colour follows the bootstyle, so it adapts to light/dark by itself.

    Normalizes hyphenated styles (e.g., 'primary-outline' -> 'primary outline').
    """
    if icon and not text:
        options["icon_only"] = True
        options.setdefault("padding", (6, 5))
    effective_style = (bootstyle or style).replace("-", " ")
    widget = ttk.Button(
        master,
        text=text,
        icon=icon,
        bootstyle=effective_style,
        command=command,
        **options,
    )
    if tip:
        ttk.ToolTip(widget, text=tip)
    return widget


def local_hotkey(action: Callable[[], object]):
    """Bind ``action`` to a dialog key without running the app's global one.

    The app registers its shortcuts with ``bind_all``, which also reaches the
    widgets of every other toplevel, so a dialog's own Esc/Ctrl+S would run
    both handlers. Returning ``"break"`` stops the event before the global
    binding (e.g. Esc closing a dialog must not also stop a running scan).
    """

    def handler(_event=None) -> str:
        action()
        return "break"

    return handler


def center_on_parent(window, parent, *, y_fraction: int = 3) -> None:
    """Centre a toplevel over ``parent`` (or the screen) and keep it on-screen."""
    window.update_idletasks()
    width, height = _window_size(window)
    if parent is not None and parent.winfo_ismapped() and parent.winfo_width() > 1:
        left, top = parent.winfo_rootx(), parent.winfo_rooty()
        parent_w, parent_h = parent.winfo_width(), parent.winfo_height()
    else:
        left = top = 0
        parent_w, parent_h = window.winfo_screenwidth(), window.winfo_screenheight()
    x = left + max(0, (parent_w - width) // 2)
    y = top + max(0, (parent_h - height) // y_fraction)
    x = min(max(0, x), max(0, window.winfo_screenwidth() - width))
    y = min(max(0, y), max(0, window.winfo_screenheight() - height))
    window.geometry(f"{width}x{height}+{x}+{y}")


def _window_size(window) -> tuple[int, int]:
    """The toplevel's size, from its geometry if set, else its requested size."""
    size = str(window.geometry()).split("+", 1)[0]
    try:
        width, height = (int(part) for part in size.split("x"))
    except ValueError:
        width = height = 0
    if width <= 1 or height <= 1:
        width, height = window.winfo_reqwidth(), window.winfo_reqheight()
    return width, height


def confirm(
    parent, title: str, message: str, *, yes: str = "Yes", style: str = "danger"
) -> bool:
    """Theme-aware yes/no question; True when ``yes`` was chosen."""
    answer = Messagebox.yesno(
        message,
        title,
        parent=parent,
        buttons=["No:secondary", f"{yes}:{style}"],
        localize=False,
    )
    return answer == yes


def ask_save_discard_cancel(
    parent,
    title: str,
    message: str,
    *,
    save: str = "Save",
    discard: str = "Discard",
) -> str:
    """Tri-state guard for unsaved work.

    Returns ``"save"``, ``"discard"`` or ``"cancel"`` - cancelling also covers
    a dismissed window, so callers can treat anything unknown as "cancel".
    """
    answer = Messagebox.yesnocancel(
        message,
        title,
        parent=parent,
        buttons=[f"{discard}:danger", f"{save}:success"],
        localize=False,
    )
    if answer == save:
        return "save"
    if answer == discard:
        return "discard"
    return "cancel"


def show_error(parent, title: str, message: str) -> None:
    Messagebox.show_error(message, title, parent=parent)


class RailNav(ttk.Frame):
    """Fixed-width left navigation rail with one button per workspace page."""

    def __init__(
        self,
        master,
        labels: tuple[tuple[str, str], ...],
        on_change,
        *,
        width: int = 164,
    ):
        super().__init__(master, style=PANEL, padding=(10, 14), width=width)
        self.grid_propagate(False)
        self._on_change = on_change
        self._current = 0
        self._buttons: list[ttk.Button] = []
        self.columnconfigure(0, weight=1)

        ttk.Label(
            self,
            text="PAGES",
            style=PANEL_MUTED,
            font=heading(8),
        ).grid(row=0, column=0, sticky="w", padx=8, pady=(0, 8))

        for index, (label, icon) in enumerate(labels):
            btn = ttk.Button(
                self,
                text=f" {label}",
                icon=icon,
                bootstyle="ghost",
                padding=(12, 7),
                command=lambda i=index: self.select(i),
            )
            btn.grid(row=1 + index, column=0, sticky="ew", pady=(0, 4))
            ttk.ToolTip(btn, text=f"{label} (Ctrl+{index + 1})")
            self._buttons.append(btn)
        self._sync()

    @property
    def current(self) -> int:
        return self._current

    def select(self, index: int) -> None:
        if not 0 <= index < len(self._buttons) or index == self._current:
            return
        self._current = index
        self._sync()
        self.event_generate("<<NotebookTabChanged>>")

    def set_icon(self, index: int, icon: str) -> None:
        self._buttons[index].configure(icon=icon)

    def _sync(self) -> None:
        for index, btn in enumerate(self._buttons):
            btn.configure(bootstyle="primary" if index == self._current else "ghost")


class RunStrip(ttk.Frame):
    """The window's primary run controls, pinned in the top bar."""

    def __init__(self, master, *, on_run_scanner, on_stop, on_pause):
        super().__init__(master, style=PANEL)
        self.scanner_run = button(
            self,
            "Run Scanner",
            "radar",
            style="primary",
            command=on_run_scanner,
            tip="Run main.py with the saved settings (F5)",
        )
        self.pause = button(
            self,
            "Pause",
            "pause-fill",
            style="outline",
            command=on_pause,
            tip="Pause or resume the running command (hotkey in Settings)",
        )
        self.stop = button(
            self,
            "Stop",
            "stop-fill",
            style="danger outline",
            command=on_stop,
            tip="Stop the running command (hotkey in Settings / Esc)",
        )
        self.pause.configure(state="disabled")
        self.stop.configure(state="disabled")
        self.scanner_run.pack(side="left")
        self.pause.pack(side="left", padx=(6, 0))
        self.stop.pack(side="left", padx=(6, 0))

    def set_running(self, running: bool, pausable: bool) -> None:
        self.scanner_run.configure(state="disabled" if running else "normal")
        self.pause.configure(state="normal" if running and pausable else "disabled")
        self.stop.configure(
            state="normal" if running else "disabled",
            bootstyle="danger" if running else "danger outline",
        )
        if not running:
            self.set_paused(False)

    def set_paused(self, paused: bool) -> None:
        self.pause.configure(
            text="Resume" if paused else "Pause",
            icon="play-fill" if paused else "pause-fill",
        )


class Page(ttk.Frame):
    """A scrolling page with a title, a subtitle and stacked cards.

    Subclasses add content with :meth:`card`; the scrollbar only appears when
    the content overflows, and :meth:`footer` pins a bar underneath.
    """

    def __init__(self, master, title: str, subtitle: str = ""):
        super().__init__(master)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        scroll = ScrolledFrame(self, auto_hide=True, padding=(22, 18))
        scroll.grid(row=0, column=0, sticky="nsew")
        self._scroll = scroll

        self.title_row = ttk.Frame(scroll)
        self.title_row.pack(fill="x")
        ttk.Label(self.title_row, text=title, font=heading(16)).pack(side="left")
        if subtitle:
            ttk.Label(
                scroll,
                text=subtitle,
                style=MUTED,
                wraplength=820,
                justify="left",
            ).pack(anchor="w", pady=(3, 0))
        ttk.Separator(scroll, orient="horizontal").pack(fill="x", pady=(12, 14))

    def footer(self) -> ttk.Frame:
        """A bar pinned under the scrolling area (always visible)."""
        ttk.Separator(self, orient="horizontal").grid(row=1, column=0, sticky="ew")
        bar = ttk.Frame(self, padding=(18, 9))
        bar.grid(row=2, column=0, sticky="ew")
        return bar

    def card(self, title: str) -> ttk.Labelframe:
        frame = ttk.Labelframe(self._scroll, text=title, padding=(16, 12))
        frame.pack(fill="x", pady=(0, 12))
        frame.columnconfigure(1, weight=1)
        return frame

    def command_card(self) -> tuple[ttk.Labelframe, CommandPreview]:
        card = self.card("Command")
        preview = CommandPreview(card)
        preview.grid(row=0, column=0, columnspan=2, sticky="ew")
        return card, preview


class CommandPreview(ttk.Entry):
    """Read-only (but selectable/copyable) one-line command display."""

    def __init__(self, master):
        super().__init__(master, font=MONO_FONT, state="readonly")

    def set(self, text: str) -> None:
        self.configure(state="normal")
        self.delete(0, "end")
        self.insert(0, text)
        self.configure(state="readonly")
