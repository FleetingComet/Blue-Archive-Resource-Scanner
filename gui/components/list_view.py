"""Compact table view for the Data tab, with optional row thumbnails.

A native Treeview handles hundreds of rows smoothly. Column 0 lives in ``#0``
so each row can show its portrait/icon right beside the name without an extra
blank heading cell.
"""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable, Sequence

import ttkbootstrap as ttk
from PIL import Image, ImageTk

from gui.services.image_service import ImageService
from gui.ui import heading

DEFAULT_THUMB_SIZE = 30


class ListView(ttk.Frame):
    """Display rows as columns with icons, sorting, and selection."""

    def __init__(
        self,
        master,
        *,
        images: ImageService | None = None,
        thumb_size: int = DEFAULT_THUMB_SIZE,
        on_select: Callable[[str], None] | None = None,
        on_sort: Callable[[str], None] | None = None,
    ):
        super().__init__(master)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        self._images = images
        self._thumb_size = max(16, int(thumb_size))
        self._on_select = on_select
        self._on_sort = on_sort
        self._updating = False
        self._token = 0
        self._item_to_key: dict[str, str] = {}
        self._key_to_item: dict[str, str] = {}
        self._columns: tuple[str, ...] = ()
        # Keep Tk image refs alive so rows never turn blank after GC.
        self._photos: dict[str, ImageTk.PhotoImage] = {}
        self._blank = ImageTk.PhotoImage(
            Image.new("RGBA", (self._thumb_size, self._thumb_size), (0, 0, 0, 0))
        )

        self._tree = ttk.Treeview(
            self,
            show="tree headings",
            selectmode="browse",
            style="ListView.Treeview",
        )
        bar = ttk.Scrollbar(self, orient="vertical", command=self._tree.yview)
        self._tree.configure(yscrollcommand=bar.set)
        self._tree.grid(row=0, column=0, sticky="nsew")
        bar.grid(row=0, column=1, sticky="ns")
        self._tree.bind("<<TreeviewSelect>>", self._on_tree_select)
        self.restyle()

    def restyle(self) -> None:
        """Keep row height and colors in sync after light/dark theme switches."""
        style = ttk.Style()
        bg = style.colors.bg
        style.configure(
            "ListView.Treeview",
            rowheight=self._thumb_size + 8,
            font=("TkDefaultFont", 10),
            background=bg,
            fieldbackground=bg,
            foreground=style.colors.fg,
            bordercolor=style.colors.border,
        )
        style.configure("ListView.Treeview.Heading", font=heading(9), padding=(8, 6))
        style.map(
            "ListView.Treeview",
            background=[("selected", style.colors.info)],
            foreground=[("selected", "#ffffff")],
        )

    def set_rows(
        self,
        columns: Sequence[tuple[str, str, int]],
        rows: Sequence[tuple[str, Sequence[str]]],
        assets: Sequence[tuple[str | None, str] | None] | None = None,
    ) -> None:
        """Replace columns, rows, and optional ``(asset_path, fit)`` icons."""
        if not columns:
            return
        ids = tuple(column[0] for column in columns)
        if ids != self._columns:
            self._columns = ids
            primary_id, primary_label, primary_width = columns[0]
            rest = columns[1:]
            self._tree.configure(columns=tuple(col[0] for col in rest))
            self._tree.heading(
                "#0",
                text=primary_label,
                anchor="w",
                command=lambda key=primary_id: self._heading_clicked(key),
            )
            self._tree.column("#0", width=primary_width, anchor="w", stretch=True)
            for col_id, label, width in rest:
                self._tree.heading(
                    col_id,
                    text=label,
                    anchor="w",
                    command=lambda key=col_id: self._heading_clicked(key),
                )
                self._tree.column(col_id, width=width, anchor="w", stretch=False)

        self._token += 1
        token = self._token
        self._photos.clear()
        self._updating = True
        try:
            self._tree.delete(*self._tree.get_children())
            self._item_to_key.clear()
            self._key_to_item.clear()
            show_icons = self._images is not None and assets is not None
            for index, (key, values) in enumerate(rows):
                item = f"r{index}"
                primary_text = f"  {values[0]}" if values else ""
                rest_values = tuple(values[1:]) if len(values) > 1 else ()
                self._tree.insert(
                    "",
                    "end",
                    iid=item,
                    text=primary_text,
                    values=rest_values,
                    image=self._blank if show_icons else "",
                )
                self._item_to_key[item] = key
                self._key_to_item[key] = item
                if show_icons and index < len(assets) and assets[index]:
                    asset, fit = assets[index]
                    if asset:
                        self._load_icon(item, asset, fit, token)
        finally:
            self._updating = False

    def _load_icon(self, item: str, asset: str, fit: str, token: int) -> None:
        if self._images is None:
            return

        def apply_photo(photo: ImageTk.PhotoImage) -> None:
            if token != self._token or not self._tree.winfo_exists():
                return
            try:
                if not self._tree.exists(item):
                    return
                self._photos[item] = photo
                self._tree.item(item, image=photo)
            except tk.TclError:
                pass

        photo = self._images.icon_async(
            asset, self._thumb_size, fit=fit, on_ready=apply_photo
        )
        if photo is not None:
            apply_photo(photo)

    def select(self, key: str | None) -> None:
        item = self._key_to_item.get(key) if key is not None else None
        if item is None:
            return
        self._updating = True
        try:
            if self._tree.selection() != (item,):
                self._tree.selection_set(item)
                self._tree.see(item)
        finally:
            self._updating = False

    def focus_set(self) -> None:
        self._tree.focus_set()

    def _on_tree_select(self, _event=None) -> None:
        if self._updating or self._on_select is None:
            return
        selection = self._tree.selection()
        if selection:
            key = self._item_to_key.get(selection[0])
            if key is not None:
                self._on_select(key)

    def _heading_clicked(self, column_id: str) -> None:
        if self._on_sort is not None:
            self._on_sort(column_id)

    def destroy(self) -> None:
        self._token += 1
        self._photos.clear()
        self._blank = None
        super().destroy()
