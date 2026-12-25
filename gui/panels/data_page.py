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
from pathlib import Path
from tkinter import filedialog

import ttkbootstrap as ttk
from ttkbootstrap.widgets.scrolled import ScrolledFrame, ScrolledText

from gui import folders, gamedata, scanner_files
from gui.components.card import CardSpec
from gui.components.card_grid import CardGrid
from gui.components.catalog_card import currency_spec, equipment_spec, item_spec
from gui.components.filter_bar import FilterBar
from gui.components.image_view import ImageView
from gui.components.list_view import ListView
from gui.components.student_card import StudentCard
from gui.metadata import relative
from gui.panels.data.common import (
    _PROCESSED_TABS,
    _RAW_TABS,
    _TAB_RAW,
    GENERIC_NODE_LIMIT,
    INSPECTOR_MAX_WIDTH,
    INSPECTOR_MIN_WIDTH,
    INSPECTOR_SHARE,
    PREVIEW_SIZE,
    _elide_middle,
)
from gui.panels.data.editors import EditorsMixin
from gui.panels.data.entries import EntriesMixin
from gui.panels.data.files import FilesMixin
from gui.panels.data.pickers import StudentPickerDialog
from gui.panels.data.raw_json import RawJsonMixin
from gui.registry import JSON_FILETYPES
from gui.scanner_files import ScanFile
from gui.services import catalog
from gui.services.document import (
    STUDENT_KINDS,
)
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
    heading,
)
from src.core.config import AppSettings, Config
from src.core.paths import Path_Config


class DataPage(EditorsMixin, EntriesMixin, RawJsonMixin, FilesMixin, ttk.Frame):
    """Load, inspect, correct and save the scanner's JSON output."""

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
