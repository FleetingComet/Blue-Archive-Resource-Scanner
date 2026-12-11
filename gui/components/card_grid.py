"""A responsive grid of AssetCard widgets with infinite scrolling.

Cards are created in batches as you scroll. The full CardSpec list stays
lightweight Python data, so memory only grows with what you actually scrolled
through.
"""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable, Iterable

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
# The y fraction at which the next batch is requested (1.0 = bottom).
_BOTTOM = 0.999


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
        self._page_size = max(1, int(page_size))
        self._loaded = 0  # how many specs already have widgets
        self._pending_load = False
        self._specs: list[CardSpec] = []
        self._index: dict[str, int] = {}
        self._cards: dict[str, AssetCard] = {}
        self._order: list[str] = []
        self._positions: dict[str, tuple[int, int]] = {}
        self._columns = 0
        self._selected: str | None = None
        self._palette: dict[bool, dict[str, str]] | None = None
        self._empty_message = "Nothing loaded yet."
        self._theme: str | None = None
        self._notify_job: str | None = None

        self._scroll = ScrolledFrame(self, auto_hide=False, padding=padding)
        self._scroll.grid(row=0, column=0, sticky="nsew")

        # Inner container for card layout
        self._grid = ttk.Frame(self._scroll)
        self._grid.pack(anchor="n")

        self._canvas = getattr(self._scroll, "_canvas", None)
        self._router = WheelRouter(self._scroll, units=3)
        self._router.attach_tree(self._grid)

        if self._canvas is not None:
            self._canvas.bind("<Configure>", self._on_viewport, add="+")
            self._install_infinite_scroll()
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
        self._empty.grid(row=0, column=0, sticky="w", padx=8, pady=8)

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
        if reset:
            self._loaded = 0
            self._positions.clear()
        if selected is not None:
            self._selected = selected
        self.refresh()

    def set_empty_message(
        self, text: str, *, reset: Callable[[], None] | None = None
    ) -> None:
        self._empty_message = text
        self._empty_action = reset
        if not self._cards:
            self._sync_empty()

    def refresh(self) -> None:
        """Update cards in place; only widgets that are no longer needed go."""
        if not self.winfo_exists():
            return
        columns = self._column_count()
        columns_changed = columns != self._columns
        self._columns = columns
        if columns_changed:
            self._positions.clear()

        # Cards are created in batches as you scroll. The full CardSpec list
        # stays lightweight Python data for sort/filter/reveal.
        total = len(self._specs)
        self._loaded = min(self._loaded, total)
        if total and self._loaded == 0:
            self._loaded = min(self._page_size, total)
        visible = self._specs[: self._loaded]
        wanted = {spec.key: spec for spec in visible}

        for key in list(self._cards):
            if key not in wanted:
                self._cards.pop(key).destroy()
                self._positions.pop(key, None)

        palette = self._palette_for()
        for position, spec in enumerate(visible):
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
                )
                self._cards[spec.key] = card
                self._router.attach_tree(card)
            else:
                card.update_spec(spec)
                card.set_selected(
                    spec.key == self._selected, palette[spec.key == self._selected]
                )
            self._place(spec.key, card, position, columns)

        self._order = [spec.key for spec in visible]
        self._sync_empty()
        self._sync_footer()
        self._notify()
        # A viewport taller than the content should fill itself instead of
        # showing a half-empty grid.
        self.after_idle(self._auto_fill)

    def _place(self, key: str, card: AssetCard, position: int, columns: int) -> None:
        target = (position // columns, position % columns)
        if self._positions.get(key) == target:
            return
        card.grid(
            row=target[0],
            column=target[1],
            padx=CARD_PAD,
            pady=CARD_PAD,
            sticky="n",
        )
        self._positions[key] = target

    def _on_viewport(self, _event=None) -> None:
        columns = self._column_count()
        if columns != self._columns:
            self._columns = columns
            self._positions.clear()
            if not self._cards:
                self._sync_empty()
            else:
                for position, key in enumerate(self._order):
                    card = self._cards.get(key)
                    if card is not None:
                        self._place(key, card, position, columns)
        # A taller window may now have room for another batch.
        self._auto_fill()

    @property
    def selected(self) -> str | None:
        return self._selected

    @property
    def visible_count(self) -> int:
        return len(self._cards)

    def image_keys(self) -> list[ImageKey]:
        keys: list[ImageKey] = []
        for card in self._cards.values():
            keys.extend(card.image_keys())
        return keys

    def selected_spec(self) -> CardSpec | None:
        index = self._index.get(self._selected)
        return self._specs[index] if index is not None else None

    def select(self, key: str | None) -> None:
        if key == self._selected:
            return
        previous, self._selected = self._selected, key
        palette = self._palette_for()
        if previous in self._cards:
            self._cards[previous].set_selected(False, palette[False])
        if key in self._cards:
            self._cards[key].set_selected(True, palette[True])

    def reveal(self, key: str) -> None:
        index = self._index.get(key)
        if index is None:
            return
        # Load every batch up to the one holding the entry.
        wanted = min(len(self._specs), (index // self._page_size + 1) * self._page_size)
        if wanted > self._loaded:
            self._loaded = wanted
            self.refresh()
        card = self._cards.get(key)
        if card is not None and self._canvas is not None:
            self.after_idle(lambda: self._router.scroll_to_widget(card))

    def scroll_to_top(self) -> None:
        self._router.scroll_to_top()

    def reload_images(self) -> None:
        for card in self._cards.values():
            card.reload_images()

    def restyle(self) -> None:
        self._palette = card_palette()
        self._theme = ttk.Style().theme_use()
        palette = self._palette
        for key, card in self._cards.items():
            card.set_palette(palette[key == self._selected])

    def _sync_empty(self) -> None:
        if self._cards:
            self._empty.grid_remove()
            return
        self._empty_label.configure(text=self._empty_message)
        if self._empty_action is not None:
            self._empty_button.pack(anchor="w", pady=(6, 0))
        else:
            self._empty_button.pack_forget()
        self._empty.grid(
            row=0,
            column=0,
            columnspan=max(1, self._columns),
            sticky="w",
            padx=8,
            pady=8,
        )

    def _run_empty_action(self) -> None:
        if self._empty_action is not None:
            self._empty_action()

    def _sync_footer(self) -> None:
        total = len(self._specs)
        shown = min(self._loaded, total)
        if total:
            suffix = " · scroll for more" if shown < total else ""
            self._notice.configure(text=f"Showing {shown} of {total}{suffix}")
        else:
            self._notice.configure(text="")

    # -- infinite scrolling ----------------------------------------------
    def _install_infinite_scroll(self) -> None:
        """Chain the canvas's yscrollcommand to notice the bottom of the list.

        ScrolledFrame already connects the canvas to its scrollbar. Wrapping
        that callback keeps wheel, scrollbar-drag and programmatic scrolling
        working, and loads the next batch when the view reaches the end.
        """
        vbar = getattr(self._scroll, "_vbar", None)

        def on_yscroll(first, last):
            if vbar is not None:
                try:
                    vbar.set(first, last)
                except tk.TclError:  # the grid is being torn down
                    return
            try:
                at_bottom = float(last) >= _BOTTOM
            except (TypeError, ValueError):
                return
            if at_bottom:
                self._queue_load_more()

        self._canvas.configure(yscrollcommand=on_yscroll)

    def _queue_load_more(self) -> None:
        """Load the next batch after the current layout is done."""
        if self._pending_load or self._loaded >= len(self._specs):
            return
        self._pending_load = True
        self.after_idle(self._load_more)

    def _load_more(self) -> None:
        self._pending_load = False
        if not self.winfo_exists():
            return
        if self._loaded >= len(self._specs):
            return
        self._loaded = min(self._loaded + self._page_size, len(self._specs))
        self.refresh()

    def _auto_fill(self) -> None:
        """Load batches while the content still fits the viewport."""
        if self._loaded < len(self._specs) and self._router.content_fits():
            self._queue_load_more()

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
        super().destroy()
