import subprocess
import sys
from typing import Any

from rich.prompt import Confirm, FloatPrompt, IntPrompt

from src.core.config import AppSettings, TargetPlatform
from src.core.screen_graph import USER_FACING_SCREENS
from src.enums.screen import Screen
from src.utils.cli.cli import ask, ask_for_device, choose, console, header
from src.utils.cli.config_utils import load_screens_from_config
from src.utils.hotkeys import HotkeySettings, normalize_hotkey


def check_dependencies():
    try:
        from rapidocr import RapidOCR  # noqa
        import cv2  # noqa

        console.print("[green]✓ Dependencies OK[/green]")
    except ImportError:
        console.print("[yellow]✗ Missing dependencies (rapidocr, cv2)[/yellow]")
        if Confirm.ask("Install now?"):
            subprocess.run(
                [sys.executable, "-m", "pip", "install", "-r", "requirements.txt"],
                check=True,
            )
        else:
            sys.exit(1)


def _ask_hotkey(prompt: str, default: str) -> str:
    """Ask until the answer parses as a hotkey (see src/utils/hotkeys.py)."""
    while True:
        raw = ask(f"{prompt} (e.g. F2 or Ctrl+P)", default=default)
        hotkey = normalize_hotkey(raw)
        if hotkey is not None:
            return hotkey
        console.print("[red]Not a valid hotkey - try F2, P or Ctrl+P.[/red]")


def run_wizard(
    previous: AppSettings,
) -> tuple[dict[str, Any], list[Screen], HotkeySettings]:
    header("Step 1 - Setup")

    # Desktop mode drives the PC client window via Windows-only APIs, so it is
    # only offered on Windows. Linux/macOS users scan an emulator/device over ADB.
    platform_options = []
    if sys.platform == "win32":
        platform_options.append(
            (
                TargetPlatform.DESKTOP.value,
                "PC client / desktop window (Blue Archive PC app)",
            )
        )
    platform_options.append(
        (
            TargetPlatform.EMULATOR.value,
            "Emulator on this PC  (MuMu Player 12, LDPlayer, BlueStacks …)",
        )
    )
    platform_options.append(
        (
            TargetPlatform.DEVICE.value,
            "Real Android phone / tablet over USB or Wi-Fi",
        )
    )

    default_platform = previous.target_platform
    if default_platform == TargetPlatform.DESKTOP and sys.platform != "win32":
        default_platform = TargetPlatform.EMULATOR

    if sys.platform != "win32":
        console.print(
            "[dim]Desktop (PC client) mode is Windows-only; using ADB here.[/dim]"
        )

    mode = choose(
        "How are you running Blue Archive?",
        platform_options,
        default=default_platform,
    )

    adb_serial = previous.adb_serial
    adb_retries = previous.adb_retries

    if mode in (TargetPlatform.EMULATOR.value, TargetPlatform.DEVICE.value):
        # console.print("[dim]MuMu -> 16384 | LD/BlueStacks -> 5555[/dim]")
        if mode == TargetPlatform.DEVICE.value:
            console.print(
                "[dim]Tip: enable USB debugging, or use wireless ADB "
                "(`adb connect <ip>:5555`) before continuing.[/dim]"
            )
        else:
            console.print("[dim]MuMu -> 16384 | LDPlayer / BlueStacks -> 5555[/dim]")
        adb_serial = ask_for_device(mode=mode, previous=previous.adb_serial or None)
        adb_retries = IntPrompt.ask("ADB Retries", default=previous.adb_retries)

    header("Step 2 - Scan Targets")
    previously_enabled = load_screens_from_config() or USER_FACING_SCREENS
    chosen = [
        s
        for s in USER_FACING_SCREENS
        if Confirm.ask(f"Scan [cyan]{s}[/cyan]?", default=s in previously_enabled)
    ]
    if not chosen:
        chosen = [Screen.EQUIPMENT, Screen.ITEMS]
        console.print(
            "[yellow]Nothing selected, defaulting to Equipment + Items[/yellow]"
        )

    header("Step 3 - Performance")
    console.print(
        "\n[bold]Wait-time multiplier[/bold] - increase if your device/emulator is slow.\n"
    )
    console.print(
        "[dim]1.0 = normal speed  |  1.5 = 50 % slower  |  2.0 = double wait[/dim]\n"
    )
    wait_mult = FloatPrompt.ask("Wait multiplier", default=previous.wait_multiplier)
    wait_screen_nav_multiplier = FloatPrompt.ask(
        "Multiplier specifically for screen navigation delays (use for slower screen loads)",
        default=previous.wait_screen_nav_multiplier,
    )

    header("Step 4 - Network")
    update_data_on_start = Confirm.ask(
        "Update the data on start? (Download the latest community-maintained data.)",
        default=previous.update_data_on_start,
    )

    header("Step 5 - Hotkeys")
    console.print(
        "[dim]Global keys - they work even while the game window is focused.[/dim]"
    )
    saved_hotkeys = HotkeySettings.load()
    stop_hotkey = _ask_hotkey("Stop hotkey", saved_hotkeys.stop)
    while True:
        pause_hotkey = _ask_hotkey("Pause / resume hotkey", saved_hotkeys.pause)
        if pause_hotkey != stop_hotkey:
            break
        console.print("[red]The pause key must differ from the stop key.[/red]")
    hotkeys = HotkeySettings(stop=stop_hotkey, pause=pause_hotkey)

    # Only what the wizard asked about: the caller merges this change set
    # onto the previous settings so untouched options survive.
    updates = {
        "target_platform": mode,
        "adb_serial": adb_serial,
        "adb_retries": adb_retries,
        "wait_multiplier": wait_mult,
        "wait_screen_nav_multiplier": wait_screen_nav_multiplier,
        "update_data_on_start": update_data_on_start,
    }

    return updates, chosen, hotkeys
