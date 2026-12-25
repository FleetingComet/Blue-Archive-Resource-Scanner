"""Ctrl+P: type a few letters, press Enter, and the action runs."""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable

import ttkbootstrap as ttk

from gui.ui import center_on_parent

Command = tuple[str, Callable[[], object]]


def matches(query: str, label: str) -> bool:
    """Every typed word appears somewhere in the label, in any order."""
    text = label.lower()
    return all(word in text for word in query.lower().split())


def show_palette(parent, commands: list[Command]) -> None:
    window = ttk.Toplevel(title="Commands")
    window.transient(parent)
    window.resizable(False, False)
    query = tk.StringVar()
    entry = ttk.Entry(window, textvariable=query, width=48)
    entry.pack(fill="x", padx=12, pady=(12, 8))
    listbox = tk.Listbox(window, height=10, activestyle="none", borderwidth=0)
    listbox.pack(fill="both", expand=True, padx=12, pady=(0, 12))
    shown: list[Command] = []

    def select(index: int) -> None:
        if shown:
            index %= len(shown)
            listbox.selection_clear(0, "end")
            listbox.selection_set(index)
            listbox.see(index)

    def refresh(*_) -> None:
        shown[:] = [c for c in commands if matches(query.get(), c[0])]
        listbox.delete(0, "end")
        listbox.insert("end", *[label for label, _ in shown])
        select(0)

    def step(delta: int) -> str:
        chosen = listbox.curselection()
        select((chosen[0] if chosen else 0) + delta)
        return "break"

    def run(_event=None) -> str:
        chosen = listbox.curselection()
        if chosen:
            action = shown[chosen[0]][1]
            window.destroy()
            parent.after_idle(action)
        return "break"

    query.trace_add("write", refresh)
    # Bound on the window's widgets and ending in "break", so the main
    # window's bind_all shortcuts (arrows, Esc = stop) do not also fire.
    for widget in (entry, listbox):
        widget.bind("<Up>", lambda _e: step(-1))
        widget.bind("<Down>", lambda _e: step(1))
        widget.bind("<Return>", run)
        widget.bind("<Escape>", lambda _e: window.destroy() or "break")
    listbox.bind("<ButtonRelease-1>", run)
    refresh()
    center_on_parent(window, parent)
    window.grab_set()
    entry.focus_force()
