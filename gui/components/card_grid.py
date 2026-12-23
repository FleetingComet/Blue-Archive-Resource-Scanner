"""A virtualized, responsive grid of AssetCard widgets.

Only the rows near the viewport have widgets: scrolling and filtering a few
hundred cards never builds more than ~20-30 canvas cards at a time. Card
widgets that leave the viewport are hidden and reused when they come back.
"""

from __future__ import annotations

import math
import tkinter as tk
from collections.abc import Callable, Iterable, Sequence

import ttkbootstrap as ttk
from ttkbootstrap.widgets.scrolled import ScrolledFrame

from gui.components.card import (
    CARD_PAD,
    CARD_PAGE,
    CARD_WIDTH,
    AssetCard,
    CardSpec,
    card_palette,
)
from gui.components.scroll import WheelRouter
from gui.components.student_card import StudentCard
from gui.services.image_service import ImageKey, ImageService
from gui.ui import MUTED, button

_CARD_CLASSES = {"student": StudentCard}
_COLUMN_PITCH = CARD_WIDTH + 2 * CARD_PAD
# One uniform card height keeps row positions computable without building the
# whole list; slightly taller cards grow instead of clipping their text.
CARD_ROW_HEIGHT = 240
_ROW_PITCH = CARD_ROW_HEIGHT + 2 * CARD_PAD
# Rows kept alive above and below the visible window.
_OVERSCAN_ROWS = 1
# How many card widgets to keep alive before pruning the cache.
_CACHE_CAP = 80


def _card_placements(
    heights: Sequence[int], columns: int, *, pad: int = CARD_PAD, top: int = 0
) -> tuple[list[tuple[int, int]], int]:
    """Top-left ``(x, y)`` for each card and the total content height.

    Rows are as tall as their tallest card. ``top`` is the pixel offset of the
    first row inside the full scrollable content. Computing positions in one
    Python pass lets Tk ``place`` the cards without running its grid solver over
    every row on each batch or filter change.
    """
    columns = max(1, int(columns))
    positions: list[tuple[int, int]] = []
    y = pad + top
    row_height = 0
    for index, height in enumerate(heights):
        col = index % columns
        if col == 0 and index:
            y += row_height + pad
            row_height = 0
        positions.append((pad + col * _COLUMN_PITCH, y))
        row_height = max(row_height, height)
    total = y + row_height + pad if heights else 0
    return positions, total


def _visible_range(
    first: float, last: float, total_rows: int, *, overscan: int = _OVERSCAN_ROWS
) -> tuple[int, int]:
    """Row range ``[start, end)`` to keep as widgets for scroll fractions."""
    if total_rows <= 0:
        return 0, 0
    start = max(0, int(first * total_rows) - overscan)
    end = min(total_rows, math.ceil(last * total_rows) + overscan)
    return start, max(start, end)


class CardGrid(ttk.Frame):
    """Shows CardSpec objects as cards in viewport-responsive columns."""

    def __init__(
        self,
        master,
        *,
        images: ImageService,
        on_select: Callable[[str], None] | None = None,
        on_view_changed: Callable[[], None] | None = None,
        page_size: int = CARD_PAGE,
        padding: tuple[int, int] = (8, 8),
    ):
        super().__init__(master)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)

        self._images = images
        self._on_select = on_select
        self._on_view_changed = on_view_changed
        # Kept for callers that pass a batch size; the viewport decides the range.
        self._page_size = max(1, int(page_size))
        self._specs: list[CardSpec] = []
        self._index: dict[str, int] = {}
        self._cards: dict[str, AssetCard] = {}  # cached widgets, placed or hidden
        self._placed: set[str] = set()
        self._order: list[str] = []
        self._positions: dict[str, tuple[int, int, int]] = {}
        self._columns = 0
        self._range: tuple[int, int] | None = None
        self._content_height = 0
        self._row_height = CARD_ROW_HEIGHT
        self._selected: str | None = None
        self._palette: dict[bool, dict[str, str]] | None = None
        self._empty_message = "Nothing loaded yet."
        self._theme: str | None = None
        self._notify_job: str | None = None

        self._scroll = ScrolledFrame(self, auto_hide=False, padding=padding)
        self._scroll.grid(row=0, column=0, sticky="nsew")

        # Inner container for card layout: fill the viewport width so placed
        # cards are not clipped by a 1 px requested width.
        self._grid = ttk.Frame(self._scroll)
        self._grid.pack(fill="x", anchor="n")

        self._canvas = getattr(self._scroll, "_canvas", None)
        self._router = WheelRouter(self._scroll, units=3)
        self._router.attach(self._grid)

        if self._canvas is not None:
            self._canvas.bind("<Configure>", self._on_viewport, add="+")
            self._install_scroll_hook()
        else:
            self._scroll.bind("<Configure>", self._on_viewport, add="+")

        self._empty = ttk.Frame(self._grid)
        self._empty_label = ttk.Label(
            self._empty, style=MUTED, wraplength=460, justify="left"
        )
        self._empty_label.pack(anchor="w")
        self._empty_action: Callable[[], None] | None = None
        self._empty_button = button(
            self._empty,
            "Clear filters",
            "arrow-counterclockwise",
            style="outline",
            command=self._run_empty_action,
            tip="Show the whole dataset again",
        )
        self._empty.bind("<Configure>", self._on_empty_configure)

        footer = ttk.Frame(self, padding=(12, 4, 12, 6))
        footer.grid(row=1, column=0, sticky="ew")
        self._notice = ttk.Label(footer, style=MUTED)
        self._notice.pack(side="left")

    def _column_count(self) -> int:
        width = 0
        if self._canvas is not None:
            try:
                width = self._canvas.winfo_width()
            except tk.TclError:
                width = 0
        if width <= 1:
            width = self.winfo_width()
        if width <= 1:
            width = 640
        available = max(CARD_WIDTH, width - 2 * CARD_PAD)
        return max(1, min(8, available // _COLUMN_PITCH))

    def set_specs(
        self,
        specs: Iterable[CardSpec],
        *,
        reset: bool = True,
        selected: str | None = None,
    ) -> None:
        self._specs = list(specs)
        self._index = {spec.key: index for index, spec in enumerate(self._specs)}
        if selected is not None:
            self._selected = selected
        if reset:
            self._range = None
            self._positions.clear()
            self.scroll_to_top()
        else:
            self._sync_visible(force=True)

    def set_empty_message(
        self, text: str, *, reset: Callable[[], None] | None = None
    ) -> None:
        self._empty_message = text
        self._empty_action = reset
        if not self._placed:
            self._sync_empty()

    def refresh(self) -> None:
        """Re-sync the visible window (public alias used by callers/tests)."""
        self._range = None
        self._sync_visible(force=True)

    def _sync_visible(self, *, force: bool = False) -> None:
        """Build/place only the cards in the current scroll window."""
        if not self.winfo_exists():
            return
        columns = self._column_count()
        if columns != self._columns:
            self._columns = columns
            self._positions.clear()
            self._range = None

        total = len(self._specs)
        total_rows = math.ceil(total / columns) if columns else 0
        full_height = total_rows * (self._row_height + 2 * CARD_PAD) + 2 * CARD_PAD
        if not total_rows:
            self._hide_placed()
            empty_height = self._sync_empty()
            self._set_grid_height(empty_height)
            self._sync_footer(0)
            return

        self._set_grid_height(full_height)
        # Before the first layout pass the canvas scrollregion is unset and
        # yview() reports (0.0, 1.0); using the viewport height instead keeps
        # startup from building every card in the document at once.
        first = float(self._scroll.yview()[0]) if self._canvas is not None else 0.0
        viewport = self._canvas.winfo_height() if self._canvas is not None else 0
        window_fraction = (
            min(1.0, viewport / full_height) if viewport > 1 and full_height else 0.25
        )
        start_row, end_row = _visible_range(
            first, first + window_fraction, total_rows, overscan=_OVERSCAN_ROWS
        )
        if not force and (start_row, end_row) == self._range:
            return
        self._range = (start_row, end_row)
        start, end = start_row * columns, min(total, end_row * columns)
        visible = self._specs[start:end]
        wanted = {spec.key: spec for spec in visible}

        for key in list(self._placed):
            if key not in wanted:
                self._cards[key].place_forget()
                self._placed.discard(key)
                self._positions.pop(key, None)

        excess = len(self._cards) - _CACHE_CAP
        if excess > 0:
            for key in [key for key in self._cards if key not in wanted][:excess]:
                self._cards.pop(key).destroy()
                self._positions.pop(key, None)

        palette = self._palette_for()
        row_pitch = self._row_height + 2 * CARD_PAD
        positions, _ = _card_placements(
            [self._row_height] * len(visible),
            columns,
            top=start_row * row_pitch,
        )
        for spec, (x, y) in zip(visible, positions):
            card = self._cards.get(spec.key)
            if card is None:
                card_class = _CARD_CLASSES.get(spec.kind, AssetCard)
                card = card_class(
                    self._grid,
                    spec,
                    images=self._images,
                    palette=palette[spec.key == self._selected],
                    on_select=(
                        self._card_clicked if self._on_select is not None else None
                    ),
                    min_height=self._row_height,
                )
                self._cards[spec.key] = card
                self._router.attach_tree(card)
                if spec.key == self._selected:
                    card.set_selected(True, palette[True])
                if card._height > self._row_height:
                    # A card needed more room than the row pitch: redo the
                    # layout with the taller uniform height.
                    self._row_height = card._height
                    self._range = None
                    self._sync_visible(force=True)
                    return
            else:
                card.update_spec(spec)
                card.set_selected(
                    spec.key == self._selected, palette[spec.key == self._selected]
                )
            target = (x, y, card._height)
            if self._positions.get(spec.key) != target:
                card.place(x=x, y=y, width=CARD_WIDTH, height=card._height)
                self._positions[spec.key] = target
            self._placed.add(spec.key)

        self._order = [spec.key for spec in visible]
        empty_height = self._sync_empty()
        self._set_grid_height(max(full_height, empty_height))
        self._sync_footer(end)
        self._notify()

    def _hide_placed(self) -> None:
        for key in list(self._placed):
            self._cards[key].place_forget()
            self._placed.discard(key)
            self._positions.pop(key, None)

    def _set_grid_height(self, height: int) -> None:
        height = max(1, int(height))
        if height != self._content_height:
            self._content_height = height
            self._grid.configure(height=height)

    def _on_viewport(self, _event=None) -> None:
        self._sync_visible(force=True)

    @property
    def selected(self) -> str | None:
        return self._selected

    @property
    def visible_count(self) -> int:
        return len(self._placed)

    def image_keys(self) -> list[ImageKey]:
        keys: list[ImageKey] = []
        for key in self._placed:
            keys.extend(self._cards[key].image_keys())
        return keys

    def selected_spec(self) -> CardSpec | None:
        index = self._index.get(self._selected)
        return self._specs[index] if index is not None else None

    def select(self, key: str | None) -> None:
        if key == self._selected:
            return
        previous, self._selected = self._selected, key
        palette = self._palette_for()
        if previous in self._placed:
            self._cards[previous].set_selected(False, palette[False])
        if key in self._placed:
            self._cards[key].set_selected(True, palette[True])

    def reveal(self, key: str) -> None:
        index = self._index.get(key)
        if index is None:
            return
        total_rows = math.ceil(len(self._specs) / max(1, self._columns))
        if total_rows:
            row = index // max(1, self._columns)
            self._scroll.yview_moveto(max(0.0, row / total_rows - 0.05))
            self._sync_visible(force=True)

    def scroll_to_top(self) -> None:
        self._router.scroll_to_top()
        self._sync_visible(force=True)

    def reload_images(self) -> None:
        for key in self._placed:
            self._cards[key].reload_images()

    def restyle(self) -> None:
        self._palette = card_palette()
        self._theme = ttk.Style().theme_use()
        palette = self._palette
        for key, card in self._cards.items():
            card.set_palette(palette[key == self._selected])

    def _sync_empty(self) -> int:
        if self._placed:
            self._empty.place_forget()
            return 0
        self._empty_label.configure(text=self._empty_message)
        if self._empty_action is not None:
            self._empty_button.pack(anchor="w", pady=(6, 0))
        else:
            self._empty_button.pack_forget()
        self._empty.place(x=CARD_PAD, y=CARD_PAD, anchor="nw")
        return self._empty.winfo_reqheight() + 2 * CARD_PAD

    def _on_empty_configure(self, event: tk.Event) -> None:
        if not self._placed and event.widget is self._empty:
            self._set_grid_height(event.height + 2 * CARD_PAD)

    def _run_empty_action(self) -> None:
        if self._empty_action is not None:
            self._empty_action()

    def _sync_footer(self, shown: int) -> None:
        total = len(self._specs)
        if total:
            self._notice.configure(text=f"Showing {shown} of {total}")
        else:
            self._notice.configure(text="")

    # -- scroll hook ------------------------------------------------------
    def _install_scroll_hook(self) -> None:
        """Chain the canvas's yscrollcommand to sync the visible rows.

        ScrolledFrame already connects the canvas to its scrollbar. Wrapping
        that callback keeps wheel, scrollbar-drag and programmatic scrolling
        working, and swaps the card window as the view moves.
        """
        vbar = getattr(self._scroll, "_vbar", None)

        def on_yscroll(first, last):
            if vbar is not None:
                try:
                    vbar.set(first, last)
                except tk.TclError:  # the grid is being torn down
                    return
            self._sync_visible()

        self._canvas.configure(yscrollcommand=on_yscroll)

    def _palette_for(self) -> dict[bool, dict[str, str]]:
        theme = ttk.Style().theme_use()
        if self._palette is None or theme != self._theme:
            self._palette = card_palette()
            self._theme = theme
        return self._palette

    def _notify(self) -> None:
        if self._on_view_changed is None or self._notify_job is not None:
            return
        self._notify_job = self.after_idle(self._deliver_view_changed)

    def _deliver_view_changed(self) -> None:
        self._notify_job = None
        if self._on_view_changed is not None and self.winfo_exists():
            self._on_view_changed()

    def _card_clicked(self, key: str) -> None:
        self.select(key)
        if self._on_select is not None:
            self._on_select(key)

    def destroy(self) -> None:
        if self._notify_job is not None:
            try:
                self.after_cancel(self._notify_job)
            except (tk.TclError, ValueError):
                pass
        self._notify_job = None
        self._router.close()
        for card in self._cards.values():
            card.destroy()
        self._cards.clear()
        self._placed.clear()
        super().destroy()
