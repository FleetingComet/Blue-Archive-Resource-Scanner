"""Inspector editors: build, apply, revert, remove."""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable

import ttkbootstrap as ttk

from gui import gamedata, scanner_files
from gui.panels.data.common import _TAB_RAW
from gui.services.document import (
    Field,
    student_fields,
)
from gui.services.student_sort import (
    get_stat,
)
from gui.ui import (
    MUTED,
    button,
    heading,
)


class EditorsMixin:
    """Inspector editors: build, apply, revert, remove. Mixed into DataPage."""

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
