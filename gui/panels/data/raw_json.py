"""Full-file JSON view."""

from __future__ import annotations

import copy
import json
import tkinter as tk

from gui import scanner_files
from gui.services.document import (
    STUDENT_KINDS,
)
from gui.ui import (
    confirm,
)


class RawJsonMixin:
    """Full-file JSON view. Mixed into DataPage."""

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
