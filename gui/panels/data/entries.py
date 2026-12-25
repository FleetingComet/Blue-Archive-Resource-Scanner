"""Adding, applying and removing entries; per-entry JSON."""

from __future__ import annotations

import json
import tkinter as tk
from dataclasses import replace

import ttkbootstrap as ttk

from gui import gamedata, icons, scanner_files
from gui.panels.data.common import _equipment_cell_key
from gui.panels.data.pickers import CatalogPickerDialog, StudentPickerDialog
from gui.services import catalog
from gui.services.document import (
    RAW_STUDENT_FIELDS,
    STUDENT_KINDS,
    Field,
    new_student,
    student_fields,
)
from gui.services.document import apply_student as apply_student_to_document
from gui.ui import (
    button,
    center_on_parent,
    confirm,
    local_hotkey,
    show_error,
)
from src.utils.data.stat_normalization import normalize_stats


class EntriesMixin:
    """Adding, applying and removing entries; per-entry JSON. Mixed into DataPage."""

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
