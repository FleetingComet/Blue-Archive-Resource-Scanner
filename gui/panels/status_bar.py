"""Bottom status bar: state, running command, live progress, context.

The child's live progress frame lands here (not in the log) so it stays
visible while the log is collapsed or maximized.
"""

from __future__ import annotations

import ttkbootstrap as ttk

from gui.process import ANSI_ESCAPE_RE
from gui.ui import MONO_FONT, PANEL, PANEL_MUTED, panel_status_style

STATE_LIMIT = 40
COMMAND_LIMIT = 72
PROGRESS_LIMIT = 36
CONTEXT_LIMIT = 40


def _shorten(text: str, width: int) -> str:
    text = " ".join(str(text).split())  # keep it one line
    return text if len(text) <= width else f"{text[: width - 1]}…"


class StatusBar(ttk.Frame):
    def __init__(self, master):
        super().__init__(master, style=PANEL, padding=(12, 4))
        self.columnconfigure(1, weight=1)

        self._state = ttk.Label(
            self,
            text="● Idle",
            style=panel_status_style("success"),
        )
        self._command = ttk.Label(self, style=PANEL_MUTED, anchor="w")
        self._progress = ttk.Label(
            self,
            style=panel_status_style("info"),
            font=MONO_FONT,
            anchor="e",
        )
        self._context = ttk.Label(self, style=PANEL_MUTED, anchor="e")

        self._state.grid(row=0, column=0, sticky="w", padx=(0, 14))
        self._command.grid(row=0, column=1, sticky="ew", padx=(0, 14))
        self._progress.grid(row=0, column=2, sticky="e", padx=(0, 14))
        self._context.grid(row=0, column=3, sticky="e")

    def set_state(self, text: str, colour: str = "success") -> None:
        self._state.configure(
            text=_shorten(text, STATE_LIMIT),
            style=panel_status_style(colour),
        )

    def set_command(self, text: str) -> None:
        self._command.configure(text=_shorten(text, COMMAND_LIMIT))

    def set_progress(self, text: str) -> None:
        """Show one live progress frame (``""`` clears it)."""
        clean = ANSI_ESCAPE_RE.sub("", text)
        self._progress.configure(text=_shorten(clean, PROGRESS_LIMIT))

    def set_context(self, text: str) -> None:
        self._context.configure(text=_shorten(text, CONTEXT_LIMIT))
