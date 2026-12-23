"""A tiny flow layout: widgets pack left-to-right and wrap onto new rows.

Tk's ``pack``/``grid`` cannot wrap, and a filter toolbar with a variable
number of categories otherwise overflows a narrow pane. This frame measures
its children, wraps them into rows, and centers shorter items (like count
labels) vertically within each row.
"""

from __future__ import annotations

import tkinter as tk

import ttkbootstrap as ttk


class FlowFrame(ttk.Frame):
    """Lay children out in wrapping rows, left aligned, vertically centered."""

    def __init__(
        self,
        master,
        *,
        spacing: int = 8,
        row_spacing: int = 6,
        **kwargs,
    ):
        super().__init__(master, **kwargs)
        self._spacing = max(0, int(spacing))
        self._row_spacing = max(0, int(row_spacing))
        self._items: list[tk.Widget] = []
        self._width = 0
        self._height = 0
        self._job: str | None = None
        self.bind("<Configure>", self._on_configure)

    # -- content -------------------------------------------------------
    def add(self, widget: tk.Widget) -> None:
        if widget not in self._items:
            self._items.append(widget)
        self._schedule()

    def remove(self, widget: tk.Widget) -> None:
        if widget in self._items:
            self._items.remove(widget)
        try:
            widget.place_forget()
        except tk.TclError:
            pass
        self._schedule()

    def set_items(self, widgets: list[tk.Widget]) -> None:
        for widget in self._items:
            if widget not in widgets:
                try:
                    widget.place_forget()
                except tk.TclError:
                    pass
        self._items = list(widgets)
        self._schedule()

    def items(self) -> list[tk.Widget]:
        return list(self._items)

    def refresh(self) -> None:
        """Re-measure after a child's caption (and therefore width) changed."""
        self._schedule()

    # -- layout --------------------------------------------------------
    def _on_configure(self, event: tk.Event) -> None:
        if event.widget is not self or event.width == self._width:
            return
        self._width = event.width
        self._schedule()

    def _schedule(self) -> None:
        if self._job is not None:
            return
        self._job = self.after_idle(self._reflow)

    def _reflow(self) -> None:
        self._job = None
        if not self.winfo_exists():
            return
        width = self.winfo_width()
        if width <= 1:  # not mapped yet: wait for the first Configure
            return

        items = [widget for widget in self._items if widget.winfo_exists()]
        if any(
            widget.winfo_reqwidth() <= 1 or widget.winfo_reqheight() <= 1
            for widget in items
        ):
            self.update_idletasks()
            items = [widget for widget in self._items if widget.winfo_exists()]

        # Group items into rows first so we know each row's tallest height
        # and can vertically center shorter widgets (labels next to buttons).
        rows: list[list[tuple[tk.Widget, int, int]]] = []
        current_row: list[tuple[tk.Widget, int, int]] = []
        x = 0
        for widget in items:
            w = max(1, widget.winfo_reqwidth())
            h = max(1, widget.winfo_reqheight())
            if current_row and x + w > width:
                rows.append(current_row)
                current_row = []
                x = 0
            current_row.append((widget, w, h))
            x += w + self._spacing
        if current_row:
            rows.append(current_row)

        y = 0
        for row in rows:
            row_height = max(h for _w_obj, _w, h in row)
            row_x = 0
            for widget, w, h in row:
                item_y = y + (row_height - h) // 2
                widget.place(x=row_x, y=item_y, width=w, height=h)
                row_x += w + self._spacing
            y += row_height + self._row_spacing

        height = max(1, y - self._row_spacing if rows else 1)
        if height != self._height:
            self._height = height
            self.configure(height=height)
