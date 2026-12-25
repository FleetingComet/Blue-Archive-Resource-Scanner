"""Student and catalog picker dialogs."""

from __future__ import annotations

import tkinter as tk

import ttkbootstrap as ttk
from PIL import Image, ImageTk

from gui import gamedata, icons
from gui.panels.data.common import _PICKER_THUMB
from gui.services.image_service import ImageService
from gui.ui import (
    MUTED,
    button,
    center_on_parent,
    local_hotkey,
    show_error,
)


class StudentPickerDialog(ttk.Toplevel):
    """Searchable picker backed by assets/data/students.json, with portraits."""

    def __init__(
        self,
        parent,
        *,
        existing_ids: set[str],
        images: ImageService | None = None,
    ):
        super().__init__(title="Add student", master=parent, transient=parent)
        self.result: dict | None = None
        self.custom = False
        self._existing = existing_ids
        self._images = images
        self._token = 0
        self._photos: dict[str, ImageTk.PhotoImage] = {}
        self._blank = ImageTk.PhotoImage(
            Image.new("RGBA", (_PICKER_THUMB, _PICKER_THUMB), (0, 0, 0, 0))
        )
        self._all = sorted(
            [s for s in gamedata.students() if s.get("name")],
            key=lambda s: str(s.get("name", "")).casefold(),
        )
        self._filtered: list[dict] = []

        style = ttk.Style()
        style.configure(
            "StudentPicker.Treeview",
            rowheight=_PICKER_THUMB + 8,
            background=style.colors.bg,
            fieldbackground=style.colors.bg,
            foreground=style.colors.fg,
        )
        style.map(
            "StudentPicker.Treeview",
            background=[("selected", style.colors.info)],
            foreground=[("selected", "#ffffff")],
        )

        body = ttk.Frame(self, padding=(14, 12))
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=1)
        body.rowconfigure(1, weight=1)

        search_row = ttk.Frame(body)
        search_row.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        ttk.Label(search_row, icon="search", icon_size=13, style=MUTED).pack(
            side="left", padx=(0, 6)
        )
        self._query = tk.StringVar()
        entry = ttk.Entry(search_row, textvariable=self._query)
        entry.pack(side="left", fill="x", expand=True)
        entry.bind("<KeyRelease>", lambda _e: self._refresh())
        entry.bind("<Return>", lambda _e: self._accept())

        tree_frame = ttk.Frame(body)
        tree_frame.grid(row=1, column=0, sticky="nsew")
        tree_frame.columnconfigure(0, weight=1)
        tree_frame.rowconfigure(0, weight=1)

        self._tree = ttk.Treeview(
            tree_frame,
            columns=("id", "school", "status"),
            show="tree headings",
            selectmode="browse",
            height=10,
            style="StudentPicker.Treeview",
        )
        self._tree.heading("#0", text="Name", anchor="w")
        self._tree.column("#0", width=210, anchor="w", stretch=True)
        for col, title, width in (
            ("id", "ID", 70),
            ("school", "School", 130),
            ("status", "", 72),
        ):
            self._tree.heading(col, text=title, anchor="w")
            self._tree.column(col, width=width, anchor="w", stretch=False)

        bar = ttk.Scrollbar(tree_frame, orient="vertical", command=self._tree.yview)
        self._tree.configure(yscrollcommand=bar.set)
        self._tree.grid(row=0, column=0, sticky="nsew")
        bar.grid(row=0, column=1, sticky="ns")
        self._tree.bind("<Double-Button-1>", lambda _e: self._accept())
        self._tree.bind("<Return>", lambda _e: self._accept())

        actions = ttk.Frame(body)
        actions.grid(row=2, column=0, sticky="ew", pady=(10, 0))
        button(
            actions,
            "Blank / custom",
            "plus",
            style="outline",
            command=self._choose_custom,
            tip="Add a student that isn't listed in students.json",
        ).pack(side="left")
        button(actions, "Add", "plus-lg", style="primary", command=self._accept).pack(
            side="right"
        )
        button(actions, "Cancel", "x-lg", style="outline", command=self._close).pack(
            side="right", padx=(0, 6)
        )

        self.bind("<Escape>", local_hotkey(self._close))
        self.protocol("WM_DELETE_WINDOW", self._close)
        self._refresh()
        self.update_idletasks()
        self.geometry("540x460")
        center_on_parent(self, parent)
        entry.focus_set()
        self.grab_set()
        self.wait_window()

    def _refresh(self) -> None:
        self._token += 1
        token = self._token
        self._photos.clear()
        query = self._query.get().strip().casefold()
        self._filtered = [
            s
            for s in self._all
            if not query
            or query in str(s.get("name", "")).casefold()
            or query in str(s.get("id", "")).casefold()
            or query in str(s.get("School", "")).casefold()
        ]
        self._tree.delete(*self._tree.get_children())
        for idx, s in enumerate(self._filtered):
            iid = str(idx)
            sid = str(s.get("id", ""))
            status = "added" if sid in self._existing else ""
            self._tree.insert(
                "",
                "end",
                iid=iid,
                text=f"  {s.get('name', '')}",
                values=(sid, str(s.get("School", "")), status),
                image=self._blank if self._images is not None else "",
            )
            asset = icons.student_asset(sid)
            if self._images is not None and asset:
                self._load_portrait(iid, asset, token)
        if self._filtered:
            self._tree.selection_set("0")

    def _load_portrait(self, iid: str, asset: str, token: int) -> None:
        def apply_photo(photo: ImageTk.PhotoImage) -> None:
            if token != self._token or not self.winfo_exists():
                return
            try:
                if not self._tree.exists(iid):
                    return
                self._photos[iid] = photo
                self._tree.item(iid, image=photo)
            except tk.TclError:
                pass

        photo = self._images.icon_async(
            asset, _PICKER_THUMB, fit=icons.FIT_COVER, on_ready=apply_photo
        )
        if photo is not None:
            apply_photo(photo)

    def _accept(self) -> None:
        sel = self._tree.selection()
        if not sel:
            return
        idx = int(sel[0])
        if 0 <= idx < len(self._filtered):
            self.result = self._filtered[idx]
            self._close()

    def _choose_custom(self) -> None:
        self.custom = True
        self._close()

    def _close(self) -> None:
        self._token += 1
        self._photos.clear()
        self._blank = None
        self.destroy()


class CatalogPickerDialog(ttk.Toplevel):
    """Searchable icon picker shared by Add item, Add equipment and Add currency."""

    def __init__(
        self,
        parent,
        *,
        title: str,
        rows: list[dict],
        extra_columns: tuple[tuple[str, str, int], ...],
        value_label: str = "Quantity",
        value_kind: str = "int",  # "int" (Spinbox) | "text" (Entry)
        default_value: str = "0",
        images: ImageService | None = None,
    ):
        super().__init__(title=title, master=parent, transient=parent)
        self.result: dict | None = None
        self.value: str = default_value
        self.custom = False
        self._all = rows
        self._filtered: list[dict] = []
        self._images = images
        self._value_kind = value_kind
        self._token = 0
        self._photos: dict[str, ImageTk.PhotoImage] = {}
        self._blank = ImageTk.PhotoImage(
            Image.new("RGBA", (_PICKER_THUMB, _PICKER_THUMB), (0, 0, 0, 0))
        )

        style = ttk.Style()
        style.configure(
            "CatalogPicker.Treeview",
            rowheight=_PICKER_THUMB + 8,
            background=style.colors.bg,
            fieldbackground=style.colors.bg,
            foreground=style.colors.fg,
        )
        style.map(
            "CatalogPicker.Treeview",
            background=[("selected", style.colors.info)],
            foreground=[("selected", "#ffffff")],
        )

        body = ttk.Frame(self, padding=(14, 12))
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=1)
        body.rowconfigure(1, weight=1)

        search_row = ttk.Frame(body)
        search_row.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        ttk.Label(search_row, icon="search", icon_size=13, style=MUTED).pack(
            side="left", padx=(0, 6)
        )
        self._query = tk.StringVar()
        entry = ttk.Entry(search_row, textvariable=self._query)
        entry.pack(side="left", fill="x", expand=True)
        entry.bind("<KeyRelease>", lambda _e: self._refresh())
        entry.bind("<Return>", lambda _e: self._accept())

        tree_frame = ttk.Frame(body)
        tree_frame.grid(row=1, column=0, sticky="nsew")
        tree_frame.columnconfigure(0, weight=1)
        tree_frame.rowconfigure(0, weight=1)

        col_ids = tuple(col_id for col_id, _label, _w in extra_columns)
        self._tree = ttk.Treeview(
            tree_frame,
            columns=col_ids,
            show="tree headings",
            selectmode="browse",
            height=10,
            style="CatalogPicker.Treeview",
        )
        self._tree.heading("#0", text="Name", anchor="w")
        self._tree.column("#0", width=230, anchor="w", stretch=True)
        for col_id, label, width in extra_columns:
            self._tree.heading(col_id, text=label, anchor="w")
            self._tree.column(col_id, width=width, anchor="w", stretch=False)

        bar = ttk.Scrollbar(tree_frame, orient="vertical", command=self._tree.yview)
        self._tree.configure(yscrollcommand=bar.set)
        self._tree.grid(row=0, column=0, sticky="nsew")
        bar.grid(row=0, column=1, sticky="ns")
        self._tree.bind("<Double-Button-1>", lambda _e: self._accept())
        self._tree.bind("<Return>", lambda _e: self._accept())

        bottom = ttk.Frame(body)
        bottom.grid(row=2, column=0, sticky="ew", pady=(10, 0))
        ttk.Label(bottom, text=value_label, style=MUTED).pack(side="left", padx=(0, 6))
        self._value_var = tk.StringVar(value=default_value)
        if value_kind == "int":
            val_widget = ttk.Spinbox(
                bottom, from_=0, to=9999999, textvariable=self._value_var, width=10
            )
        else:
            val_widget = ttk.Entry(bottom, textvariable=self._value_var, width=14)
        val_widget.pack(side="left", padx=(0, 14))
        val_widget.bind("<Return>", lambda _e: self._accept())

        button(
            bottom,
            "Blank / custom",
            "plus",
            style="outline",
            command=self._choose_custom,
            tip="Enter a custom key/value manually",
        ).pack(side="left")
        button(bottom, "Add", "plus-lg", style="primary", command=self._accept).pack(
            side="right"
        )
        button(bottom, "Cancel", "x-lg", style="outline", command=self._close).pack(
            side="right", padx=(0, 6)
        )

        self.bind("<Escape>", local_hotkey(self._close))
        self.protocol("WM_DELETE_WINDOW", self._close)
        self._refresh()
        self.update_idletasks()
        self.geometry("600x480")
        center_on_parent(self, parent)
        entry.focus_set()
        self.grab_set()
        self.wait_window()

    def _refresh(self) -> None:
        self._token += 1
        token = self._token
        self._photos.clear()
        query = self._query.get().strip().casefold()
        self._filtered = [
            row
            for row in self._all
            if not query or query in str(row.get("search", "")).casefold()
        ]
        self._tree.delete(*self._tree.get_children())
        for idx, row in enumerate(self._filtered):
            iid = str(idx)
            self._tree.insert(
                "",
                "end",
                iid=iid,
                text=f"  {row.get('name', '')}",
                values=tuple(row.get("columns", ())),
                image=self._blank if self._images is not None else "",
            )
            asset = row.get("asset")
            if self._images is not None and asset:
                self._load_icon(iid, asset, row.get("fit", icons.FIT_CONTAIN), token)
        if self._filtered:
            self._tree.selection_set("0")

    def _load_icon(self, iid: str, asset: str, fit: str, token: int) -> None:
        def apply_photo(photo: ImageTk.PhotoImage) -> None:
            if token != self._token or not self.winfo_exists():
                return
            try:
                if not self._tree.exists(iid):
                    return
                self._photos[iid] = photo
                self._tree.item(iid, image=photo)
            except tk.TclError:
                pass

        photo = self._images.icon_async(
            asset, _PICKER_THUMB, fit=fit, on_ready=apply_photo
        )
        if photo is not None:
            apply_photo(photo)

    def _accept(self) -> None:
        sel = self._tree.selection()
        if not sel:
            return
        raw_val = self._value_var.get().strip()
        if self._value_kind == "int":
            try:
                int(raw_val)
            except ValueError:
                show_error(self, "Invalid quantity", "Quantity must be a whole number.")
                return
        elif not raw_val:
            show_error(self, "Invalid balance", "Balance cannot be blank.")
            return
        idx = int(sel[0])
        if 0 <= idx < len(self._filtered):
            self.result = self._filtered[idx]
            self.value = raw_val
            self._close()

    def _choose_custom(self) -> None:
        self.custom = True
        self._close()

    def _close(self) -> None:
        self._token += 1
        self._photos.clear()
        self._blank = None
        self.destroy()
