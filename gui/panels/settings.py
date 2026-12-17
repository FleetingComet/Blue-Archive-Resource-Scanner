"""Settings: the form (``SettingsPage``) and the modal window that hosts it.

Nothing here writes to disk by itself: ``save`` validates the form and hands
the result to the app, which persists it.
"""

from __future__ import annotations

import sys
import tkinter as tk
from collections.abc import Callable
from pathlib import Path

import ttkbootstrap as ttk

from gui import folders
from gui.components.file_selector import DIRECTORY, FileSelector
from gui.registry import LANGUAGES, SELECTABLE_SCREENS
from gui.ui import MUTED, Page, button, confirm, local_hotkey, show_error
from src.constant import Screen
from src.core.config import AppSettings, Config, TargetPlatform, apply_updates
from src.core.paths import Path_Config
from src.utils.cli.config_utils import load_screens_from_config
from src.utils.hotkeys import HotkeySettings, normalize_hotkey

# Screens used when nothing is selected (mirrors the launcher's default).
DEFAULT_SCREENS = (Screen.EQUIPMENT, Screen.ITEMS)
DEFAULT_WAIT, DEFAULT_NAV_WAIT = "1.0", "2.0"

# Tk keysym -> the name used in hotkey strings, where they differ.
_KEYSYM_NAMES = {
    "Escape": "Esc",
    "Return": "Enter",
    "space": "Space",
    "Prior": "PageUp",
    "Next": "PageDown",
    "BackSpace": "Backspace",
}
# Tk event.state modifier bits: Shift and Ctrl are the same everywhere,
# Alt is Mod1 on X11 and its own bit on Windows.
_ALT_MASK = 0x20000 if sys.platform == "win32" else 0x8

# One section per group of related settings: the dialog shows one at a time
# instead of a wall of cards.
SECTIONS = (
    "Connection",
    "Artwork",
    "Performance",
    "Hotkeys",
    "Targets",
    "Data & language",
)
SECTION_HINTS = {
    "Connection": "Where the game runs and how to reach it.",
    "Artwork": "Where the card pictures and icons come from.",
    "Performance": "How long the scanner waits between actions.",
    "Hotkeys": "Keys for stopping and pausing a run - they work from any window.",
    "Targets": "Which inventory screens are scanned.",
    "Data & language": "Data update, game language and logging.",
}

PLATFORM_CHOICES = [
    (
        TargetPlatform.EMULATOR,
        "Emulator on this PC (MuMu Player 12, LDPlayer, BlueStacks)",
    ),
    (TargetPlatform.DEVICE, "Real Android phone / tablet over USB or Wi-Fi"),
]
if sys.platform == "win32":  # desktop mode uses Windows-only APIs
    PLATFORM_CHOICES.insert(
        0, (TargetPlatform.DESKTOP, "PC client / desktop window (Blue Archive PC app)")
    )


class SettingsPage(Page):
    def __init__(
        self,
        master,
        *,
        on_save: Callable[[AppSettings, list[Screen], HotkeySettings], None],
        on_detect: Callable[[], None],
        on_open_folder: Callable[[str], None],
    ):
        super().__init__(
            master,
            "Settings",
            "Writes config/settings.json and config/screen_config.json, the files the terminal flow uses.",
        )
        self._on_save = on_save
        self.dirty = False
        self._loading = False
        self._section_frames: dict[str, ttk.Frame] = {}
        self._active_section = SECTIONS[0]

        self.platform = tk.StringVar(value=TargetPlatform.EMULATOR.value)
        self.serial = tk.StringVar()
        self.retries = tk.StringVar()
        self.wait = tk.StringVar()
        self.nav = tk.StringVar()
        self.update_data = tk.BooleanVar()
        self.debug = tk.BooleanVar()
        self.language = tk.StringVar(value=LANGUAGES[0])
        self.stop_key = tk.StringVar(value=HotkeySettings().stop)
        self.pause_key = tk.StringVar(value=HotkeySettings().pause)
        self.local_dir = tk.StringVar()
        self.screens = {s: tk.BooleanVar() for s in SELECTABLE_SCREENS}

        self._dirty_label = ttk.Label(self.title_row, bootstyle="warning")
        self._dirty_label.pack(side="left", padx=12)

        self._build_platform()
        self._build_adb(on_detect)
        self._build_images()
        self._build_performance()
        self._build_hotkeys()
        self._build_targets()
        self._build_extras()
        self.show_section(SECTIONS[0])

        self.actions = footer = self.footer()
        self._save = button(
            footer,
            "Save",
            "check-lg",
            style="success",
            command=self.save,
            tip="Save (Ctrl+S)",
        )
        self._revert = button(
            footer,
            "Revert",
            "arrow-counterclockwise",
            style="warning",
            command=self.reload,
            tip="Discard unsaved edits",
        )
        self._save.pack(side="left")
        self._revert.pack(side="left", padx=6)
        button(
            footer,
            "Config folder",
            "folder2-open",
            command=lambda: on_open_folder(folders.CONFIG),
            tip="Open the config folder",
        ).pack(side="left", padx=(12, 0))

        for var in (
            self.platform,
            self.serial,
            self.retries,
            self.wait,
            self.nav,
            self.language,
            self.stop_key,
            self.pause_key,
            self.update_data,
            self.debug,
            self.local_dir,
            *self.screens.values(),
        ):
            var.trace_add("write", self._mark_dirty)
        self.platform.trace_add("write", lambda *_: self._toggle_platform())
        self.local_dir.trace_add("write", self._images_changed)
        self.reload()

    # ------------------------------------------------------------------
    # Form
    # ------------------------------------------------------------------
    def card(self, title: str, section: str = SECTIONS[0]) -> ttk.Labelframe:
        """A card living under ``section`` (only that section is shown)."""
        host = self._section_frames.get(section)
        if host is None:
            host = ttk.Frame(self._scroll)
            self._section_frames[section] = host
        card = ttk.Labelframe(host, text=title, padding=(16, 12))
        card.pack(fill="x", pady=(0, 14))
        card.columnconfigure(1, weight=1)
        return card

    def show_section(self, section: str) -> None:
        """Show one section's cards, hiding the others."""
        if section not in self._section_frames:
            return
        self._active_section = section
        for name, frame in self._section_frames.items():
            if name == section:
                frame.pack(fill="x")
            else:
                frame.pack_forget()
        self._scroll.yview_moveto(0)

    def _spin(
        self, card, row: int, label: str, var, low, high, step=1, fmt=None
    ) -> None:
        ttk.Label(card, text=label).grid(row=row, column=0, sticky="w", pady=3)
        ttk.Spinbox(
            card,
            from_=low,
            to=high,
            increment=step,
            format=fmt,
            width=7,
            textvariable=var,
        ).grid(row=row, column=1, sticky="w", padx=(12, 0), pady=3)

    def _build_platform(self) -> None:
        self._platform_card = card = self.card("Target platform", "Connection")
        for row, (platform, text) in enumerate(PLATFORM_CHOICES):
            ttk.Radiobutton(
                card, text=text, value=platform.value, variable=self.platform
            ).grid(row=row, column=0, columnspan=3, sticky="w", pady=2)

    def _build_adb(self, on_detect) -> None:
        self._adb_card = card = self.card("ADB connection", "Connection")
        ttk.Label(
            card, text="MuMu: 16384  ·  LDPlayer / BlueStacks: 5555", style=MUTED
        ).grid(row=0, column=0, columnspan=3, sticky="w")
        ttk.Label(card, text="Serial (host:port or USB serial)").grid(
            row=1, column=0, sticky="w", pady=3
        )
        # Editable: doubles as a dropdown of the last detected devices.
        self._serial_combo = ttk.Combobox(card, textvariable=self.serial, width=26)
        self._serial_combo.grid(row=1, column=1, sticky="w", padx=(12, 0), pady=3)
        button(
            card,
            "Detect",
            "search",
            command=on_detect,
            tip="List connected ADB devices",
        ).grid(row=1, column=2, padx=(8, 0))
        self._spin(card, 2, "Connect retries", self.retries, 1, 50)

    def _build_images(self) -> None:
        card = self.card("Local artwork", "Artwork")

        ttk.Label(
            card,
            text=(
                "Student portraits, equipment, item and currency icons, "
                "and school crests are loaded only from this folder. "
                "Missing files show placeholders."
            ),
            style=MUTED,
            wraplength=560,
            justify="left",
        ).grid(
            row=0,
            column=0,
            columnspan=3,
            sticky="w",
        )

        self._local_selector = FileSelector(
            card,
            mode=DIRECTORY,
            textvariable=self.local_dir,
            title="Select the local artwork folder",
            on_change=self._images_changed,
        )
        self._local_selector.grid(
            row=1,
            column=0,
            columnspan=3,
            sticky="ew",
            pady=(10, 0),
        )

        self._images_status = ttk.Label(
            card,
            style=MUTED,
            wraplength=560,
            justify="left",
        )
        self._images_status.grid(
            row=2,
            column=0,
            columnspan=3,
            sticky="w",
            pady=(6, 0),
        )

        button(
            card,
            "Use default folder",
            "arrow-counterclockwise",
            command=self._default_images_dir,
            tip="assets/images/local next to the scanner",
        ).grid(
            row=3,
            column=0,
            columnspan=3,
            sticky="w",
            pady=(8, 0),
        )

    def _default_images_dir(self) -> None:
        self.local_dir.set(str(Path_Config.local_images))

    def _resolved_images_dir(self) -> Path:
        raw = self.local_dir.get().strip()
        if not raw:
            return Path_Config.local_images
        path = Path(raw).expanduser()
        return path if path.is_absolute() else Path_Config.PROJECT_ROOT / path

    def _images_changed(self, *_args) -> None:
        folder = self._resolved_images_dir()

        try:
            exists = folder.is_dir()
        except OSError:
            exists = False

        text = (
            f"Loading artwork from {folder}. " "Missing files show placeholders."
            if exists
            else f"{folder} does not exist. " "Cards will show placeholders."
        )

        self._images_status.configure(text=text)

    def _build_performance(self) -> None:
        card = self.card("Performance", "Performance")
        ttk.Label(
            card,
            text="1.0 = normal  ·  1.5 = 50% slower  ·  2.0 = double the waits. "
            "Raise navigation first if screens are misread.",
            style=MUTED,
        ).grid(row=0, column=0, columnspan=3, sticky="w")
        self._spin(card, 1, "Wait multiplier", self.wait, 0.1, 10.0, 0.1, "%.1f")
        self._spin(
            card, 2, "Screen navigation multiplier", self.nav, 0.1, 10.0, 0.1, "%.1f"
        )
        button(
            card,
            "Reset",
            "arrow-counterclockwise",
            command=self._reset_waits,
            tip="Back to 1.0 / 2.0",
        ).grid(row=1, column=2, rowspan=2, padx=(8, 0))

    def _build_hotkeys(self) -> None:
        card = self.card("Hotkeys", "Hotkeys")
        ttk.Label(
            card,
            text="Global keys - they work even while the game window is focused. "
            "Click a box and press the combo you want (e.g. F5 or Ctrl+P). "
            "Add Ctrl/Alt/Shift to a letter key so it doesn't fire while typing.",
            style=MUTED,
            wraplength=560,
            justify="left",
        ).grid(row=0, column=0, columnspan=2, sticky="w")
        for row, (label, var) in enumerate(
            (("Stop", self.stop_key), ("Pause / resume", self.pause_key)), start=1
        ):
            ttk.Label(card, text=label).grid(row=row, column=0, sticky="w", pady=3)
            box = ttk.Entry(card, textvariable=var, width=16)
            box.grid(row=row, column=1, sticky="w", padx=(12, 0), pady=3)
            box.bind(
                "<KeyPress>", lambda event, v=var: self._capture_hotkey(event, v)
            )

    def _capture_hotkey(self, event, var) -> str:
        """Record the pressed combo in the box instead of typing it."""
        key = _KEYSYM_NAMES.get(event.keysym, event.keysym)
        modifiers = []
        if event.state & 0x4:
            modifiers.append("Ctrl")
        if event.state & _ALT_MASK:
            modifiers.append("Alt")
        if event.state & 0x1:
            modifiers.append("Shift")

        hotkey = normalize_hotkey("+".join([*modifiers, key]))
        if hotkey is not None:
            var.set(hotkey)
        return "break"  # the box never holds raw typed text

    def _build_targets(self) -> None:
        card = self.card("Scan targets", "Targets")
        for index, screen in enumerate(SELECTABLE_SCREENS):
            ttk.Checkbutton(card, text=str(screen), variable=self.screens[screen]).grid(
                row=index // 2, column=index % 2, sticky="w", padx=(0, 28), pady=2
            )
        buttons = ttk.Frame(card)
        buttons.grid(
            row=(len(SELECTABLE_SCREENS) + 1) // 2,
            column=0,
            columnspan=2,
            sticky="w",
            pady=(8, 0),
        )
        for text, icon, state in (
            ("Select all", "check2-all", True),
            ("Clear all", "x-circle", False),
        ):
            button(
                buttons,
                text,
                icon,
                command=lambda s=state: [v.set(s) for v in self.screens.values()],
            ).pack(side="left", padx=(0, 6))

    def _build_extras(self) -> None:
        card = self.card("Data, language & debug", "Data & language")
        ttk.Checkbutton(
            card,
            text="Update the data on start (download community data)",
            variable=self.update_data,
            bootstyle="round toggle",
        ).grid(row=0, column=0, columnspan=2, sticky="w", pady=2)
        ttk.Checkbutton(
            card,
            text="Debug mode (verbose logging)",
            variable=self.debug,
            bootstyle="round toggle",
        ).grid(row=1, column=0, columnspan=2, sticky="w", pady=2)
        ttk.Label(card, text="Game language").grid(
            row=2, column=0, sticky="w", pady=(8, 0)
        )
        ttk.Combobox(
            card,
            textvariable=self.language,
            values=LANGUAGES,
            state="readonly",
            width=6,
        ).grid(row=2, column=1, sticky="w", padx=(12, 0), pady=(8, 0))
        ttk.Label(
            card,
            text="Used to recognise the menu tab (en / jp / kr / zh).",
            style=MUTED,
        ).grid(row=3, column=0, columnspan=2, sticky="w")

    # ------------------------------------------------------------------
    # State
    # ------------------------------------------------------------------
    def _set_dirty(self, dirty: bool) -> None:
        self.dirty = dirty
        self._dirty_label.configure(text="● unsaved changes" if dirty else "")
        state = "normal" if dirty else "disabled"
        self._save.configure(state=state)
        self._revert.configure(state=state)

    def _mark_dirty(self, *_args) -> None:
        if not self._loading:
            self._set_dirty(True)

    def reload(self) -> None:
        """Fill the form from the saved configuration (discards edits)."""
        settings = Config.settings
        enabled = load_screens_from_config() or list(SELECTABLE_SCREENS)
        self._loading = True
        try:
            self.platform.set(settings.target_platform.value)
            self.serial.set(settings.adb_serial or "")
            self.retries.set(str(settings.adb_retries))
            self.wait.set(str(settings.wait_multiplier))
            self.nav.set(str(settings.wait_screen_nav_multiplier))
            self.update_data.set(settings.update_data_on_start)
            self.debug.set(settings.debug)
            self.language.set(
                settings.language if settings.language in LANGUAGES else LANGUAGES[0]
            )
            hotkeys = HotkeySettings.load()
            self.stop_key.set(hotkeys.stop)
            self.pause_key.set(hotkeys.pause)
            self.local_dir.set(settings.local_image_dir or "")
            for screen, var in self.screens.items():
                var.set(screen in enabled)
        finally:
            self._loading = False
        self._toggle_platform()
        self._images_changed()
        self._set_dirty(False)

    def _toggle_platform(self) -> None:
        """Desktop mode does not use ADB: keep the card, but disable its fields."""
        desktop = self.platform.get() == TargetPlatform.DESKTOP.value
        self._adb_card.configure(
            text=(
                "ADB connection (not used in desktop mode)"
                if desktop
                else "ADB connection"
            )
        )
        state = "disabled" if desktop else "normal"
        for child in self._adb_card.winfo_children():
            try:
                child.configure(state=state)
            except tk.TclError:  # a widget without a state option
                pass

    def _reset_waits(self) -> None:
        self.wait.set(DEFAULT_WAIT)
        self.nav.set(DEFAULT_NAV_WAIT)

    def set_detected_devices(self, serials: list[str], selected: str | None) -> None:
        self._serial_combo.configure(values=serials)
        if selected:
            self.serial.set(selected)

    # Save
    def collect(self) -> tuple[AppSettings, list[Screen], HotkeySettings]:
        """Validate the form into ``(settings, screens, hotkeys)``; raises
        ValueError with one line per problem. Screens may be empty (the app
        picks the default)."""
        problems: list[str] = []

        def number(var, label: str, cast, minimum):
            try:
                value = cast(var.get())
            except ValueError:
                problems.append(
                    f"{label} must be a {'whole ' if cast is int else ''}number."
                )
                return None
            if value < minimum:
                problems.append(
                    f"{label} must be at least {minimum}."
                    if cast is int
                    else f"{label} must be greater than 0."
                )
                return None
            return value

        platform = TargetPlatform(self.platform.get())
        serial = self.serial.get().strip()

        if platform is TargetPlatform.DESKTOP:
            # ADB is unused: keep the last known values without validating them.
            retries = Config.settings.adb_retries
        else:
            if not serial:
                problems.append(
                    "An ADB serial (host:port) is required for emulator / device mode."
                )
            retries = number(self.retries, "Connect retries", int, 1)
        wait = number(self.wait, "Wait multiplier", float, 1e-9)
        nav = number(self.nav, "Screen navigation multiplier", float, 1e-9)
        stop_key, pause_key = self.stop_key.get(), self.pause_key.get()
        normalized_stop = normalize_hotkey(stop_key)
        normalized_pause = normalize_hotkey(pause_key)
        if normalized_stop is None:
            problems.append(
                f"Stop hotkey {stop_key!r} is not valid - use e.g. F2, P or Ctrl+P."
            )
        if normalized_pause is None:
            problems.append(
                f"Pause hotkey {pause_key!r} is not valid - use e.g. F5, P or Ctrl+P."
            )
        if normalized_stop is not None and normalized_stop == normalized_pause:
            problems.append("Stop and Pause hotkeys must differ.")
        if problems:
            raise ValueError("\n".join(f"• {p}" for p in problems))

        # A change set: only the fields this form shows are replaced, so
        # options it does not know about survive the save.
        settings = apply_updates(
            Config.settings,
            {
                "target_platform": platform,
                "adb_serial": serial or None,
                "adb_retries": retries,
                "wait_multiplier": wait,
                "wait_screen_nav_multiplier": nav,
                "update_data_on_start": self.update_data.get(),
                "language": self.language.get(),
                "debug": self.debug.get(),
                "local_image_dir": self.local_dir.get().strip(),
            },
        )
        hotkeys = HotkeySettings(stop=normalized_stop, pause=normalized_pause)
        return settings, [
            screen for screen, selected in self.screens.items() if selected.get()
        ], hotkeys

    def save(self) -> bool:
        """Validate and hand the values to the app; True when saved."""
        try:
            settings, screens, hotkeys = self.collect()
        except ValueError as exc:
            show_error(self, "Invalid settings", str(exc))
            return False
        self._on_save(settings, screens, hotkeys)
        self._set_dirty(False)
        return True


class SettingsDialog(ttk.Toplevel):
    """Modal settings window. ``on_closed`` runs once it has been destroyed.

    The list on the left switches the cards on the right, so you see a few
    related settings at a time instead of all of them.
    """

    def __init__(
        self,
        parent,
        *,
        on_save: Callable[[AppSettings, list[Screen], HotkeySettings], None],
        on_detect: Callable[[], None],
        on_open_folder: Callable[[str], None],
        on_closed: Callable[[], None],
        debug: bool = False,
    ):
        super().__init__(
            title="Settings", master=parent, transient=parent, minsize=(720, 520)
        )
        self._on_closed = on_closed

        shell = ttk.Frame(self)
        shell.pack(fill="both", expand=True)
        shell.columnconfigure(1, weight=1)
        shell.rowconfigure(0, weight=1)

        nav = ttk.Frame(shell, padding=(12, 14), width=180)
        nav.grid(row=0, column=0, sticky="ns")
        nav.grid_propagate(False)
        ttk.Label(nav, text="Settings", font=("Segoe UI", 12, "bold")).pack(
            anchor="w", pady=(0, 10)
        )
        self._nav_buttons: dict[str, ttk.Button] = {}
        for name in SECTIONS:
            nav_button = ttk.Button(
                nav,
                text=name,
                bootstyle="ghost",
                command=lambda n=name: self._show(n),
            )
            nav_button.pack(fill="x", pady=1)
            self._nav_buttons[name] = nav_button
        ttk.Label(
            nav,
            text="Changes apply to\nsettings.json and\nscreen_config.json.",
            style=MUTED,
            justify="left",
        ).pack(side="bottom", anchor="w", pady=(10, 0))

        self.page = SettingsPage(
            shell, on_save=on_save, on_detect=on_detect, on_open_folder=on_open_folder
        )
        self.page.grid(row=0, column=1, sticky="nsew")
        button(
            self.page.actions,
            "Close",
            "x-lg",
            command=self.request_close,
            tip="Close (Esc)",
        ).pack(side="right")
        if debug:  # presets the checkbox; it still needs an explicit Save
            self.page.debug.set(True)

        self._show(self.page._active_section)
        self.protocol("WM_DELETE_WINDOW", self.request_close)
        self.bind("<Escape>", local_hotkey(self.request_close))
        self.bind(
            "<Control-s>", local_hotkey(lambda: self.page.dirty and self.page.save())
        )

        # Centre over the main window, within the screen.
        self.update_idletasks()
        width = 780
        height = min(720, self.winfo_screenheight() - 120)
        x = parent.winfo_rootx() + max(0, (parent.winfo_width() - width) // 2)
        y = parent.winfo_rooty() + max(0, (parent.winfo_height() - height) // 3)
        self.geometry(f"{width}x{height}+{x}+{y}")
        self.grab_set()
        self.focus_set()

    def _show(self, section: str) -> None:
        self.page.show_section(section)
        for name, nav_button in self._nav_buttons.items():
            nav_button.configure(
                bootstyle="primary" if name == section else "ghost"
            )

    @property
    def dirty(self) -> bool:
        return self.page.dirty

    def set_detected_devices(self, serials: list[str], selected: str | None) -> None:
        self.page.set_detected_devices(serials, selected)

    def request_close(self) -> bool:
        """Close, asking first when there are unsaved edits; False if cancelled."""
        if self.page.dirty and not confirm(
            self,
            "Unsaved settings",
            "Discard the unsaved changes and close?",
            yes="Discard",
        ):
            return False
        self.grab_release()
        self.destroy()
        self._on_closed()
        return True
