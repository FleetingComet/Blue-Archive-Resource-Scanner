"""Overview page: what the scanner is about to do.

Re-reads the saved configuration whenever it is refreshed, so it never shows
stale settings. Running is done from the top bar.
"""

from __future__ import annotations

import sys
import time
from collections.abc import Callable
from pathlib import Path

import ttkbootstrap as ttk

from gui import scanner_files
from gui.registry import SELECTABLE_SCREENS
from gui.ui import (
    CARD,
    CARD_LABEL,
    CARD_MUTED,
    MUTED,
    CommandPreview,
    Page,
    button,
    heading,
)
from src.core.config import Config, TargetPlatform
from src.utils.cli.config_utils import load_screens_from_config

PLATFORMS = {
    TargetPlatform.DESKTOP.value: ("PC client / desktop window", "Desktop"),
    TargetPlatform.EMULATOR.value: ("Emulator on this PC (ADB)", "Emulator (ADB)"),
    TargetPlatform.DEVICE.value: ("Android device over ADB", "Device (ADB)"),
}

CONFIG_FIELDS = (
    ("platform", "Target platform"),
    ("serial", "ADB serial"),
    ("wait", "Wait multiplier"),
    ("nav", "Nav multiplier"),
    ("language", "Game language"),
    ("debug", "Debug logging"),
)


def scanner_flags(update_enabled: bool) -> list[str]:
    return [] if update_enabled else ["--no-update"]


def platform_short(value: str) -> str:
    return PLATFORMS.get(value, (value, value))[1].lower()


def _age_text(mtime: float) -> str:
    seconds = max(0, int(time.time() - mtime))
    if seconds < 60:
        return "just now"
    minutes = seconds // 60
    if minutes < 60:
        return f"{minutes} min ago"
    hours = minutes // 60
    if hours < 24:
        return f"{hours} h ago"
    return f"{hours // 24} d ago"


class OverviewPage(Page):
    def __init__(
        self,
        master,
        *,
        on_edit_settings: Callable[[], None],
        on_open_file: Callable[[Path], None] | None = None,
    ):
        super().__init__(
            master,
            "Scanner",
            "Drives the open game client, reads the inventory screens, and "
            "updates output/ with planner-ready JSON files.",
        )
        self._on_open_file = on_open_file

        # Row 0: 4 compact summary tiles
        tiles = ttk.Frame(self._scroll)
        tiles.pack(fill="x", pady=(0, 14))
        self._tile_values: dict[str, ttk.Label] = {}
        for col, (key, caption) in enumerate(
            (
                ("platform", "PLATFORM"),
                ("waits", "WAIT / NAV"),
                ("targets", "TARGETS"),
                ("update", "UPDATE DATA"),
            )
        ):
            tiles.columnconfigure(col, weight=1, uniform="tiles")
            tile = ttk.Frame(tiles, style=CARD, padding=(14, 10))
            tile.grid(row=0, column=col, sticky="ew", padx=(0 if col == 0 else 8, 0))
            ttk.Label(tile, text=caption, style=CARD_MUTED, font=heading(8)).pack(
                anchor="w"
            )
            value = ttk.Label(tile, text="—", style=CARD_LABEL, font=heading(12))
            value.pack(anchor="w", pady=(3, 0))
            self._tile_values[key] = value

        # Row 1: 2-column layout (Scan targets | Active settings)
        cols = ttk.Frame(self._scroll)
        cols.pack(fill="x", pady=(0, 14))
        cols.columnconfigure(0, weight=1, uniform="overview_cols")
        cols.columnconfigure(1, weight=1, uniform="overview_cols")

        targets_card = ttk.Labelframe(cols, text="Scan targets", padding=(16, 12))
        targets_card.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        self._summary = ttk.Label(targets_card, style=MUTED)
        self._summary.pack(anchor="w")
        self._targets = ttk.Frame(targets_card)
        self._targets.pack(fill="x", pady=(8, 8))
        self._target_labels: dict = {}
        for index, screen in enumerate(SELECTABLE_SCREENS):
            label = ttk.Label(self._targets)
            label.grid(
                row=index // 2, column=index % 2, sticky="w", padx=(0, 24), pady=2
            )
            self._target_labels[screen] = label
        ttk.Label(
            targets_card,
            text="Finished scans open automatically in the Data tab for review.",
            style=MUTED,
            wraplength=360,
            justify="left",
        ).pack(anchor="w", pady=(4, 0))

        config_card = ttk.Labelframe(cols, text="Active settings", padding=(16, 12))
        config_card.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        config_card.columnconfigure(1, weight=1)
        self._values: dict[str, ttk.Label] = {}
        for row, (key, label) in enumerate(CONFIG_FIELDS):
            ttk.Label(config_card, text=label, style=MUTED).grid(
                row=row, column=0, sticky="w", pady=2
            )
            val = ttk.Label(config_card)
            val.grid(row=row, column=1, sticky="w", padx=(14, 0), pady=2)
            self._values[key] = val
        button(
            config_card,
            "Edit settings…",
            "gear",
            style="outline",
            command=on_edit_settings,
            tip="Open settings (Ctrl+,)",
        ).grid(row=len(CONFIG_FIELDS), column=0, columnspan=2, sticky="w", pady=(10, 0))

        # Row 2: Output files quick-jump card
        out_card = self.card("Latest output files")
        out_card.columnconfigure(1, weight=1)
        self._output_rows: dict[Path, tuple[ttk.Label, ttk.Button]] = {}
        processed_specs = [s for s in scanner_files.SCAN_FILES if not s.raw]
        for row_idx, spec in enumerate(processed_specs):
            ttk.Label(out_card, text=spec.label).grid(
                row=row_idx, column=0, sticky="w", pady=2, padx=(0, 16)
            )
            status = ttk.Label(out_card, style=MUTED)
            status.grid(row=row_idx, column=1, sticky="w", pady=2)
            open_btn = button(
                out_card,
                "Open in Data",
                "box-arrow-up-right",
                style="info link",
                command=lambda p=spec.path: self._open_output_file(p),
                tip=f"Open {spec.display} in the Data tab",
                padding=(4, 1),
            )
            open_btn.grid(row=row_idx, column=2, sticky="e", pady=2)
            self._output_rows[spec.path] = (status, open_btn)

        # Row 3: Command preview + Copy
        cmd_card = self.card("Command")
        cmd_card.columnconfigure(0, weight=1)
        cmd_card.columnconfigure(1, weight=0)
        self._preview = CommandPreview(cmd_card)
        self._preview.grid(row=0, column=0, sticky="ew")
        self._copy_btn = button(
            cmd_card,
            "Copy",
            "clipboard",
            style="outline",
            command=self._copy_command,
            tip="Copy this command line",
        )
        self._copy_btn.grid(row=0, column=1, padx=(8, 0))

    def _open_output_file(self, path: Path) -> None:
        if self._on_open_file is not None:
            self._on_open_file(path)

    def _copy_command(self) -> None:
        self.clipboard_clear()
        self.clipboard_append(self._preview.get())
        self._copy_btn.configure(text="Copied", icon="check2")
        self.after(
            1200,
            lambda: self.winfo_exists()
            and self._copy_btn.configure(text="Copy", icon="clipboard"),
        )

    def refresh(self) -> None:
        settings = Config.settings
        platform = settings.target_platform.value
        serial = settings.adb_serial or "not set"
        if platform == TargetPlatform.DESKTOP.value:
            serial = "not used (desktop)"

        enabled = load_screens_from_config()
        count = sum(s.value in enabled for s in SELECTABLE_SCREENS)

        self._tile_values["platform"].configure(
            text=PLATFORMS.get(platform, (platform, platform))[1]
        )
        self._tile_values["waits"].configure(
            text=f"{settings.wait_multiplier:.2f}× / {settings.wait_screen_nav_multiplier:.2f}×"
        )
        self._tile_values["targets"].configure(
            text=f"{count} of {len(SELECTABLE_SCREENS)}"
        )
        self._tile_values["update"].configure(
            text="On" if settings.update_data_on_start else "Off"
        )

        text = {
            "platform": PLATFORMS.get(platform, (platform,))[0],
            "serial": serial,
            "wait": f"{settings.wait_multiplier:.2f}×",
            "nav": f"{settings.wait_screen_nav_multiplier:.2f}×",
            "language": settings.language_label,
            "debug": "On" if settings.debug else "Off",
        }
        for key, value in text.items():
            self._values[key].configure(text=value)

        for path, (status, open_btn) in self._output_rows.items():
            if path.is_file():
                try:
                    age = _age_text(path.stat().st_mtime)
                except OSError:
                    age = "present"
                status.configure(text=f"updated {age}", style=MUTED)
                open_btn.configure(
                    state="normal" if self._on_open_file is not None else "disabled"
                )
            else:
                status.configure(text="not scanned yet", bootstyle="secondary")
                open_btn.configure(state="disabled")

        command = [
            Path(sys.executable).name,
            "main.py",
            *scanner_flags(settings.update_data_on_start),
        ]
        self._preview.set(" ".join(command))

        note = "" if count else "  ·  enable at least one target before scanning"
        self._summary.configure(
            text=f"{count} of {len(SELECTABLE_SCREENS)} enabled{note}"
        )
        for screen, label in self._target_labels.items():
            on = screen.value in enabled
            label.configure(
                text=("✓  " if on else "–  ") + screen.value,
                bootstyle="success" if on else "secondary",
            )
