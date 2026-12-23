"""Data tab: inspect and correct the JSON the scanner produced.

Dataset buttons switch directly between Students, Equipment, Items and
Currencies (with a Raw files toggle for raw scan files). Selecting a card or
table row edits it in the right inspector alongside an Entry JSON tab showing
only that entry as a readable JSON object; Full JSON opens the whole file
full-width.

A snapshot of the last-loaded / last-saved document (``_saved_doc``) backs
Reset/Revert so resetting after an Apply actually restores the saved value.
"""

from __future__ import annotations

import copy
import json
import threading
import time
import tkinter as tk
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from tkinter import filedialog

import ttkbootstrap as ttk
from PIL import Image, ImageTk
from ttkbootstrap.widgets.scrolled import ScrolledFrame, ScrolledText

from gui import folders, gamedata, icons, scanner_files
from gui.components.card import CardSpec
from gui.components.card_grid import CardGrid
from gui.components.catalog_card import currency_spec, equipment_spec, item_spec
from gui.components.filter_bar import FilterBar
from gui.components.image_view import ImageView
from gui.components.list_view import ListView
from gui.components.student_card import StudentCard
from gui.metadata import relative
from gui.registry import JSON_FILETYPES
from gui.scanner_files import ScanFile
from gui.services import catalog
from gui.services.document import (
    RAW_STUDENT_FIELDS,
    STUDENT_KINDS,
    Field,
    new_student,
    student_fields,
    write_document,
)
from gui.services.document import apply_student as apply_student_to_document
from gui.services.image_service import ImageService
from gui.services.review import review_reasons, student_needs_review
from gui.services.student_sort import (
    SORT_FIELDS,
    SortEntry,
    StudentFilterState,
    filter_student_entries,
    get_stat,
    sort_student_entries,
)
from gui.ui import (
    MONO_FONT,
    MUTED,
    PANEL,
    ask_save_discard_cancel,
    button,
    center_on_parent,
    confirm,
    heading,
    local_hotkey,
    show_error,
)
from src.core.config import AppSettings, Config
from src.core.paths import Path_Config
from src.utils.data.stat_normalization import normalize_stats

GENERIC_NODE_LIMIT = 2000

_TAB_EDITOR, _TAB_RAW = 0, 1

PREVIEW_SIZE = 72
_PICKER_THUMB = 28
INSPECTOR_MIN_WIDTH = 340
INSPECTOR_MAX_WIDTH = 410
INSPECTOR_SHARE = 0.31

_PROCESSED_TABS: tuple[tuple[str, str], ...] = (
    (scanner_files.STUDENTS_PROCESSED, "Students"),
    (scanner_files.EQUIPMENT_PROCESSED, "Equipment"),
    (scanner_files.ITEMS_PROCESSED, "Items"),
    (scanner_files.CURRENCIES_PROCESSED, "Currencies"),
)
_RAW_TABS: tuple[tuple[str, str], ...] = (
    (scanner_files.STUDENTS_RAW, "Students"),
    (scanner_files.COUNTS_RAW, "Items & Gear"),
    (scanner_files.CURRENCIES_RAW, "Currencies"),
)


def _elide_middle(text: str, limit: int = 84) -> str:
    if len(text) <= limit:
        return text
    keep = (limit - 1) // 2
    return f"{text[:keep]}…{text[-keep:]}"


def _equipment_cell_key(entry: dict) -> tuple[str, str] | None:
    """Inverse of gui.gamedata.equipment(): map an equipment.json row to (category, key)."""
    category = str(entry.get("category") or "").strip()
    if not category:
        return None
    if category == "Exp":
        raw_id = entry.get("id")
        return (category, str(raw_id)) if raw_id is not None else None
    if category.startswith("WeaponExpGrowth"):
        icon = str(entry.get("icon") or "")
        if "_" in icon:
            suffix = icon.rsplit("_", 1)[-1]
            if suffix.isdecimal():
                return (category, str(int(suffix) + 1))
        return None
    icon = str(entry.get("icon") or "")
    if icon.endswith("_piece"):
        return None  # skip crafting blueprint pieces
    tier = entry.get("tier")
    return (category, str(tier)) if tier is not None else None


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


class DataPage(ttk.Frame):
    """Load, inspect, correct and save the scanner's JSON output."""

    TAB_EDITOR, TAB_RAW = _TAB_EDITOR, _TAB_RAW

    def __init__(
        self,
        master,
        *,
        on_post: Callable[[Callable[[], None]], None],
        on_log: Callable[[str, str], None],
        on_dirty_changed: Callable[[bool], None] | None = None,
        on_file_changed: Callable[[], None] | None = None,
    ):
        super().__init__(master)
        self._on_post = on_post
        self._on_log = on_log
        self._on_dirty_changed = on_dirty_changed
        self._on_file_changed = on_file_changed

        self.doc: object = None
        self._saved_doc: object = None
        self.path: Path | None = None
        self.spec: ScanFile | None = None
        self.kind: str = scanner_files.GENERIC
        self.dirty = False
        self._loaded_mtime: float | None = None
        self._loading = False
        self._load_token = 0
        self._payloads: dict[str, object] = {}
        self._field_vars: dict[str, tk.Variable] = {}
        self._name_var: tk.StringVar | None = None
        self._id_var: tk.StringVar | None = None
        self._import_summary = ""
        self._card_specs: list[CardSpec] = []
        self._spec_cache: dict[str, CardSpec] = {}
        self._entries: list = []
        self._groups: tuple = ()
        self._noun = "entries"
        self._selected_iid: str | None = None
        self._selected_payload: object | None = None
        self._cards_filter_job: str | None = None
        self._student_editor_built = False
        self._view_mode = "cards"  # "cards" | "list" | "json"
        self._last_browse_mode = "cards"
        self._needs_review = False
        self._sash_placed = False
        self._preferred_inspector_w: int | None = None
        self._raw_mode = tk.BooleanVar(value=False)
        self._dataset_buttons: dict[str, ttk.Button] = {}
        self._images = ImageService(on_post)

        self._build_toolbar()
        self._build_body()
        self.apply_image_settings(Config.settings, initial=True)

    def destroy(self) -> None:
        job = getattr(self, "_cards_filter_job", None)
        if job is not None:
            try:
                self.after_cancel(job)
            except (tk.TclError, ValueError):
                pass
        self._images.close()
        super().destroy()

    # ------------------------------------------------------------------
    # Top bar: dataset buttons + clearly labeled file actions
    # ------------------------------------------------------------------
    def _build_toolbar(self) -> None:
        bar = ttk.Frame(self, padding=(12, 8, 12, 4))
        bar.pack(side="top", fill="x")

        # LEFT: one-click dataset tabs + Raw files toggle
        self._dataset_strip = ttk.Frame(bar)
        self._dataset_strip.pack(side="left")

        ttk.Separator(bar, orient="vertical").pack(
            side="left", fill="y", padx=8, pady=3
        )
        self._raw_toggle = ttk.Checkbutton(
            bar,
            text="Raw files",
            variable=self._raw_mode,
            bootstyle="secondary outline toolbutton",
            command=self._on_raw_mode_toggled,
            padding=(8, 4),
        )
        ttk.ToolTip(
            self._raw_toggle,
            text="Switch between final processed files and raw scan files",
        )
        self._raw_toggle.pack(side="left")

        # RIGHT (packed right-to-left): Open… Reload Rebuild | Full JSON Save As Save
        self._save_button = button(
            bar,
            "Save",
            "floppy",
            style="outline",
            command=self.save,
            tip="Write changes back to this file (Ctrl+S)",
        )
        self._save_button.pack(side="right", padx=(4, 0))

        self._save_as_button = button(
            bar,
            "Save As",
            "save",
            style="outline",
            command=self.save_as,
            tip="Save to a different JSON file",
        )
        self._save_as_button.pack(side="right", padx=(4, 0))

        self._full_json_button = button(
            bar,
            "Full JSON",
            "braces",
            style="outline",
            command=self._toggle_full_json,
            tip="Edit the entire JSON file full-width",
        )
        self._full_json_button.pack(side="right", padx=(4, 0))

        ttk.Separator(bar, orient="vertical").pack(
            side="right", fill="y", padx=8, pady=3
        )

        self._reprocess_button = button(
            bar,
            "Rebuild",
            "arrow-repeat",
            style="outline",
            command=self.reprocess,
        )
        self._reprocess_tip = ttk.ToolTip(
            self._reprocess_button,
            text="Rebuild processed JSON from its raw scan file",
        )
        self._reprocess_button.pack(side="right", padx=(4, 0))

        self._reload_button = button(
            bar,
            "Reload",
            "arrow-clockwise",
            style="outline",
            command=self.reload,
            tip="Re-read this file from disk, discarding all unsaved edits",
        )
        self._reload_button.pack(side="right", padx=(4, 0))

        button(
            bar,
            "Open…",
            "folder2-open",
            style="outline",
            command=self.browse,
            tip="Open any JSON file",
        ).pack(side="right")

        # Slim metadata line below top bar
        meta = ttk.Frame(self, padding=(14, 0, 14, 5))
        meta.pack(side="top", fill="x")
        self._info = ttk.Label(meta, style=MUTED, anchor="w")
        self._info.pack(side="left", fill="x", expand=True)
        button(
            meta,
            "Show in folder",
            "box-arrow-up-right",
            style="ghost",
            command=self.reveal_active,
            tip="Reveal this file in the file manager",
            padding=(6, 1),
        ).pack(side="right", padx=(6, 0))
        self._dirty_label = ttk.Label(meta, bootstyle="warning")
        self._dirty_label.pack(side="right", padx=(8, 0))

        ttk.Separator(self, orient="horizontal").pack(side="top", fill="x")
        self._rebuild_dataset_strip()

    def _rebuild_dataset_strip(self) -> None:
        for child in self._dataset_strip.winfo_children():
            child.destroy()
        self._dataset_buttons.clear()
        tabs = _RAW_TABS if self._raw_mode.get() else _PROCESSED_TABS
        for key, label in tabs:
            btn = ttk.Button(
                self._dataset_strip,
                text=label,
                bootstyle="outline",
                padding=(9, 4),
                command=lambda k=key: self._pick_dataset(k),
            )
            btn.pack(side="left", padx=(0, 3))
            self._dataset_buttons[key] = btn
        self._sync_file_choice()

    def _on_raw_mode_toggled(self) -> None:
        self._rebuild_dataset_strip()
        tabs = _RAW_TABS if self._raw_mode.get() else _PROCESSED_TABS
        if self.spec is None or self.spec.key not in self._dataset_buttons:
            preferred = tabs[0][0]
            if self.kind in (
                scanner_files.STUDENTS_PROCESSED,
                scanner_files.STUDENTS_RAW,
            ):
                preferred = tabs[0][0]
            elif self.kind in (
                scanner_files.CURRENCIES_PROCESSED,
                scanner_files.CURRENCIES_RAW,
            ):
                preferred = tabs[-1][0]
            elif len(tabs) > 1:
                preferred = tabs[1][0]
            self._pick_dataset(preferred)

    def _pick_dataset(self, key: str) -> None:
        spec = scanner_files.SCAN_FILES_BY_KEY.get(key)
        if spec is None or spec.path == self.path:
            return
        if not self._may_replace(f"opening {spec.label}"):
            self._sync_file_choice()
            return
        self.load_path(spec.path)

    def _source_raw_spec(self) -> ScanFile | None:
        """Find the raw scan file that feeds the currently loaded file."""
        if self.spec is None:
            return None
        if self.spec.processors and self.path == self.spec.path:
            return self.spec
        for candidate in scanner_files.SCAN_FILES:
            if not candidate.processors:
                continue
            if candidate.processed_key == self.spec.key:
                return candidate
            if (
                self.spec.key
                in (
                    scanner_files.EQUIPMENT_PROCESSED,
                    scanner_files.ITEMS_PROCESSED,
                )
                and candidate.key == scanner_files.COUNTS_RAW
            ):
                return candidate
            if (
                self.spec.key == scanner_files.CURRENCIES_PROCESSED
                and candidate.key == scanner_files.CURRENCIES_RAW
            ):
                return candidate
        return None

    def _pick_student_identity(self) -> None:
        if self.kind not in STUDENT_KINDS or not isinstance(self.doc, dict):
            return
        characters = self.doc.get("characters", [])
        existing_ids = {
            str(row.get("id", "")) for row in characters if isinstance(row, dict)
        }
        picker = StudentPickerDialog(
            self, existing_ids=existing_ids, images=self._images
        )
        if picker.result is None:
            return
        entry = picker.result
        if self._name_var is not None:
            self._name_var.set(str(entry.get("name", "")))
        if self._id_var is not None:
            self._id_var.set(str(entry.get("id", "")))

    # ------------------------------------------------------------------
    # Body: master-detail paned view + full-width Full JSON view
    # ------------------------------------------------------------------
    def _build_body(self) -> None:
        self._body_stack = ttk.Frame(self)
        self._body_stack.pack(side="top", fill="both", expand=True)
        self._body_stack.columnconfigure(0, weight=1)
        self._body_stack.rowconfigure(0, weight=1)

        panes = ttk.Panedwindow(self._body_stack, orient="horizontal")
        panes.grid(row=0, column=0, sticky="nsew")
        self._panes = panes

        finder = ttk.Frame(panes)
        finder.columnconfigure(0, weight=1)
        finder.rowconfigure(0, weight=1)
        self._cards_host = self._build_cards_tab(finder)
        self._cards_host.grid(row=0, column=0, sticky="nsew")
        panes.add(finder, weight=3)

        detail = ttk.Frame(panes)
        detail.columnconfigure(0, weight=1)
        detail.rowconfigure(3, weight=1)

        preview = ttk.Frame(detail, padding=(12, 10, 12, 8))
        preview.grid(row=0, column=0, sticky="ew")
        preview.columnconfigure(1, weight=1)

        self._preview = ImageView(preview, images=self._images, size=PREVIEW_SIZE)
        self._preview.grid(row=0, column=0, rowspan=2, sticky="nw")

        preview_text = ttk.Frame(preview)
        preview_text.grid(row=0, column=1, sticky="nsew", padx=(12, 0))
        self._preview_title = ttk.Label(
            preview_text,
            text="Nothing selected",
            font=heading(12),
            wraplength=220,
            justify="left",
        )
        self._preview_title.pack(anchor="w")
        self._preview_subtitle = ttk.Label(
            preview_text,
            style=MUTED,
            wraplength=220,
            justify="left",
        )
        self._preview_subtitle.pack(anchor="w", pady=(2, 0))

        pager = ttk.Frame(preview)
        pager.grid(row=1, column=1, sticky="sw", padx=(12, 0), pady=(6, 0))
        button(
            pager,
            "",
            "chevron-left",
            style="outline",
            command=lambda: self._select_neighbour(-1),
            tip="Previous entry (↑)",
            padding=(5, 2),
        ).pack(side="left")
        self._position = ttk.Label(pager, style=MUTED, width=9, anchor="center")
        self._position.pack(side="left", padx=2)
        button(
            pager,
            "",
            "chevron-right",
            style="outline",
            command=lambda: self._select_neighbour(1),
            tip="Next entry (↓)",
            padding=(5, 2),
        ).pack(side="left")

        self._review_banner = ttk.Label(
            detail,
            bootstyle="warning",
            wraplength=310,
            justify="left",
            padding=(12, 0, 12, 6),
        )
        self._review_banner.grid(row=1, column=0, sticky="ew")
        self._review_banner.grid_remove()

        ttk.Separator(detail, orient="horizontal").grid(row=2, column=0, sticky="ew")

        self._view_tabs = ttk.Notebook(detail)
        self._view_tabs.grid(row=3, column=0, sticky="nsew", padx=(4, 6), pady=(4, 4))

        # Editor tab
        editor_page = ttk.Frame(self._view_tabs)
        editor_page.columnconfigure(0, weight=1)
        editor_page.rowconfigure(0, weight=1)
        self._editor = ScrolledFrame(editor_page, auto_hide=True, padding=(10, 8))
        self._editor.grid(row=0, column=0, sticky="nsew")
        self._editor_host = ttk.Frame(self._editor)
        self._placeholder = ttk.Label(
            self._editor,
            text="Select a card to edit it here.",
            style=MUTED,
            wraplength=260,
            justify="left",
        )
        ttk.Separator(editor_page, orient="horizontal").grid(
            row=1, column=0, sticky="ew"
        )
        self._build_editor_footer(editor_page)
        self._view_tabs.add(editor_page, text=" Editor ")

        # Entry JSON tab (selected entry only, wrapped cleanly for every kind)
        entry_raw_host = ttk.Frame(self._view_tabs)
        entry_raw_host.columnconfigure(0, weight=1)
        entry_raw_host.rowconfigure(1, weight=1)
        entry_bar = ttk.Frame(entry_raw_host, padding=(6, 6))
        entry_bar.grid(row=0, column=0, sticky="ew")
        button(
            entry_bar,
            "Apply entry",
            "check-lg",
            style="primary",
            command=self._apply_entry_raw,
            tip="Apply changes to just the selected entry",
        ).pack(side="left")
        button(
            entry_bar,
            "Format",
            "braces",
            style="outline",
            command=self._format_entry_raw,
            tip="Re-indent this entry's JSON",
        ).pack(side="left", padx=(6, 0))
        button(
            entry_bar,
            "Reset to saved",
            "arrow-counterclockwise",
            style="outline",
            command=self._reset_entry_raw,
            tip="Restore this entry back to the last saved value on disk",
        ).pack(side="left", padx=(6, 0))

        self._entry_raw = ScrolledText(
            entry_raw_host, auto_hide=True, hbar=True, padding=0, height=10
        )
        self._entry_raw.grid(row=1, column=0, sticky="nsew")
        self._entry_raw.text.configure(wrap="none", font=MONO_FONT, undo=True)
        self._entry_raw.text.tag_configure(
            "raw_error", background="#7f2a2a", foreground="#ffffff"
        )
        self._view_tabs.add(entry_raw_host, text=" Entry JSON ")
        self._view_tabs.bind("<<NotebookTabChanged>>", self._on_view_changed)
        panes.add(detail, weight=1)

        self._build_full_json_view()
        self._full_json_host.grid(row=0, column=0, sticky="nsew")
        self._full_json_host.grid_remove()

        self._show_editor_placeholder()
        self.after(60, self._place_inspector_sash)

    def _build_full_json_view(self) -> None:
        host = ttk.Frame(self._body_stack)
        host.columnconfigure(0, weight=1)
        host.rowconfigure(1, weight=1)
        self._full_json_host = host

        raw_bar = ttk.Frame(host, style=PANEL, padding=(12, 7))
        raw_bar.grid(row=0, column=0, sticky="ew")
        button(
            raw_bar,
            "Back to cards",
            "arrow-left",
            style="outline",
            command=lambda: self._set_view_mode(self._last_browse_mode),
        ).pack(side="left")
        ttk.Separator(raw_bar, orient="vertical").pack(
            side="left", fill="y", padx=10, pady=2
        )
        button(
            raw_bar,
            "Apply JSON",
            "check-lg",
            style="primary",
            command=self._apply_raw,
            tip="Replace the in-memory data with the edited JSON",
        ).pack(side="left")
        button(
            raw_bar,
            "Format",
            "braces",
            style="outline",
            command=self._format_raw,
            tip="Re-indent the JSON (reports errors without applying)",
        ).pack(side="left", padx=(6, 0))
        button(
            raw_bar,
            "Reset to saved",
            "arrow-counterclockwise",
            style="outline",
            command=self._reset_full_raw,
            tip="Restore the whole file back to the last saved version on disk",
        ).pack(side="left", padx=(6, 0))
        ttk.Label(
            raw_bar,
            text="Edits apply in memory until you press Save.",
            style=MUTED,
        ).pack(side="right")

        self._raw = ScrolledText(host, auto_hide=True, hbar=True, padding=0, height=10)
        self._raw.grid(row=1, column=0, sticky="nsew")
        self._raw.text.configure(wrap="none", font=MONO_FONT, undo=True)
        self._raw.text.tag_configure(
            "raw_error", background="#7f2a2a", foreground="#ffffff"
        )

    def _build_editor_footer(self, parent: ttk.Frame) -> None:
        footer = ttk.Frame(parent, padding=(12, 8))
        footer.grid(row=2, column=0, sticky="ew")
        self._remove_button = button(
            footer,
            "Remove",
            "trash3",
            style="danger outline",
            command=self._remove_current,
            tip="Remove the selected entry from the data",
        )
        self._remove_button.pack(side="left")
        self._apply_button = button(
            footer,
            "Apply",
            "check-lg",
            style="primary",
            command=self._apply_current,
            tip="Apply the edits (Enter in any field)",
        )
        self._apply_button.pack(side="right")
        self._revert_button = button(
            footer,
            "Reset",
            "arrow-counterclockwise",
            style="outline",
            command=self._revert_editor,
            tip="Restore this entry back to the last saved value on disk",
        )
        self._revert_button.pack(side="right", padx=(0, 6))
        self._set_editor_actions_enabled(False)

    def _set_editor_actions_enabled(self, enabled: bool) -> None:
        state = "normal" if enabled else "disabled"
        self._apply_button.configure(state=state)
        self._revert_button.configure(state=state)
        self._remove_button.configure(state=state)

    def _place_inspector_sash(self, attempts: int = 8) -> None:
        if self._sash_placed or not self.winfo_exists():
            return
        total = self._panes.winfo_width()
        if total < 520:
            if attempts:
                self.after(80, self._place_inspector_sash, attempts - 1)
            return
        target = self._preferred_inspector_w or int(total * INSPECTOR_SHARE)
        inspector_w = min(INSPECTOR_MAX_WIDTH, max(INSPECTOR_MIN_WIDTH, target))
        self._panes.sashpos(0, total - inspector_w)
        self._sash_placed = True

    def _build_cards_tab(self, master) -> ttk.Frame:
        host = ttk.Frame(master)
        host.columnconfigure(0, weight=1)
        host.rowconfigure(2, weight=1)

        # Row 0: Search + Add + Sort + Cards/List
        toolbar = ttk.Frame(host, padding=(10, 8, 10, 4))
        toolbar.grid(row=0, column=0, sticky="ew")
        toolbar.columnconfigure(0, weight=1)

        search = ttk.Frame(toolbar)
        search.grid(row=0, column=0, sticky="ew")

        ttk.Label(search, icon="search", icon_size=13, style=MUTED).pack(
            side="left", padx=(2, 6)
        )
        self._cards_search = tk.StringVar()
        self._search_entry = ttk.Entry(search, textvariable=self._cards_search)
        ttk.ToolTip(
            self._search_entry,
            text="Search names, IDs, types and balances (/ or Ctrl+F)",
        )
        self._search_entry.pack(side="left", fill="x", expand=True, padx=(0, 2))
        self._search_entry.bind("<KeyRelease>", self._on_search_key)
        self._search_entry.bind("<Return>", self._on_search_enter)
        self._search_entry.bind("<Escape>", lambda _e: self._clear_search())

        self._search_clear = button(
            search,
            icon="x-circle",
            style="ghost",
            command=self._clear_search,
            tip="Clear the search",
            padding=(3, 0),
        )

        controls = ttk.Frame(toolbar)
        controls.grid(row=0, column=1, sticky="e", padx=(10, 0))

        self._add_button = button(
            controls,
            "Add",
            "plus-lg",
            style="primary outline",
            command=self.add_entry,
            tip="Add a new entry to this list",
            padding=(8, 4),
        )
        self._add_button.grid(row=0, column=0, padx=(0, 10))

        self._sort_label = ttk.Label(controls, text="Sort", style=MUTED)
        self._cards_sort = tk.StringVar(value=SORT_FIELDS[0][1])
        self._sort_combo = ttk.Combobox(
            controls,
            textvariable=self._cards_sort,
            state="readonly",
            width=14,
        )
        self._sort_combo.bind(
            "<<ComboboxSelected>>", lambda _e: self._on_cards_filter_changed()
        )
        self._sort_descending = False
        self._sort_dir_btn = button(
            controls,
            icon="sort-up",
            style="outline",
            command=self._toggle_sort_direction,
            padding=(5, 4),
        )
        self._sort_tip = ttk.ToolTip(
            self._sort_dir_btn, text="Ascending (click to sort Descending)"
        )

        self._view_cards_btn = button(
            controls,
            "",
            "grid-fill",
            style="outline",
            command=lambda: self._set_view_mode("cards"),
            tip="Cards view (artwork grid)",
            padding=(5, 4),
        )
        self._view_list_btn = button(
            controls,
            "",
            "list-ul",
            style="outline",
            command=lambda: self._set_view_mode("list"),
            tip="List view (compact table with icons, click headings to sort)",
            padding=(5, 4),
        )

        # Row 1: Wrapping filter bar + Hide empty / Review
        self._filter_row = ttk.Frame(host, padding=(10, 2, 10, 4))
        self._filter_row.grid(row=1, column=0, sticky="ew")
        self._filter_row.columnconfigure(0, weight=1)

        self._filters = FilterBar(
            self._filter_row,
            images=self._images,
            on_change=self._on_cards_filter_changed,
            on_clear=self._clear_filters,
        )
        self._filters.grid(row=0, column=0, sticky="ew")

        self._filter_extras = ttk.Frame(self._filter_row)
        self._filter_extras.grid(row=0, column=1, sticky="e", padx=(8, 0))

        self._cards_hide_empty = tk.BooleanVar(value=True)
        self._hide_empty_check = ttk.Checkbutton(
            self._filter_extras,
            text="Hide empty",
            variable=self._cards_hide_empty,
            bootstyle="secondary outline toolbutton",
            command=self._on_cards_filter_changed,
            padding=(10, 5),
        )
        self._review_btn = button(
            self._filter_extras,
            "Review",
            "exclamation-triangle",
            style="warning outline",
            command=self._toggle_review,
            tip=(
                "Flags students in this file with a missing ID, invalid level/star, "
                "or blank/zero skill or gear value"
            ),
            padding=(10, 5),
        )

        for widget in (
            self._sort_label,
            self._sort_combo,
            self._sort_dir_btn,
            self._view_cards_btn,
            self._view_list_btn,
        ):
            widget.grid_remove()
        self._hide_empty_check.pack_forget()
        self._review_btn.pack_forget()

        # Row 2: Card grid / Table view (with thumbnails)
        self._cards = CardGrid(
            host,
            images=self._images,
            on_select=self._select_card,
            on_view_changed=self._retain_images,
        )
        self._cards.grid(row=2, column=0, sticky="nsew")
        self._list_view = ListView(
            host,
            images=self._images,
            on_select=self._select_card,
            on_sort=self._on_list_sort,
        )
        self._list_view.grid(row=2, column=0, sticky="nsew")
        self._list_view.grid_remove()
        self._sync_view_buttons()

        self._cards_filter_job: str | None = None
        self._sync_search_clear()
        return host

    def _card_kind(self) -> str:
        return {
            scanner_files.STUDENTS_PROCESSED: "student",
            scanner_files.STUDENTS_RAW: "student",
            scanner_files.EQUIPMENT_PROCESSED: "equipment",
            scanner_files.ITEMS_PROCESSED: "items",
            scanner_files.COUNTS_RAW: "items",
            scanner_files.CURRENCIES_RAW: "currencies",
            scanner_files.CURRENCIES_PROCESSED: "currencies",
        }.get(self.kind, "generic")

    def _sort_fields(self) -> tuple[tuple[str, str], ...]:
        if self.kind in STUDENT_KINDS:
            return SORT_FIELDS
        return catalog.sort_fields(self._card_kind())

    def _update_view_controls(self) -> None:
        kind = self._card_kind()
        self._sort_combo.configure(
            values=[label for _key, label in self._sort_fields()]
        )
        if self._cards_sort.get() not in self._sort_combo.cget("values"):
            self._cards_sort.set(self._sort_combo.cget("values")[0])

        if kind != "generic":
            self._sort_label.grid(row=0, column=1, padx=(0, 6))
            self._sort_combo.grid(row=0, column=2)
            self._sort_dir_btn.grid(row=0, column=3, padx=(4, 0))
            self._view_cards_btn.grid(row=0, column=4, padx=(10, 0))
            self._view_list_btn.grid(row=0, column=5, padx=(2, 0))
            self._sync_view_buttons()
        else:
            self._sort_label.grid_remove()
            self._sort_combo.grid_remove()
            self._sort_dir_btn.grid_remove()
            self._view_cards_btn.grid_remove()
            self._view_list_btn.grid_remove()

        self._hide_empty_check.pack_forget()
        self._review_btn.pack_forget()
        if kind in ("equipment", "items", "currencies"):
            self._hide_empty_check.pack(side="left")

        review_count = (
            sum(
                student_needs_review(record)
                for record in (
                    self.doc.get("characters", []) if isinstance(self.doc, dict) else []
                )
                if isinstance(record, dict)
            )
            if kind == "student"
            else 0
        )
        if review_count:
            self._review_btn.configure(text=f"Review ({review_count})")
            self._review_btn.pack(side="left", padx=(6, 0))
        else:
            self._needs_review = False

        self._search_entry.configure(
            state="normal" if kind != "generic" else "disabled"
        )
        if kind == "generic":
            self._filter_row.grid_remove()
            if self.doc is not None and self._view_mode != "json":
                self._set_view_mode("json")
        else:
            self._filter_row.grid()

    @property
    def view_mode(self) -> str:
        return self._view_mode

    def _sync_view_buttons(self) -> None:
        cards_on = self._view_mode == "cards"
        list_on = self._view_mode == "list"
        json_on = self._view_mode == "json"
        self._view_cards_btn.configure(bootstyle="primary" if cards_on else "outline")
        self._view_list_btn.configure(bootstyle="primary" if list_on else "outline")
        self._full_json_button.configure(bootstyle="primary" if json_on else "outline")
        self._review_btn.configure(
            bootstyle="warning" if self._needs_review else "warning outline"
        )

    def _sync_view_mode(self) -> None:
        if self._view_mode == "json":
            self._filters.close_popups()
            self._panes.grid_remove()
            self._full_json_host.grid()
            self._refresh_raw()
            return
        self._full_json_host.grid_remove()
        self._panes.grid()
        if self._view_mode == "list":
            self._cards.grid_remove()
            self._list_view.grid()
        else:
            self._list_view.grid_remove()
            self._cards.grid()

    def _toggle_full_json(self) -> None:
        if self._view_mode == "json":
            self._set_view_mode(self._last_browse_mode)
        else:
            self._set_view_mode("json")

    def _set_view_mode(self, mode: str) -> None:
        if mode == self._view_mode:
            return
        if mode in ("cards", "list"):
            self._last_browse_mode = mode
        self._view_mode = mode
        self._sync_view_buttons()
        self._sync_view_mode()
        if mode == "list":
            self._list_view.select(self._selected_iid)
            self._list_view.focus_set()

    def _toggle_review(self) -> None:
        self._needs_review = not self._needs_review
        self._sync_view_buttons()
        self._apply_view(reset=True)
        self._scroll_cards_to_top()

    def _on_list_sort(self, column_id: str) -> None:
        labels = {
            "name": "Name",
            "id": "ID",
            "level": "Level",
            "star": "Star",
            "bond": "Bond",
            "skills": "EX skill",
            "detail": "Name",
            "quantity": "Quantity",
            "rarity": "Rarity",
        }
        label = labels.get(column_id)
        if label and label in self._sort_combo.cget("values"):
            if self._cards_sort.get() == label:
                self._toggle_sort_direction()
            else:
                self._cards_sort.set(label)
                self._on_cards_filter_changed()

    def focus_editor(self) -> None:
        for child in self._editor_host.winfo_children():
            for widget in child.winfo_children():
                if isinstance(widget, (ttk.Entry, ttk.Spinbox)):
                    widget.focus_set()
                    return
                for sub in widget.winfo_children():
                    if isinstance(sub, (ttk.Entry, ttk.Spinbox)):
                        sub.focus_set()
                        return

    def _list_data(
        self, kind: str, visible: list, specs: list[CardSpec]
    ) -> tuple[list[tuple[str, str, int]], list[tuple[str, tuple[str, ...]]]]:
        if kind == "student":
            columns = [
                ("name", "Name", 220),
                ("id", "ID", 70),
                ("level", "Lv", 55),
                ("star", "Star", 55),
                ("bond", "Bond", 60),
                ("skills", "EX/B/P/S", 130),
            ]
            rows: list[tuple[str, tuple[str, ...]]] = []
            for (iid, record, _info, _index), spec in zip(visible, specs):
                parts = []
                for key in ("ex", "basic", "passive", "sub"):
                    value = get_stat(record, key)
                    parts.append(str(value) if value is not None else "-")
                skills = "/".join(parts)
                rows.append(
                    (
                        iid,
                        (
                            spec.name,
                            str(record.get("id") or ""),
                            str(get_stat(record, "level") or ""),
                            str(get_stat(record, "star") or ""),
                            str(get_stat(record, "bond") or ""),
                            skills,
                        ),
                    )
                )
            return columns, rows

        columns = [
            ("name", "Name", 250),
            ("detail", "Detail", 160),
            ("quantity", "Qty", 80),
            ("rarity", "Rarity / Tier", 110),
        ]
        rows = [
            (
                spec.key,
                (
                    spec.name,
                    spec.detail,
                    "" if spec.quantity is None else str(spec.quantity),
                    spec.badges[0][1] if spec.badges else "",
                ),
            )
            for spec in specs
        ]
        return columns, rows

    def _toggle_sort_direction(self) -> None:
        self._sort_descending = not self._sort_descending
        icon = "sort-down" if self._sort_descending else "sort-up"
        tip = (
            "Descending (click to sort Ascending)"
            if self._sort_descending
            else "Ascending (click to sort Descending)"
        )
        self._sort_dir_btn.configure(icon=icon)
        self._sort_tip.text = tip
        self._on_cards_filter_changed()

    def _current_sort_key(self) -> str:
        return self._current_sort_key_for(self._cards_sort.get())

    def _current_sort_key_for(self, label: str) -> str:
        return {label_: key_ for key_, label_ in self._sort_fields()}.get(
            label, "default"
        )

    def _clear_filters(self) -> None:
        self._cancel_filter_job()
        self._cards_search.set("")
        self._sync_search_clear()
        self._filters.clear()
        self._apply_view(reset=True)
        self._scroll_cards_to_top()

    def _clear_search(self) -> None:
        self._cards_search.set("")
        self._sync_search_clear()
        self._on_cards_filter_changed()

    def _sync_search_clear(self) -> None:
        if self._cards_search.get().strip():
            self._search_clear.pack(side="left", padx=(2, 0))
        else:
            self._search_clear.pack_forget()

    def _on_search_key(self, _event=None) -> None:
        self._sync_search_clear()
        self._schedule_cards_filter()

    def _on_search_enter(self, _event=None) -> str:
        self._on_cards_filter_changed()
        keys = [spec.key for spec in self._card_specs]
        if keys and self._selected_iid not in keys:
            self._cards.reveal(keys[0])
            self._cards.select(keys[0])
            self._select_card(keys[0])
        return "break"

    def focus_search(self) -> None:
        if self._view_mode == "json":
            self._set_view_mode(self._last_browse_mode)
        self._search_entry.focus_set()
        self._search_entry.selection_range(0, "end")
        self._search_entry.icursor("end")

    def _on_cards_filter_changed(self) -> None:
        self._cancel_filter_job()
        if self.doc is None:
            return
        self._apply_view(reset=True)
        self._scroll_cards_to_top()

    def _cancel_filter_job(self) -> None:
        if self._cards_filter_job is None:
            return
        try:
            self.after_cancel(self._cards_filter_job)
        except (tk.TclError, ValueError):
            pass
        self._cards_filter_job = None

    def _schedule_cards_filter(self) -> None:
        self._cancel_filter_job()
        self._cards_filter_job = self.after(180, self._on_cards_filter_changed)

    def _load_entries(self) -> None:
        self._entries = []
        self._spec_cache.clear()
        self._groups = ()
        self._noun = "entries"
        kind = self._card_kind()
        if self.doc is None or kind == "generic":
            self._filters.set_groups((), role=False)
            return

        if kind == "student":
            characters = (
                self.doc.get("characters", []) if isinstance(self.doc, dict) else []
            )
            entries: list[SortEntry] = []
            for index, record in enumerate(characters):
                if not isinstance(record, dict):
                    continue
                info = (
                    gamedata.student(record.get("id"))
                    or gamedata.student_by_name(record.get("name"))
                    or {}
                )
                entries.append((f"s{index}", record, info, index))
            self._entries = entries
            self._groups = catalog.student_groups(entries)
            self._noun = "students"
            self._filters.set_groups(self._groups, role=True, bond_gear=True)
        elif kind == "equipment":
            self._entries = catalog.equipment_entries(self.doc)
            self._groups = catalog.equipment_groups(self._entries)
            self._filters.set_groups(self._groups)
        elif kind == "items":
            self._entries = catalog.item_entries(
                self.doc, known=self.kind == scanner_files.ITEMS_PROCESSED
            )
            self._groups = catalog.item_groups(self._entries)
            self._noun = "items"
            self._filters.set_groups(self._groups)
        else:
            self._entries = catalog.currency_entries(
                self.doc,
                known=self.kind == scanner_files.CURRENCIES_PROCESSED,
            )
            self._noun = "currencies"
            self._filters.set_groups((), role=False)

    def _cached_spec(self, key: str, build: Callable[[], CardSpec]) -> CardSpec:
        spec = self._spec_cache.get(key)
        if spec is None:
            spec = build()
            self._spec_cache[key] = spec
        return spec

    def _apply_view(self, *, reset: bool = True) -> None:
        kind = self._card_kind()
        query = self._cards_search.get()
        selected = self._filters.selection()
        hide_empty = (
            self._cards_hide_empty.get()
            if kind in ("equipment", "items", "currencies")
            else False
        )
        visible: list = []
        specs: list[CardSpec] = []

        if kind == "student":
            state = StudentFilterState(
                schools=selected.get("school", set()),
                clubs=selected.get("club", set()),
                role=self._filters.role(),
                attack_types=selected.get("attack", set()),
                armor_types=selected.get("armor", set()),
                has_bond_gear=self._filters.bond_gear(),
                search=query,
            )
            visible = filter_student_entries(self._entries, state)
            if self._needs_review:
                visible = [entry for entry in visible if student_needs_review(entry[1])]
            visible = sort_student_entries(
                visible,
                field=self._current_sort_key(),
                descending=self._sort_descending,
            )
            specs = [
                self._cached_spec(
                    iid,
                    lambda r=record, k=iid, m=info: StudentCard.spec_for(r, k, m),
                )
                for iid, record, info, _index in visible
            ]
        elif kind == "equipment":
            visible = catalog.filter_equipment(
                self._entries, selected, query, hide_empty=hide_empty
            )
            visible = catalog.sort_entries(
                visible, self._current_sort_key(), self._sort_descending
            )
            specs = [
                self._cached_spec(entry.iid, lambda row=entry: equipment_spec(row))
                for entry in visible
            ]
        elif kind == "items":
            visible = catalog.filter_items(
                self._entries, selected, query, hide_empty=hide_empty
            )
            visible = catalog.sort_entries(
                visible, self._current_sort_key(), self._sort_descending
            )
            known = self.kind == scanner_files.ITEMS_PROCESSED
            specs = [
                self._cached_spec(
                    entry.iid, lambda row=entry: item_spec(row, known=known)
                )
                for entry in visible
            ]
        elif kind == "currencies":
            visible = catalog.filter_currencies(
                self._entries, query, hide_empty=hide_empty
            )
            visible = catalog.sort_entries(
                visible, self._current_sort_key(), self._sort_descending
            )
            specs = [
                self._cached_spec(entry.iid, lambda row=entry: currency_spec(row))
                for entry in visible
            ]

        self._card_specs = specs
        keys = {spec.key for spec in specs}
        if self._selected_iid is not None and self._selected_iid not in keys:
            self._selected_iid = None
            self._selected_payload = None
            self._show_editor_placeholder(clear=False)
            self._update_preview(None)
        if kind != "generic":
            self._filters.set_count(
                len(visible),
                len(self._entries),
                self._noun,
                extra_active=bool(query.strip()),
            )
            columns, rows = self._list_data(kind, visible, specs)
            assets = [(spec.asset, spec.fit) for spec in specs]
            self._list_view.set_rows(columns, rows, assets)
            self._list_view.select(self._selected_iid)
        self._render_cards(reset=reset)

    # ------------------------------------------------------------------
    # Loading
    # ------------------------------------------------------------------
    def load_initial(self, preferred: Path | None = None) -> None:
        if preferred is not None and Path(preferred).is_file():
            self.load_path(preferred)
            return
        spec = scanner_files.newest_file()
        if spec is None:
            self._empty_state("No scanner output found yet. Run a scan or click Open…")
            return
        self.load_path(spec.path)

    def load_path(self, path: Path, *, select_first: bool = True) -> None:
        self._loading = True
        self._load_token += 1
        self._set_info(f"Loading {relative(path)}…")
        thread = threading.Thread(
            target=self._read_worker,
            args=(Path(path), select_first, self._load_token),
            daemon=True,
        )
        thread.start()

    def _read_worker(self, path: Path, select_first: bool, token: int) -> None:
        result: dict = {"path": path, "select_first": select_first, "token": token}
        try:
            text = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            result["error"] = f"{relative(path)} does not exist yet."
        except OSError as exc:
            result["error"] = f"Could not read {relative(path)}: {exc}"
        else:
            try:
                result["doc"] = json.loads(text)
                result["mtime"] = path.stat().st_mtime
            except (ValueError, OSError) as exc:
                result["error"] = f"{relative(path)} is not valid JSON: {exc}"
        self._on_post(lambda: self._finish_load(result))

    def _finish_load(self, result: dict) -> None:
        if result.get("token") != self._load_token:
            return
        if not self.winfo_exists():
            return
        self._loading = False
        path: Path = result["path"]
        if error := result.get("error"):
            self.doc = None
            self._saved_doc = None
            self.path = path
            self.spec = scanner_files.identify(path)
            self.kind = self.spec.kind if self.spec else scanner_files.GENERIC
            self._loaded_mtime = None
            self._sync_raw_mode_for_spec()
            self._reset_view_state()
            self._render()
            self.after_idle(self._scroll_cards_to_top)
            self._set_info(error)
            self._on_log(f"Data tab: {error}", "warn")
            return

        self.doc = result["doc"]
        self._saved_doc = copy.deepcopy(result["doc"])
        self.path = path
        self.spec = scanner_files.identify(path)
        if self.spec is not None:
            self.kind = self.spec.kind
        elif self.kind not in (
            scanner_files.STUDENTS_PROCESSED,
            scanner_files.STUDENTS_RAW,
            scanner_files.EQUIPMENT_PROCESSED,
            scanner_files.ITEMS_PROCESSED,
            scanner_files.COUNTS_RAW,
            scanner_files.CURRENCIES_RAW,
            scanner_files.CURRENCIES_PROCESSED,
        ):
            self.kind = scanner_files.GENERIC
        self._loaded_mtime = result.get("mtime")
        self._sync_raw_mode_for_spec()
        self._set_dirty(False)
        self._reset_view_state()
        self._render()
        if result.get("select_first") and self._card_specs:
            iid = self._card_specs[0].key
            payload = self._payloads.get(iid)
            if payload is not None and self._select_payload(payload) is not None:
                self._cards.select(iid)
        self.after_idle(self._scroll_cards_to_top)
        self._on_log(f"Data tab: loaded {relative(path)}", "dim")

    def _sync_raw_mode_for_spec(self) -> None:
        if self.spec is not None and bool(self.spec.raw) != self._raw_mode.get():
            self._raw_mode.set(bool(self.spec.raw))
            self._rebuild_dataset_strip()

    def open_path(self, path: Path) -> bool:
        if not self._may_replace(f"opening {relative(path)}"):
            return False
        self.load_path(path)
        return True

    def browse(self) -> None:
        if not self._may_replace("opening another file"):
            return
        chosen = filedialog.askopenfilename(
            parent=self,
            title="Open a JSON file",
            initialdir=str(self.path.parent if self.path else Path_Config.OUTPUT_DIR),
            filetypes=list(JSON_FILETYPES),
        )
        if chosen:
            self.load_path(Path(chosen))

    def _may_replace(self, action: str) -> bool:
        if not self.dirty:
            return True
        answer = ask_save_discard_cancel(
            self,
            "Unsaved data changes",
            f"{self.path.name if self.path else 'The loaded data'} has unsaved edits. "
            f"Save them before {action}?",
            save="Save",
            discard="Discard edits",
        )
        if answer == "save":
            return self.save()
        return answer == "discard"

    # ------------------------------------------------------------------
    # Saved-value snapshot helpers (used by Reset / Revert)
    # ------------------------------------------------------------------
    def _saved_entry_for(self, stored: object) -> tuple[bool, object]:
        """Return ``(found, deepcopy_of_value)`` from ``_saved_doc``."""
        if stored is None or self._saved_doc is None:
            return False, None
        kind = stored[0]
        if kind == "student" and isinstance(self._saved_doc, dict):
            saved_chars = self._saved_doc.get("characters", [])
            idx = stored[1]
            cur_chars = (
                self.doc.get("characters", []) if isinstance(self.doc, dict) else []
            )
            cur_id = (
                str(cur_chars[idx].get("id") or "")
                if 0 <= idx < len(cur_chars) and isinstance(cur_chars[idx], dict)
                else ""
            )
            if (
                0 <= idx < len(saved_chars)
                and isinstance(saved_chars[idx], dict)
                and not cur_id
                or str(saved_chars[idx].get("id") or "") == cur_id
            ):
                return True, copy.deepcopy(saved_chars[idx])
            if cur_id:
                for row in saved_chars:
                    if isinstance(row, dict) and str(row.get("id") or "") == cur_id:
                        return True, copy.deepcopy(row)
            return False, None
        if kind == "equipment" and isinstance(self._saved_doc, dict):
            cat, tier = stored[1], stored[2]
            tiers = self._saved_doc.get(cat)
            if isinstance(tiers, dict) and tier in tiers:
                return True, copy.deepcopy(tiers[tier])
            return False, None
        if kind in ("entry", "currency") and isinstance(self._saved_doc, dict):
            key = stored[1]
            if key in self._saved_doc:
                return True, copy.deepcopy(self._saved_doc[key])
            return False, None
        return False, None

    def _sync_dirty_with_saved(self) -> None:
        if self._saved_doc is not None and self.doc == self._saved_doc:
            self._set_dirty(False)
        else:
            self._set_dirty(True)

    # ------------------------------------------------------------------
    # Rendering
    # ------------------------------------------------------------------
    def _empty_state(self, message: str) -> None:
        self.doc = None
        self._saved_doc = None
        self._reset_view_state()
        self._render()
        self._set_info(message)

    def _reset_view_state(self) -> None:
        self._cancel_filter_job()
        self._filters.close_popups()
        self._cards_search.set("")
        self._sync_search_clear()
        self._cards_hide_empty.set(True)
        self._filters.clear()

    def _render(self, select: object | None = None) -> None:
        self._payloads.clear()
        self._selected_iid = None
        self._selected_payload = None
        self._clear_editor()
        self._import_summary = ""

        self._update_view_controls()
        self._load_entries()

        if self.doc is None:
            if self.path is not None and not self._info.cget("text"):
                self._set_info(f"{relative(self.path)} is not loaded.")
            self._apply_view()
            self._sync_file_choice()
            self._sync_buttons()
            self._notify_file_changed()
            self._show_editor_placeholder(clear=False)
            self._update_preview(None)
            self._refresh_entry_raw()
            return

        renderers = {
            scanner_files.STUDENTS_PROCESSED: self._render_students,
            scanner_files.STUDENTS_RAW: self._render_students,
            scanner_files.EQUIPMENT_PROCESSED: self._render_equipment,
            scanner_files.ITEMS_PROCESSED: self._render_items,
            scanner_files.COUNTS_RAW: self._render_items,
            scanner_files.CURRENCIES_RAW: self._render_currencies,
            scanner_files.CURRENCIES_PROCESSED: self._render_currencies,
            scanner_files.GENERIC: self._render_generic,
        }
        renderers.get(self.kind, self._render_generic)()
        self._apply_view(reset=select is None)
        self._update_info()
        self._sync_file_choice()
        self._sync_buttons()
        self._notify_file_changed()
        if self._view_mode == "json":
            self._refresh_raw()
        iid = self._select_payload(select) if select is not None else None
        if iid is None:
            self._show_editor_placeholder(clear=False)
            self._update_preview(None)
            self._refresh_entry_raw()
        else:
            self._cards.reveal(iid)
            self._cards.select(iid)
        self._retain_images()

    def _render_students(self) -> None:
        characters = (
            self.doc.get("characters", []) if isinstance(self.doc, dict) else []
        )
        self._import_summary = f"{len(characters)} students"
        for index, record in enumerate(characters):
            if not isinstance(record, dict):
                continue
            self._payloads[f"s{index}"] = ("student", index)

    def _render_equipment(self) -> None:
        grouped = self.doc if isinstance(self.doc, dict) else {}
        total = 0
        for category, tiers in grouped.items():
            if not isinstance(tiers, dict):
                continue
            for tier, value in tiers.items():
                self._payloads[f"e{category}|{tier}"] = (
                    "equipment",
                    str(category),
                    str(tier),
                )
                if isinstance(value, int):
                    total += value
        self._import_summary = f"{len(grouped)} categories · {total:,} units"

    def _render_items(self) -> None:
        entries = self.doc if isinstance(self.doc, dict) else {}
        total = 0
        for index, (key, value) in enumerate(entries.items()):
            self._payloads[f"i{index}"] = ("entry", str(key))
            if isinstance(value, int):
                total += value
        self._import_summary = f"{len(entries)} entries · {total:,} units"

    def _render_currencies(self) -> None:
        entries = self.doc if isinstance(self.doc, dict) else {}
        for key in entries:
            self._payloads[f"cur{key}"] = ("currency", str(key))
        self._import_summary = f"{len(entries)} currencies"

    def _render_generic(self) -> None:
        nodes = 0

        def walk(value: object) -> None:
            nonlocal nodes
            if nodes >= GENERIC_NODE_LIMIT:
                return
            nodes += 1
            if isinstance(value, dict):
                for child in value.values():
                    walk(child)
            elif isinstance(value, list):
                for child in value:
                    walk(child)

        walk(self.doc)
        self._import_summary = (
            f"raw JSON ({nodes} nodes)"
            if nodes < GENERIC_NODE_LIMIT
            else f"raw JSON (first {GENERIC_NODE_LIMIT} nodes)"
        )

    def _select_payload(self, payload: object) -> str | None:
        for iid, stored in self._payloads.items():
            if stored == payload:
                self._selected_iid = iid
                self._on_select()
                return iid
        return None

    def _on_view_changed(self, _event=None) -> None:
        self._filters.close_popups()
        if self._view_tabs.index("current") == _TAB_RAW:
            self._refresh_entry_raw()

    # ------------------------------------------------------------------
    # Cards
    # ------------------------------------------------------------------
    def _render_cards(self, *, reset: bool = True) -> None:
        self._cards.set_empty_message(
            self._cards_empty_message(),
            reset=self._reset_empty_state if self._entries else None,
        )
        self._cards.set_specs(self._card_specs, reset=reset)
        self._cards.select(self._selected_iid)
        self._update_position()

    def _update_position(self) -> None:
        keys = [spec.key for spec in self._card_specs]
        if self._selected_iid in keys:
            self._position.configure(
                text=f"{keys.index(self._selected_iid) + 1} / {len(keys)}"
            )
        else:
            self._position.configure(text="")

    def _select_neighbour(self, step: int) -> None:
        keys = [spec.key for spec in self._card_specs]
        if not keys:
            return
        if self._selected_iid in keys:
            index = (keys.index(self._selected_iid) + step) % len(keys)
        else:
            index = len(keys) - 1 if step < 0 else 0
        key = keys[index]
        self._cards.reveal(key)
        self._cards.select(key)
        self._select_card(key)

    def _cards_empty_message(self) -> str:
        if self.doc is None:
            return "Nothing loaded yet."
        if self.kind == scanner_files.GENERIC:
            return (
                "Cards are available for students, items, equipment and currencies. "
                "Use Full JSON to edit this file."
            )
        if not self._entries:
            return f"This file has no {self._noun}."
        return f"No {self._noun} match these filters."

    def _reset_empty_state(self) -> None:
        self._cards_hide_empty.set(False)
        self._clear_filters()

    def _scroll_cards_to_top(self) -> None:
        self._cards.scroll_to_top()

    def restyle_cards(self) -> None:
        self._cards.restyle()
        self._list_view.restyle()
        self._filters.close_popups()
        self._filters.restyle()
        self._preview.reload()

    def apply_image_settings(
        self, settings: AppSettings, *, initial: bool = False
    ) -> None:
        changed = self._images.configure(settings.local_image_dir or None)
        if initial or not changed:
            return
        self._cards.reload_images()
        self._preview.reload()
        self._retain_images()

    def _select_card(self, iid: str) -> None:
        if iid not in self._payloads or iid == self._selected_iid:
            return
        self._selected_iid = iid
        self._on_select()

    def _highlight_card(self, iid: str | None) -> None:
        self._cards.select(iid)
        if self._view_mode == "list":
            self._list_view.select(iid)

    def _spec_for(self, iid: str | None) -> CardSpec | None:
        return self._spec_cache.get(iid) if iid is not None else None

    def _update_preview(self, iid: str | None) -> None:
        spec = self._spec_for(iid)
        if spec is not None:
            self._preview_title.configure(text=spec.name or "(unnamed)")
            self._preview_subtitle.configure(text=spec.detail or spec.kind.title())
            self._preview.set_asset(spec.asset, fit=spec.fit, tint=spec.tint)
        else:
            self._preview_title.configure(text="Nothing selected")
            self._preview_subtitle.configure(text="")
            self._preview.clear()
        self._update_review_banner(iid)

    def _update_review_banner(self, iid: str | None) -> None:
        stored = self._payloads.get(iid) if iid is not None else None
        if stored is None or stored[0] != "student" or not isinstance(self.doc, dict):
            self._review_banner.grid_remove()
            return
        characters = self.doc.get("characters", [])
        idx = stored[1]
        if not (0 <= idx < len(characters)):
            self._review_banner.grid_remove()
            return
        reasons = review_reasons(characters[idx])
        if not reasons:
            self._review_banner.grid_remove()
            return
        self._review_banner.configure(text=f"⚠ Check: {', '.join(reasons)}")
        self._review_banner.grid()

    def _retain_images(self) -> None:
        self._images.retain([*self._cards.image_keys(), *self._preview.image_keys()])

    def _set_info(self, text: str) -> None:
        self._info.configure(text=text)

    def _update_info(self) -> None:
        parts: list[str] = []
        if self.path is not None:
            parts.append(_elide_middle(relative(self.path)))
        if self._loaded_mtime:
            parts.append(
                time.strftime(
                    "modified %Y-%m-%d %H:%M", time.localtime(self._loaded_mtime)
                )
            )
        if self._import_summary:
            parts.append(self._import_summary)
        self._set_info("  ·  ".join(parts))

    def _sync_file_choice(self) -> None:
        active = self.spec.key if self.spec is not None else None
        for key, btn in self._dataset_buttons.items():
            btn.configure(bootstyle="primary" if key == active else "outline")

    def _sync_buttons(self) -> None:
        loaded = self.doc is not None
        self._save_button.configure(
            state="normal" if loaded else "disabled",
            bootstyle="success" if (loaded and self.dirty) else "outline",
        )
        self._save_as_button.configure(state="normal" if loaded else "disabled")
        self._full_json_button.configure(state="normal" if loaded else "disabled")
        self._reload_button.configure(
            state="normal" if self.path is not None else "disabled"
        )
        addable = loaded and self.kind in (
            scanner_files.STUDENTS_PROCESSED,
            scanner_files.STUDENTS_RAW,
            scanner_files.ITEMS_PROCESSED,
            scanner_files.COUNTS_RAW,
            scanner_files.EQUIPMENT_PROCESSED,
            scanner_files.CURRENCIES_RAW,
            scanner_files.CURRENCIES_PROCESSED,
        )
        self._add_button.configure(state="normal" if addable else "disabled")

        raw_spec = self._source_raw_spec()
        if raw_spec is not None and raw_spec.path.is_file():
            self._reprocess_button.configure(state="normal")
            self._reprocess_tip.text = f"Rebuild processed JSON from {raw_spec.display}"
        else:
            self._reprocess_button.configure(state="disabled")
            self._reprocess_tip.text = (
                "No raw scan file found for this view (switch to Raw files to check)"
                if raw_spec is None
                else f"Missing raw scan file: {raw_spec.display}"
            )

    def _notify_file_changed(self) -> None:
        if self._on_file_changed is not None:
            self._on_file_changed()

    def _set_dirty(self, dirty: bool) -> None:
        if dirty == self.dirty:
            return
        self.dirty = dirty
        self._dirty_label.configure(text="● unsaved changes" if dirty else "")
        self._sync_buttons()
        if self._on_dirty_changed is not None:
            self._on_dirty_changed(dirty)

    def _mark_dirty(self) -> None:
        self._sync_dirty_with_saved()
        self._update_info()
        if self._view_mode == "json":
            self._refresh_raw()
        elif self._view_tabs.index("current") == _TAB_RAW:
            self._refresh_entry_raw()

    # ------------------------------------------------------------------
    # Editor
    # ------------------------------------------------------------------
    def _clear_editor(self) -> None:
        self._field_vars.clear()
        self._name_var = None
        self._id_var = None
        self._student_editor_built = False
        for child in self._editor_host.winfo_children():
            child.destroy()

    def _show_editor_placeholder(self, *, clear: bool = True) -> None:
        self._editor_host.pack_forget()
        if clear:
            self._clear_editor()
        self._placeholder.pack(anchor="w", pady=8)
        self._set_editor_actions_enabled(False)

    def _editor_card(
        self,
        title: str,
        *,
        on_max: Callable[[], None] | None = None,
        on_reset: Callable[[], None] | None = None,
    ) -> ttk.Frame:
        """Clean bordered card with a dedicated header row (no label overlap)."""
        outer = ttk.Frame(
            self._editor_host,
            padding=(10, 8),
            relief="solid",
            borderwidth=1,
        )
        outer.pack(fill="x", pady=(0, 8))

        header = ttk.Frame(outer)
        header.pack(fill="x", pady=(0, 6))
        ttk.Label(header, text=title, font=heading(9)).pack(side="left")

        if on_max is not None:
            button(
                header,
                "Max",
                "arrow-up-short",
                style="ghost",
                command=on_max,
                tip=f"Set {title.lower()} to max values",
                padding=(5, 1),
            ).pack(side="right")
        if on_reset is not None:
            button(
                header,
                "",
                "arrow-counterclockwise",
                style="ghost",
                command=on_reset,
                tip=f"Reset {title.lower()} back to last saved values",
                padding=(4, 1),
            ).pack(side="right", padx=(0, 2))

        body = ttk.Frame(outer)
        body.pack(fill="x")
        return body

    def _on_select(self) -> None:
        iid = self._selected_iid
        self._highlight_card(iid)
        self._update_position()
        stored = self._payloads.get(iid) if iid is not None else None
        if stored == self._selected_payload:
            return
        self._selected_payload = stored
        if stored is None:
            self._show_editor_placeholder()
            self._update_preview(None)
            self._refresh_entry_raw()
            return
        if stored[0] != "student":
            self._clear_editor()
        kind = stored[0]
        if kind == "student":
            self._select_student_editor(stored[1])
        else:
            if kind == "equipment":
                self._build_equipment_editor(stored[1], stored[2])
            elif kind == "entry":
                self._build_entry_editor(stored[1])
            else:
                self._build_currency_editor(stored[1])
            self._placeholder.pack_forget()
            self._editor_host.pack(fill="x", expand=True)
            self._bind_apply(self._editor_host)
        self._set_editor_actions_enabled(True)
        self._update_preview(iid)
        if self._view_tabs.index("current") == _TAB_RAW:
            self._refresh_entry_raw()
        self._retain_images()

    def _select_student_editor(self, index: int) -> None:
        characters = (
            self.doc.get("characters", []) if isinstance(self.doc, dict) else []
        )
        if not (0 <= index < len(characters)):
            return
        self._placeholder.pack_forget()
        self._editor_host.pack(fill="x", expand=True)
        if not self._student_editor_built:
            self._build_student_editor()
            self._bind_apply(self._editor_host)
            self._student_editor_built = True
        self._fill_student_editor(characters[index])

    def _fill_student_editor(self, record: dict) -> None:
        if self._name_var is not None:
            self._name_var.set(str(record.get("name", "")))
        if self._id_var is not None:
            self._id_var.set(str(record.get("id", "")))
        for field in student_fields(self.kind):
            var = self._field_vars.get(field.key)
            if var is not None:
                value = get_stat(record, field.key)
                var.set("" if value is None else str(value))

    def _revert_editor(self) -> None:
        """Reset the selected entry back to its last-saved value on disk."""
        stored = self._payloads.get(self._selected_iid) if self._selected_iid else None
        if stored is None:
            return
        found, saved = self._saved_entry_for(stored)
        if not found:
            self._selected_payload = None
            self._on_select()
            return
        self._restore_stored_value(stored, saved)

    def _restore_stored_value(self, stored: tuple, value: object) -> None:
        kind = stored[0]
        if kind == "student" and isinstance(self.doc, dict):
            self.doc["characters"][stored[1]] = value
        elif kind == "equipment" and isinstance(self.doc, dict):
            self.doc.setdefault(stored[1], {})[stored[2]] = value
        elif kind in ("entry", "currency") and isinstance(self.doc, dict):
            self.doc[stored[1]] = value
        self._mark_dirty()
        self._render(select=stored)

    def _bind_apply(self, widget, seen: set[int] | None = None) -> None:
        seen = seen if seen is not None else set()
        if id(widget) in seen:
            return
        seen.add(id(widget))
        if isinstance(widget, (ttk.Entry, ttk.Spinbox)):
            widget.bind("<Return>", self._apply_on_enter)
            widget.bind("<Control-Return>", self._apply_on_enter)
        for child in widget.winfo_children():
            self._bind_apply(child, seen)

    def _apply_on_enter(self, _event=None) -> str:
        self._apply_current()
        return "break"

    def _apply_current(self) -> None:
        stored = self._payloads.get(self._selected_iid) if self._selected_iid else None
        if stored is None:
            return
        kind = stored[0]
        if kind == "student":
            self._apply_student(stored[1])
        elif kind == "equipment":
            self._apply_equipment(stored[1], stored[2])
        elif kind == "entry":
            self._apply_entry(stored[1])
        else:
            self._apply_currency(stored[1])

    def _remove_current(self) -> None:
        stored = self._payloads.get(self._selected_iid) if self._selected_iid else None
        if stored is None:
            return
        kind = stored[0]
        if kind == "student":
            self._remove_student(stored[1])
        elif kind == "equipment":
            self._remove_equipment(stored[1], stored[2])
        else:
            self._remove_entry(stored[1])

    def _max_fields(self, keys: tuple[str, ...]) -> None:
        specs = {field.key: field for field in student_fields(self.kind)}
        for key in keys:
            field = specs.get(key)
            var = self._field_vars.get(key)
            if field is not None and var is not None and field.maximum is not None:
                var.set(str(field.maximum))

    def _reset_fields(self, keys: tuple[str, ...]) -> None:
        stored = self._payloads.get(self._selected_iid) if self._selected_iid else None
        if stored is None:
            return
        found, saved = self._saved_entry_for(stored)
        if not found or not isinstance(saved, dict):
            _s, saved = self._selected_entry_value()
        if not isinstance(saved, dict):
            return
        for key in keys:
            var = self._field_vars.get(key)
            if var is not None:
                val = get_stat(saved, key)
                var.set("" if val is None else str(val))

    def _show_field_menu(
        self, event: tk.Event, field: Field, var: tk.StringVar
    ) -> None:
        """Right-click quick actions for a single stat input."""
        menu = tk.Menu(self, tearoff=0)
        if field.maximum is not None:
            menu.add_command(
                label=f"Set to max ({field.maximum})",
                command=lambda: var.set(str(field.maximum)),
            )
        menu.add_command(
            label=f"Set to min ({field.minimum})",
            command=lambda: var.set(str(field.minimum)),
        )
        stored = self._payloads.get(self._selected_iid) if self._selected_iid else None
        found, saved = self._saved_entry_for(stored)
        if found and isinstance(saved, dict):
            orig = get_stat(saved, field.key)
            if orig != "":
                menu.add_separator()
                menu.add_command(
                    label=f"Reset to saved ({orig})",
                    command=lambda v=str(orig): var.set(v),
                )
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def _build_student_editor(self) -> None:
        specs = {field.key: field for field in student_fields(self.kind)}

        def spin_cell(
            parent: ttk.Frame,
            field: Field,
            *,
            col: int,
            row: int,
            short: str,
            width: int = 4,
        ) -> None:
            box = ttk.Frame(parent)
            box.grid(row=row, column=col, sticky="ew", padx=3, pady=2)
            ttk.Label(box, text=short, style=MUTED).pack(anchor="w")
            var = tk.StringVar(value="")
            spin = ttk.Spinbox(
                box,
                from_=field.minimum,
                to=field.maximum if field.maximum is not None else 999999,
                textvariable=var,
                width=width,
            )
            spin.pack(fill="x", pady=(1, 0))
            tip = field.label
            if field.maximum is not None:
                tip = f"{tip} ({field.minimum}–{field.maximum}) · right-click for quick set"
            if field.help:
                tip = f"{tip} — {field.help}"
            ttk.ToolTip(spin, text=tip)
            spin.bind(
                "<Button-3>", lambda e, f=field, v=var: self._show_field_menu(e, f, v)
            )
            spin.bind(
                "<Button-2>", lambda e, f=field, v=var: self._show_field_menu(e, f, v)
            )
            self._field_vars[field.key] = var

        # 1. Identity
        id_card = self._editor_card("Identity")
        id_card.columnconfigure(1, weight=1)
        ttk.Label(id_card, text="Name", style=MUTED).grid(
            row=0, column=0, sticky="w", pady=2, padx=(0, 8)
        )
        self._name_var = tk.StringVar(value="")
        ttk.Entry(id_card, textvariable=self._name_var).grid(
            row=0, column=1, sticky="ew", pady=2
        )
        ttk.Label(id_card, text="ID", style=MUTED).grid(
            row=1, column=0, sticky="w", pady=2, padx=(0, 8)
        )
        self._id_var = tk.StringVar(value="")
        id_row = ttk.Frame(id_card)
        id_row.grid(row=1, column=1, sticky="ew", pady=2)
        ttk.Entry(id_row, textvariable=self._id_var, width=10).pack(side="left")
        button(
            id_row,
            "Pick…",
            "search",
            style="outline",
            command=self._pick_student_identity,
            tip="Pick the student name and ID from students.json (keeps your stats)",
            padding=(6, 2),
        ).pack(side="left", padx=(6, 0))
        ttk.Label(id_row, text="blank if unknown", style=MUTED).pack(
            side="left", padx=(6, 0)
        )

        # 2. Core (Max sets Level + Star, leaves Bond alone)
        core_keys = ("level", "star", "bond")
        core_card = self._editor_card(
            "Core",
            on_max=lambda: self._max_fields(("level", "star")),
            on_reset=lambda: self._reset_fields(core_keys),
        )
        for c in range(3):
            core_card.columnconfigure(c, weight=1, uniform="core")
        spin_cell(core_card, specs["level"], col=0, row=0, short="Level")
        spin_cell(core_card, specs["star"], col=1, row=0, short="Star")
        spin_cell(core_card, specs["bond"], col=2, row=0, short="Bond")

        # 3. Skills
        skill_keys = ("ex", "basic", "passive", "sub")
        skill_card = self._editor_card(
            "Skills",
            on_max=lambda: self._max_fields(skill_keys),
            on_reset=lambda: self._reset_fields(skill_keys),
        )
        for c in range(4):
            skill_card.columnconfigure(c, weight=1, uniform="skills")
        spin_cell(skill_card, specs["ex"], col=0, row=0, short="EX")
        spin_cell(skill_card, specs["basic"], col=1, row=0, short="Basic")
        spin_cell(skill_card, specs["passive"], col=2, row=0, short="Passive")
        spin_cell(skill_card, specs["sub"], col=3, row=0, short="Sub")

        # 4. Gear & UE (Max sets UE, UE Lv, G1–G3; leaves Bond Gear alone)
        gear_bond_key = (
            "gear_bond" if self.kind == scanner_files.STUDENTS_RAW else "bond_gear"
        )
        gear_keys = ("ue", "ue_level", gear_bond_key, "gear1", "gear2", "gear3")
        gear_card = self._editor_card(
            "Gear & UE",
            on_max=lambda: self._max_fields(
                ("ue", "ue_level", "gear1", "gear2", "gear3")
            ),
            on_reset=lambda: self._reset_fields(gear_keys),
        )
        for c in range(3):
            gear_card.columnconfigure(c, weight=1, uniform="gears")
        spin_cell(gear_card, specs["ue"], col=0, row=0, short="UE")
        spin_cell(gear_card, specs["ue_level"], col=1, row=0, short="UE Lv")
        spin_cell(gear_card, specs[gear_bond_key], col=2, row=0, short="Bond G")
        spin_cell(gear_card, specs["gear1"], col=0, row=1, short="G1")
        spin_cell(gear_card, specs["gear2"], col=1, row=1, short="G2")
        spin_cell(gear_card, specs["gear3"], col=2, row=1, short="G3")

        # 5. Talents
        hp_key = "talent_hp" if self.kind == scanner_files.STUDENTS_RAW else "book_hp"
        atk_key = (
            "talent_atk" if self.kind == scanner_files.STUDENTS_RAW else "book_atk"
        )
        heal_key = (
            "talent_healing" if self.kind == scanner_files.STUDENTS_RAW else "book_heal"
        )
        talent_keys = (hp_key, atk_key, heal_key)
        talent_card = self._editor_card(
            "Talents",
            on_max=lambda: self._max_fields(talent_keys),
            on_reset=lambda: self._reset_fields(talent_keys),
        )
        for c in range(3):
            talent_card.columnconfigure(c, weight=1, uniform="talents")
        spin_cell(talent_card, specs[hp_key], col=0, row=0, short="HP")
        spin_cell(talent_card, specs[atk_key], col=1, row=0, short="ATK")
        spin_cell(talent_card, specs[heal_key], col=2, row=0, short="HEAL")

    def _build_equipment_editor(self, category: str, tier: str) -> None:
        grouped = self.doc if isinstance(self.doc, dict) else {}
        entry = gamedata.equipment(category, tier)
        card = self._editor_card("Equipment")
        card.columnconfigure(1, weight=1)
        title = str(entry.get("name")) if entry else "(name not in equipment.json)"
        ttk.Label(card, text=title, font=heading(11), wraplength=260).grid(
            row=0, column=0, columnspan=2, sticky="w"
        )
        rarity = entry.get("rarity") if entry else None
        if rarity:
            ttk.Label(card, text=f"Rarity {rarity}", style=MUTED).grid(
                row=1, column=0, columnspan=2, sticky="w", pady=(0, 6)
            )
        ttk.Label(card, text="Category", style=MUTED).grid(
            row=2, column=0, sticky="w", pady=3, padx=(0, 10)
        )
        ttk.Label(card, text=category).grid(row=2, column=1, sticky="w", pady=3)
        ttk.Label(card, text="Tier", style=MUTED).grid(
            row=3, column=0, sticky="w", pady=3, padx=(0, 10)
        )
        tier_var = tk.StringVar(value=tier)
        ttk.Entry(card, textvariable=tier_var, width=14).grid(
            row=3, column=1, sticky="ew", pady=3
        )
        self._field_vars["tier"] = tier_var
        ttk.Label(card, text="Quantity", style=MUTED).grid(
            row=4, column=0, sticky="w", pady=3, padx=(0, 10)
        )
        qty_var = tk.StringVar(value=str(grouped.get(category, {}).get(tier, "")))
        ttk.Spinbox(card, from_=0, to=9999999, textvariable=qty_var, width=14).grid(
            row=4, column=1, sticky="ew", pady=3
        )
        self._field_vars["value"] = qty_var

    def _build_entry_editor(self, key: str) -> None:
        entries = self.doc if isinstance(self.doc, dict) else {}
        label = (
            "Item / equipment" if self.kind == scanner_files.COUNTS_RAW else "Item ID"
        )
        entry = (
            gamedata.item(key) if self.kind == scanner_files.ITEMS_PROCESSED else None
        )
        card = self._editor_card(label)
        card.columnconfigure(1, weight=1)
        row = 0
        if entry is not None:
            ttk.Label(
                card, text=str(entry.get("name")), font=heading(11), wraplength=260
            ).grid(row=row, column=0, columnspan=2, sticky="w")
            row += 1
            ttk.Label(
                card, text=f"Rarity {entry.get('rarity', '?')}", style=MUTED
            ).grid(row=row, column=0, columnspan=2, sticky="w", pady=(0, 6))
            row += 1
        ttk.Label(card, text=label, style=MUTED).grid(
            row=row, column=0, sticky="w", pady=3, padx=(0, 10)
        )
        key_var = tk.StringVar(value=key)
        ttk.Entry(card, textvariable=key_var).grid(
            row=row, column=1, sticky="ew", pady=3
        )
        self._field_vars["key"] = key_var
        row += 1
        ttk.Label(card, text="Quantity", style=MUTED).grid(
            row=row, column=0, sticky="w", pady=3, padx=(0, 10)
        )
        qty_var = tk.StringVar(value=str(entries.get(key, "")))
        ttk.Spinbox(card, from_=0, to=9999999, textvariable=qty_var).grid(
            row=row, column=1, sticky="ew", pady=3
        )
        self._field_vars["value"] = qty_var

    def _build_currency_editor(self, key: str) -> None:
        entries = self.doc if isinstance(self.doc, dict) else {}
        value = entries.get(key)
        info = (
            gamedata.currency(key)
            if self.kind == scanner_files.CURRENCIES_PROCESSED
            else None
        ) or {}
        card = self._editor_card(str(info.get("name") or "Currency balance"))
        card.columnconfigure(1, weight=1)
        row_offset = 0
        if info.get("desc"):
            ttk.Label(
                card,
                text=str(info["desc"]),
                style=MUTED,
                wraplength=260,
                justify="left",
            ).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 8))
            row_offset = 1
        ttk.Label(card, text="Key", style=MUTED).grid(
            row=row_offset, column=0, sticky="w", pady=3, padx=(0, 10)
        )
        ttk.Label(card, text=key).grid(row=row_offset, column=1, sticky="w", pady=3)
        row = row_offset + 1
        if isinstance(value, dict):
            for sub_key, sub_value in value.items():
                ttk.Label(card, text=sub_key, style=MUTED).grid(
                    row=row, column=0, sticky="w", pady=3, padx=(0, 10)
                )
                var = tk.StringVar(value=str(sub_value))
                ttk.Entry(card, textvariable=var).grid(
                    row=row, column=1, sticky="ew", pady=3
                )
                self._field_vars[sub_key] = var
                row += 1
        else:
            ttk.Label(card, text="Value", style=MUTED).grid(
                row=row, column=0, sticky="w", pady=3, padx=(0, 10)
            )
            var = tk.StringVar(value=str(value))
            ttk.Entry(card, textvariable=var).grid(
                row=row, column=1, sticky="ew", pady=3
            )
            self._field_vars["value"] = var
            row += 1
        ttk.Label(card, text="Stored as scanned (commas kept).", style=MUTED).grid(
            row=row, column=0, columnspan=2, sticky="w", pady=(6, 0)
        )

    # ------------------------------------------------------------------
    # Applying edits
    # ------------------------------------------------------------------
    def _read_int(
        self, key: str, label: str, minimum: int = 0, maximum: int | None = None
    ) -> int:
        raw = self._field_vars[key].get().strip()
        try:
            value = int(raw)
        except ValueError:
            raise ValueError(f"{label} must be a whole number.") from None
        if value < minimum or (maximum is not None and value > maximum):
            span = (
                f"{minimum}-{maximum}" if maximum is not None else f"at least {minimum}"
            )
            raise ValueError(f"{label} must be {span}.")
        return value

    def _report_error(self, message: str) -> None:
        show_error(self, "Invalid value", message)

    def _apply_student(self, index: int) -> None:
        name = self._name_var.get().strip() if self._name_var else ""
        if not name:
            self._report_error("The student name cannot be empty.")
            return
        fields = student_fields(self.kind)
        try:
            values = {
                field.key: self._coerce(
                    field,
                    self._read_int(
                        field.key, field.label, field.minimum, field.maximum
                    ),
                )
                for field in fields
            }
        except ValueError as exc:
            self._report_error(str(exc))
            return
        student_id = self._id_var.get().strip() if self._id_var is not None else None
        apply_student_to_document(self.doc, index, name, values, student_id)
        self._mark_dirty()

        if self._needs_review and isinstance(self.doc, dict):
            # Keep the user moving straight to the next flagged student.
            self._render()
            if self._card_specs:
                next_iid = self._card_specs[0].key
                self._cards.reveal(next_iid)
                self._cards.select(next_iid)
                self._select_card(next_iid)
            return

        self._render(select=("student", index))

    @staticmethod
    def _coerce(field: Field, value: int) -> object:
        return value if field.store == "int" else str(value)

    def _remove_student(self, index: int) -> None:
        characters = (
            self.doc.get("characters", []) if isinstance(self.doc, dict) else []
        )
        if not (0 <= index < len(characters)):
            return
        name = characters[index].get("name", "")
        if not confirm(
            self,
            "Remove student",
            f"Remove {name or 'this student'} from the data?",
            yes="Remove",
        ):
            return
        del characters[index]
        self._mark_dirty()
        self._render()

    def add_student(self) -> None:
        if self.kind not in STUDENT_KINDS or self.doc is None:
            return
        characters = self.doc.setdefault("characters", [])
        existing_ids = {
            str(row.get("id", "")) for row in characters if isinstance(row, dict)
        }
        if gamedata.students():
            picker = StudentPickerDialog(
                self, existing_ids=existing_ids, images=self._images
            )
            if picker.result is not None:
                entry = picker.result
                name = str(entry.get("name", ""))
                student_id = str(entry.get("id", ""))
                stats = self._new_student_stats()
                base_star = entry.get("StarGrade")
                if isinstance(base_star, int) and 1 <= base_star <= 5:
                    stats["star"] = base_star
                characters.append(new_student(name, student_id, stats))
                self._mark_dirty()
                self._render(select=("student", len(characters) - 1))
                return
            if not picker.custom:
                return
        characters.append(new_student("New student", "", self._new_student_stats()))
        self._mark_dirty()
        self._render(select=("student", len(characters) - 1))

    def _new_student_stats(self) -> dict:
        if self.kind == scanner_files.STUDENTS_PROCESSED:
            return dict(normalize_stats({}))
        return {field.key: max(field.minimum, 0) for field in RAW_STUDENT_FIELDS}

    def add_entry(self) -> None:
        if self.doc is None:
            return
        if self.kind in STUDENT_KINDS:
            self.add_student()
        elif self.kind in (scanner_files.ITEMS_PROCESSED, scanner_files.COUNTS_RAW):
            self._add_item_entry()
        elif self.kind in (
            scanner_files.CURRENCIES_PROCESSED,
            scanner_files.CURRENCIES_RAW,
        ):
            self._add_currency_entry()
        elif self.kind == scanner_files.EQUIPMENT_PROCESSED:
            self._add_equipment_entry()

    def _add_item_entry(self) -> None:
        final = self.kind == scanner_files.ITEMS_PROCESSED
        rows: list[dict] = []
        for entry in sorted(
            gamedata.items(), key=lambda e: str(e.get("name", "")).casefold()
        ):
            name = str(entry.get("name") or "").strip()
            item_id = str(entry.get("id") or "").strip()
            if not name or not item_id:
                continue
            key = item_id if final else name
            rarity = str(entry.get("rarity") or "")
            status = "added" if key in self.doc else ""
            rows.append(
                {
                    "key": key,
                    "name": name,
                    "columns": (item_id, rarity, status),
                    "search": f"{name} {item_id} {rarity}",
                    "asset": icons.item_asset(entry.get("icon")),
                    "fit": icons.FIT_CONTAIN,
                }
            )
        if rows:
            picker = CatalogPickerDialog(
                self,
                title="Add item",
                rows=rows,
                extra_columns=(
                    ("id", "ID", 70),
                    ("rarity", "Rarity", 64),
                    ("status", "", 68),
                ),
                value_label="Quantity",
                value_kind="int",
                default_value="0",
                images=self._images,
            )
            if picker.result is not None:
                key = picker.result["key"]
                qty = max(0, int(picker.value))
                if key in self.doc and not confirm(
                    self,
                    "Already in list",
                    f"{picker.result['name']} is already in this file. Update quantity to {qty}?",
                    yes="Update",
                    style="primary",
                ):
                    return
                self.doc[key] = qty
                self._mark_dirty()
                self._render(select=("entry", key))
                return
            if not picker.custom:
                return

        label = "Item ID" if final else "Item / equipment name"
        values = self._prompt_fields(
            "Add entry", (("key", label, "", ()), ("value", "Quantity", "0", ()))
        )
        if not values or not values["key"].strip():
            return
        try:
            quantity = int(values["value"])
        except ValueError:
            self._report_error("Quantity must be a whole number.")
            return
        self.doc[values["key"].strip()] = max(0, quantity)
        self._mark_dirty()
        self._render(select=("entry", values["key"].strip()))

    def _add_equipment_entry(self) -> None:
        rows: list[dict] = []
        for entry in gamedata.equipment_list():
            pair = _equipment_cell_key(entry)
            if pair is None:
                continue
            category, tier = pair
            name = str(entry.get("name") or category)
            rarity = str(entry.get("rarity") or "")
            existing = isinstance(self.doc.get(category), dict) and (
                tier in self.doc[category]
            )
            rows.append(
                {
                    "category": category,
                    "tier": tier,
                    "name": name,
                    "columns": (
                        catalog.equipment_category_label(category),
                        f"T{tier}",
                        rarity,
                        "added" if existing else "",
                    ),
                    "search": f"{name} {category} T{tier} {rarity}",
                    "asset": icons.equipment_asset(entry.get("icon")),
                    "fit": icons.FIT_CONTAIN,
                }
            )
        rows.sort(
            key=lambda r: (
                r["columns"][0].casefold(),
                int(r["tier"]) if r["tier"].isdecimal() else 999,
            )
        )
        if rows:
            picker = CatalogPickerDialog(
                self,
                title="Add equipment",
                rows=rows,
                extra_columns=(
                    ("category", "Type", 120),
                    ("tier", "Tier", 52),
                    ("rarity", "Rarity", 60),
                    ("status", "", 62),
                ),
                value_label="Quantity",
                value_kind="int",
                default_value="0",
                images=self._images,
            )
            if picker.result is not None:
                category = picker.result["category"]
                tier = picker.result["tier"]
                qty = max(0, int(picker.value))
                already = isinstance(self.doc.get(category), dict) and (
                    tier in self.doc[category]
                )
                if already and not confirm(
                    self,
                    "Already in list",
                    f"{picker.result['name']} (Tier {tier}) is already in this file. Update quantity to {qty}?",
                    yes="Update",
                    style="primary",
                ):
                    return
                self.doc.setdefault(category, {})[tier] = qty
                self._mark_dirty()
                self._render(select=("equipment", category, tier))
                return
            if not picker.custom:
                return

        categories = tuple(sorted(self.doc.keys()))
        values = self._prompt_fields(
            "Add equipment tier",
            (
                (
                    "category",
                    "Category",
                    categories[0] if categories else "",
                    categories,
                ),
                ("tier", "Tier", "", ()),
                ("value", "Quantity", "0", ()),
            ),
        )
        if not values or not values["category"].strip() or not values["tier"].strip():
            return
        try:
            quantity = max(0, int(values["value"]))
        except ValueError:
            self._report_error("Quantity must be a whole number.")
            return
        category = values["category"].strip()
        tier = values["tier"].strip()
        self.doc.setdefault(category, {})[tier] = quantity
        self._mark_dirty()
        self._render(select=("equipment", category, tier))

    def _add_currency_entry(self) -> None:
        final = self.kind == scanner_files.CURRENCIES_PROCESSED
        rows: list[dict] = []
        for entry in sorted(
            gamedata.currencies(), key=lambda e: str(e.get("name", "")).casefold()
        ):
            name = str(entry.get("name") or "").strip()
            cid = str(entry.get("id") or "").strip()
            if not name or not cid:
                continue
            key = cid if final else name
            rows.append(
                {
                    "key": key,
                    "name": name,
                    "columns": (cid, "added" if key in self.doc else ""),
                    "search": f"{name} {cid}",
                    "asset": icons.item_asset(entry.get("icon")),
                    "fit": icons.FIT_CONTAIN,
                }
            )
        if rows:
            picker = CatalogPickerDialog(
                self,
                title="Add currency",
                rows=rows,
                extra_columns=(("id", "ID", 70), ("status", "", 68)),
                value_label="Balance (or cur/max for AP)",
                value_kind="text",
                default_value="0",
                images=self._images,
            )
            if picker.result is not None:
                key = picker.result["key"]
                amount = picker.value.strip()
                if key in self.doc and not confirm(
                    self,
                    "Already in list",
                    f"{picker.result['name']} is already in this file. Update balance?",
                    yes="Update",
                    style="primary",
                ):
                    return
                is_ap = key == "5" if final else key.casefold() == "ap"
                if is_ap and "/" in amount:
                    remaining, maximum = (part.strip() for part in amount.split("/", 1))
                    if not remaining or not maximum:
                        self._report_error(
                            "AP requires both current and maximum balances."
                        )
                        return
                    self.doc[key] = {"Remaining": remaining, "Max": maximum}
                else:
                    self.doc[key] = amount
                self._mark_dirty()
                self._render(select=("currency", key))
                return
            if not picker.custom:
                return

        values = self._prompt_fields(
            "Add currency balance",
            (
                ("key", "Currency ID" if final else "Currency name", "", ()),
                ("value", "Balance (or current/max for AP)", "0", ()),
            ),
        )
        if not values or not values["key"].strip():
            return
        key = values["key"].strip()
        if final and not key.isdecimal():
            self._report_error("Currency ID must be a number.")
            return
        if key in self.doc:
            self._report_error(f"Currency {key} already exists.")
            return
        amount = values["value"].strip()
        if not amount:
            self._report_error("Balance cannot be blank.")
            return
        is_ap = key == "5" if final else key.casefold() == "ap"
        if is_ap and "/" in amount:
            remaining, maximum = (part.strip() for part in amount.split("/", 1))
            if not remaining or not maximum:
                self._report_error("AP requires both current and maximum balances.")
                return
            self.doc[key] = {"Remaining": remaining, "Max": maximum}
        else:
            self.doc[key] = amount
        self._mark_dirty()
        self._render(select=("currency", key))

    def _prompt_fields(self, title: str, specs: tuple) -> dict[str, str] | None:
        dialog = ttk.Toplevel(title=title, master=self, transient=self)
        body = ttk.Frame(dialog, padding=(16, 12))
        body.pack(fill="both", expand=True)
        variables: dict[str, tk.StringVar] = {}
        for row, (key, label, initial, choices) in enumerate(specs):
            ttk.Label(body, text=label).grid(
                row=row, column=0, sticky="w", padx=(0, 10), pady=3
            )
            var = tk.StringVar(value=initial)
            variables[key] = var
            if choices:
                ttk.Combobox(
                    body, textvariable=var, values=list(choices), width=28
                ).grid(row=row, column=1, sticky="ew", pady=3)
            else:
                ttk.Entry(body, textvariable=var, width=30).grid(
                    row=row, column=1, sticky="ew", pady=3
                )
        body.columnconfigure(1, weight=1)
        result: dict[str, str] = {}

        def accept() -> None:
            result.update({key: var.get() for key, var in variables.items()})
            dialog.destroy()

        actions = ttk.Frame(body)
        actions.grid(row=len(specs), column=0, columnspan=2, sticky="e", pady=(12, 0))
        button(actions, "Add", "plus-lg", style="primary", command=accept).pack(
            side="right"
        )
        button(actions, "Cancel", "x-lg", command=dialog.destroy).pack(
            side="right", padx=(0, 6)
        )
        dialog.bind("<Return>", lambda _e: accept())
        dialog.bind("<Escape>", local_hotkey(dialog.destroy))
        dialog.update_idletasks()
        center_on_parent(dialog, self)
        dialog.grab_set()
        dialog.wait_window()
        return result or None

    def _refresh_catalog_row(self, iid: str, **changes) -> bool:
        for index, entry in enumerate(self._entries):
            if getattr(entry, "iid", None) != iid:
                continue
            self._entries[index] = replace(entry, **changes)
            self._spec_cache.pop(iid, None)
            self._apply_view(reset=False)
            if self._selected_iid == iid:
                self._cards.reveal(iid)
                self._update_preview(iid)
            self._retain_images()
            return True
        return False

    def _apply_equipment(self, category: str, tier: str) -> None:
        grouped = self.doc if isinstance(self.doc, dict) else {}
        tiers = grouped.get(category)
        if not isinstance(tiers, dict):
            return
        new_tier = self._field_vars["tier"].get().strip()
        if not new_tier:
            self._report_error("The tier cannot be empty.")
            return
        try:
            quantity = self._read_int("value", "Quantity", 0)
        except ValueError as exc:
            self._report_error(str(exc))
            return
        if new_tier != tier:
            tiers.pop(tier, None)
        tiers[new_tier] = quantity
        self._mark_dirty()
        if new_tier == tier:
            total = sum(
                value
                for values in grouped.values()
                if isinstance(values, dict)
                for value in values.values()
                if isinstance(value, int)
            )
            self._import_summary = f"{len(grouped)} categories · {total:,} units"
            self._update_info()
            if self._refresh_catalog_row(f"e{category}|{tier}", quantity=quantity):
                return
        self._render(select=("equipment", category, new_tier))

    def _remove_equipment(self, category: str, tier: str) -> None:
        grouped = self.doc if isinstance(self.doc, dict) else {}
        tiers = grouped.get(category)
        if isinstance(tiers, dict) and tier in tiers:
            if not confirm(
                self, "Remove tier", f"Remove {category} tier {tier}?", yes="Remove"
            ):
                return
            del tiers[tier]
            self._mark_dirty()
            self._render()

    def _apply_entry(self, key: str) -> None:
        entries = self.doc if isinstance(self.doc, dict) else {}
        new_key = self._field_vars["key"].get().strip()
        if not new_key:
            self._report_error("The key cannot be empty.")
            return
        try:
            quantity = self._read_int("value", "Quantity", 0)
        except ValueError as exc:
            self._report_error(str(exc))
            return
        if new_key != key:
            entries.pop(key, None)
        entries[new_key] = quantity
        self._mark_dirty()
        if new_key == key:
            total = sum(value for value in entries.values() if isinstance(value, int))
            self._import_summary = f"{len(entries)} entries · {total:,} units"
            self._update_info()
            iid = next(
                (
                    iid
                    for iid, payload in self._payloads.items()
                    if payload == ("entry", key)
                ),
                None,
            )
            if iid is not None and self._refresh_catalog_row(iid, quantity=quantity):
                return
        self._render(select=("entry", new_key))

    def _remove_entry(self, key: str) -> None:
        entries = self.doc if isinstance(self.doc, dict) else {}
        if key in entries:
            if not confirm(self, "Remove entry", f"Remove {key}?", yes="Remove"):
                return
            del entries[key]
            self._mark_dirty()
            self._render()

    def _apply_currency(self, key: str) -> None:
        entries = self.doc if isinstance(self.doc, dict) else {}
        value = entries.get(key)
        if isinstance(value, dict):
            for sub_key in value:
                if sub_key in self._field_vars:
                    value[sub_key] = self._field_vars[sub_key].get().strip()
        elif "value" in self._field_vars:
            entries[key] = self._field_vars["value"].get().strip()
        self._mark_dirty()
        if self._refresh_catalog_row(f"cur{key}", value=entries.get(key)):
            return
        self._render(select=("currency", key))

    # ------------------------------------------------------------------
    # Entry JSON (readable object for every kind: student, eq, item, cur)
    # ------------------------------------------------------------------
    def _selected_entry_value(self) -> tuple[object | None, object]:
        stored = self._payloads.get(self._selected_iid) if self._selected_iid else None
        if stored is None or self.doc is None:
            return None, None
        kind = stored[0]
        if kind == "student" and isinstance(self.doc, dict):
            characters = self.doc.get("characters", [])
            idx = stored[1]
            if 0 <= idx < len(characters):
                return stored, characters[idx]
        elif kind == "equipment" and isinstance(self.doc, dict):
            category, tier = stored[1], stored[2]
            tiers = self.doc.get(category)
            value = tiers.get(tier) if isinstance(tiers, dict) else None
            return stored, value
        elif kind in ("entry", "currency") and isinstance(self.doc, dict):
            return stored, self.doc.get(stored[1])
        return None, None

    @staticmethod
    def _entry_json_payload(stored: tuple, raw_value: object) -> object:
        kind = stored[0]
        if kind == "equipment":
            return {
                "category": stored[1],
                "tier": stored[2],
                "quantity": raw_value,
            }
        if kind == "entry":
            return {
                "key": stored[1],
                "quantity": raw_value,
            }
        if kind == "currency":
            return {
                "key": stored[1],
                "value": raw_value,
            }
        return raw_value

    def _refresh_entry_raw(self) -> None:
        widget = self._entry_raw.text
        widget.delete("1.0", "end")
        stored, value = self._selected_entry_value()
        if stored is None:
            return
        display = self._entry_json_payload(stored, value)
        widget.insert("1.0", json.dumps(display, indent=4, ensure_ascii=False))
        widget.tag_remove("raw_error", "1.0", "end")

    def _reset_entry_raw(self) -> None:
        stored = self._payloads.get(self._selected_iid) if self._selected_iid else None
        if stored is None:
            return
        found, saved = self._saved_entry_for(stored)
        if not found:
            self._refresh_entry_raw()
            return
        self._restore_stored_value(stored, saved)
        self._refresh_entry_raw()
        self._on_log("Data tab: reset entry to last saved value.", "dim")

    def _format_entry_raw(self) -> None:
        widget = self._entry_raw.text
        text = widget.get("1.0", "end-1c")
        if not text.strip():
            return
        try:
            parsed = json.loads(text)
        except ValueError as exc:
            self._report_error(f"Not valid JSON: {exc}")
            self._highlight_error(widget, exc)
            return
        widget.delete("1.0", "end")
        widget.insert("1.0", json.dumps(parsed, indent=4, ensure_ascii=False))
        widget.tag_remove("raw_error", "1.0", "end")

    def _apply_entry_raw(self) -> None:
        stored, _current = self._selected_entry_value()
        if stored is None:
            return
        widget = self._entry_raw.text
        try:
            parsed = json.loads(widget.get("1.0", "end-1c"))
        except ValueError as exc:
            self._report_error(f"Not valid JSON: {exc}")
            self._highlight_error(widget, exc)
            return
        if not isinstance(parsed, dict):
            self._report_error("Entry JSON must be a JSON object ({ ... }).")
            return

        kind = stored[0]
        target: tuple = stored
        if kind == "student":
            self.doc["characters"][stored[1]] = parsed
        elif kind == "equipment":
            for req in ("category", "tier", "quantity"):
                if req not in parsed:
                    self._report_error(f'Equipment JSON must include "{req}".')
                    return
            new_cat = str(parsed["category"]).strip()
            new_tier = str(parsed["tier"]).strip()
            if not new_cat or not new_tier:
                self._report_error("Category and tier cannot be empty.")
                return
            qty = parsed["quantity"]
            if not isinstance(qty, int) or isinstance(qty, bool) or qty < 0:
                self._report_error("Quantity must be a whole number ≥ 0.")
                return
            old_cat, old_tier = stored[1], stored[2]
            if (new_cat, new_tier) != (old_cat, old_tier):
                old_tiers = self.doc.get(old_cat)
                if isinstance(old_tiers, dict):
                    old_tiers.pop(old_tier, None)
                    if not old_tiers:
                        self.doc.pop(old_cat, None)
            self.doc.setdefault(new_cat, {})[new_tier] = qty
            target = ("equipment", new_cat, new_tier)
        elif kind == "entry":
            for req in ("key", "quantity"):
                if req not in parsed:
                    self._report_error(f'Item JSON must include "{req}".')
                    return
            new_key = str(parsed["key"]).strip()
            if not new_key:
                self._report_error("Key cannot be empty.")
                return
            qty = parsed["quantity"]
            if not isinstance(qty, int) or isinstance(qty, bool) or qty < 0:
                self._report_error("Quantity must be a whole number ≥ 0.")
                return
            old_key = stored[1]
            if new_key != old_key:
                self.doc.pop(old_key, None)
            self.doc[new_key] = qty
            target = ("entry", new_key)
        else:  # currency
            for req in ("key", "value"):
                if req not in parsed:
                    self._report_error(f'Currency JSON must include "{req}".')
                    return
            new_key = str(parsed["key"]).strip()
            if not new_key:
                self._report_error("Key cannot be empty.")
                return
            old_key = stored[1]
            if new_key != old_key:
                self.doc.pop(old_key, None)
            self.doc[new_key] = parsed["value"]
            target = ("currency", new_key)

        widget.tag_remove("raw_error", "1.0", "end")
        self._mark_dirty()
        self._render(select=target)
        self._on_log("Data tab: applied entry JSON edit.", "info")

    # ------------------------------------------------------------------
    # Full JSON (whole file)
    # ------------------------------------------------------------------
    def _raw_text(self) -> str:
        return json.dumps(self.doc, indent=4, ensure_ascii=False)

    def _refresh_raw(self) -> None:
        widget = self._raw.text
        widget.delete("1.0", "end")
        if self.doc is not None:
            widget.insert("1.0", self._raw_text())
        widget.tag_remove("raw_error", "1.0", "end")

    def _reset_full_raw(self) -> None:
        if self._saved_doc is None:
            self._refresh_raw()
            return
        if self.dirty and not confirm(
            self,
            "Reset to saved",
            "Discard all unsaved edits and restore the last saved version from disk?",
            yes="Reset",
        ):
            return
        self.doc = copy.deepcopy(self._saved_doc)
        self._kind_for_document()
        self._set_dirty(False)
        self._render()
        self._refresh_raw()
        self._on_log("Data tab: reset file to last saved value.", "dim")

    def _apply_raw(self) -> None:
        widget = self._raw.text
        try:
            parsed = json.loads(widget.get("1.0", "end-1c"))
        except ValueError as exc:
            self._report_error(f"Not valid JSON: {exc}")
            self._highlight_error(widget, exc)
            return
        if not isinstance(parsed, (dict, list)):
            self._report_error("The JSON root must be an object or an array.")
            return
        widget.tag_remove("raw_error", "1.0", "end")
        self.doc = parsed
        self._kind_for_document()
        self._mark_dirty()
        self._render()
        self._on_log("Data tab: applied full JSON edit.", "info")

    def _format_raw(self) -> None:
        widget = self._raw.text
        text = widget.get("1.0", "end-1c")
        try:
            parsed = json.loads(text) if text.strip() else self.doc
        except ValueError as exc:
            self._report_error(f"Not valid JSON: {exc}")
            self._highlight_error(widget, exc)
            return
        widget.delete("1.0", "end")
        widget.insert("1.0", json.dumps(parsed, indent=4, ensure_ascii=False))
        widget.tag_remove("raw_error", "1.0", "end")

    @staticmethod
    def _highlight_error(widget: tk.Text, exc: ValueError) -> None:
        lineno = getattr(exc, "lineno", None)
        if not lineno:
            return
        widget.tag_remove("raw_error", "1.0", "end")
        start = f"{lineno}.0"
        widget.tag_add("raw_error", start, f"{lineno}.end+1c")
        widget.see(start)

    def _kind_for_document(self) -> None:
        doc = self.doc
        if self.kind in STUDENT_KINDS:
            if not (isinstance(doc, dict) and isinstance(doc.get("characters"), list)):
                self.kind = scanner_files.GENERIC
        elif (
            self.kind
            in (scanner_files.CURRENCIES_RAW, scanner_files.CURRENCIES_PROCESSED)
            or self.kind
            in (
                scanner_files.ITEMS_PROCESSED,
                scanner_files.COUNTS_RAW,
                scanner_files.EQUIPMENT_PROCESSED,
            )
        ) and not isinstance(doc, dict):
            self.kind = scanner_files.GENERIC

    # ------------------------------------------------------------------
    # Saving
    # ------------------------------------------------------------------
    def save(self) -> bool:
        if self.doc is None or self.path is None:
            return False
        target = self.path
        if self._changed_externally(target) and not confirm(
            self,
            "File changed on disk",
            f"{target.name} has changed since it was loaded. Overwrite it with the data shown here?",
            yes="Overwrite",
        ):
            return False
        return self._write(target)

    def save_as(self) -> bool:
        if self.doc is None:
            return False
        chosen = filedialog.asksaveasfilename(
            parent=self,
            title="Save data as",
            initialdir=str(self.path.parent if self.path else Path_Config.OUTPUT_DIR),
            initialfile=self.path.name if self.path else "scanned_data.json",
            defaultextension=".json",
            filetypes=list(JSON_FILETYPES),
        )
        if not chosen:
            return False
        target = Path(chosen)
        if self._changed_externally(target) and not confirm(
            self,
            "Overwrite file",
            f"{target.name} already exists. Overwrite it?",
            yes="Overwrite",
        ):
            return False
        return self._write(target)

    def _write(self, target: Path) -> bool:
        try:
            write_document(target, self.doc)
        except (OSError, PermissionError) as exc:
            show_error(self, "Could not save", f"Writing {target} failed: {exc}")
            self._on_log(f"Data tab: could not write {target}: {exc}", "error")
            return False
        self.path = target
        self._saved_doc = copy.deepcopy(self.doc)
        self.spec = scanner_files.identify(target)
        try:
            self._loaded_mtime = target.stat().st_mtime
        except OSError:
            self._loaded_mtime = None
        self._sync_raw_mode_for_spec()
        self._set_dirty(False)
        self._update_info()
        self._sync_file_choice()
        self._sync_buttons()
        self._on_log(f"Data tab: saved {relative(target)}", "ok")
        if self._view_mode == "json":
            self._refresh_raw()
        return True

    def reload(self) -> bool:
        if self.path is None:
            return False
        if not self._may_replace("reloading"):
            return False
        self.load_path(self.path)
        return True

    def _changed_externally(self, target: Path) -> bool:
        if self._loaded_mtime is None or not target.is_file():
            return False
        try:
            return target.stat().st_mtime > self._loaded_mtime + 1e-6
        except OSError:
            return False

    def reprocess(self) -> bool:
        raw_spec = self._source_raw_spec()
        if raw_spec is None:
            return False
        if not raw_spec.path.is_file():
            show_error(self, "Missing raw file", f"{raw_spec.display} does not exist.")
            return False
        if self.dirty and not self._may_replace(f"rebuilding from {raw_spec.display}"):
            return False

        self._reprocess_button.configure(state="disabled")
        self._set_info(f"Rebuilding from {raw_spec.display}…")
        self._on_log(f"Data tab: running {raw_spec.label} processors…", "cmd")

        def work() -> None:
            try:
                outputs = scanner_files.reprocess(raw_spec)
                error = None
            except Exception as exc:  # noqa: BLE001
                outputs, error = [], exc
            self._on_post(lambda: self._finish_reprocess(raw_spec, outputs, error))

        threading.Thread(target=work, daemon=True).start()
        return True

    def _finish_reprocess(
        self, spec: ScanFile, outputs: list[Path], error: Exception | None
    ) -> None:
        self._sync_buttons()
        if error is not None:
            self._update_info()
            self._on_log(f"Data tab: rebuild failed: {error}", "error")
            show_error(self, "Rebuild failed", str(error))
            return
        names = ", ".join(relative(path) for path in outputs) or "nothing"
        self._on_log(f"Data tab: rebuilt {spec.label} → {names}", "ok")
        if self.path is not None and self.path in outputs:
            self.load_path(self.path)
            return
        final = (
            scanner_files.SCAN_FILES_BY_KEY.get(spec.processed_key)
            if spec.processed_key
            else None
        )
        if final is not None and final.path.is_file():
            self.load_path(final.path)
        elif outputs:
            self.load_path(outputs[0])

    # ------------------------------------------------------------------
    # Hooks used by the app
    # ------------------------------------------------------------------
    def active_path(self) -> Path | None:
        return self.path

    def has_unsaved_edits(self) -> bool:
        return self.dirty

    def prompt_save_before(self, action: str) -> bool:
        if not self.dirty:
            return True
        answer = ask_save_discard_cancel(
            self,
            "Unsaved data changes",
            f"The Data tab has unsaved edits to {self.path.name if self.path else 'the loaded data'}. "
            f"Save them before {action}?",
            save="Save and continue",
            discard="Continue without saving",
        )
        if answer == "save":
            return self.save()
        return answer == "discard"

    def on_scan_completed(self, started_at: float) -> None:
        outputs = scanner_files.modified_since(started_at - 1.0)
        if not outputs:
            self._on_log(
                "Data tab: the scan did not update any known output file.", "warn"
            )
            return
        listed = ", ".join(spec.display for spec in outputs)
        self._on_log(f"Scan output: {listed}", "ok")
        primary = (
            next(
                (s for s in outputs if s.kind == scanner_files.STUDENTS_PROCESSED), None
            )
            or next(
                (s for s in outputs if s.kind == scanner_files.EQUIPMENT_PROCESSED),
                None,
            )
            or next(
                (s for s in outputs if s.kind == scanner_files.ITEMS_PROCESSED), None
            )
            or outputs[0]
        )
        if self.dirty and not self._may_replace("loading the new scan output"):
            self._on_log(
                f"Data tab: kept your unsaved edits; {primary.display} is ready when you reload.",
                "warn",
            )
            return
        self.load_path(primary.path)

    def reveal_active(self) -> None:
        if self.path is None:
            return
        if error := folders.reveal(self.path):
            self._on_log(error, "error")

    def preferences(self) -> dict[str, object]:
        prefs: dict[str, object] = {
            "data_view_mode": self._last_browse_mode,
            "data_hide_empty": bool(self._cards_hide_empty.get()),
        }
        if self._panes.winfo_width() > 500 and len(self._panes.panes()) == 2:
            prefs["data_inspector_width"] = max(
                INSPECTOR_MIN_WIDTH,
                min(
                    INSPECTOR_MAX_WIDTH,
                    self._panes.winfo_width() - self._panes.sashpos(0),
                ),
            )
        elif self._preferred_inspector_w is not None:
            prefs["data_inspector_width"] = self._preferred_inspector_w
        return prefs

    def apply_preferences(self, saved: dict) -> None:
        if isinstance(saved.get("data_inspector_width"), int):
            self._preferred_inspector_w = saved["data_inspector_width"]
        hide_empty = saved.get("data_hide_empty")
        if isinstance(hide_empty, bool):
            self._cards_hide_empty.set(hide_empty)
        mode = saved.get("data_view_mode")
        if mode in ("cards", "list"):
            self._last_browse_mode = mode
            self._set_view_mode(mode)
