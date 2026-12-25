"""Saving, reloading and reprocessing the open file."""

from __future__ import annotations

import copy
import threading
from pathlib import Path
from tkinter import filedialog

from gui import scanner_files
from gui.metadata import relative
from gui.registry import JSON_FILETYPES
from gui.scanner_files import ScanFile
from gui.services.document import (
    write_document,
)
from gui.ui import (
    ask_save_discard_cancel,
    confirm,
    show_error,
)
from src.core.paths import Path_Config


class FilesMixin:
    """Saving, reloading and reprocessing the open file. Mixed into DataPage."""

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
