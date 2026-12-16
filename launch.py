import argparse
import subprocess
import sys
from threading import Event

from rich.console import Console
from rich.panel import Panel

from src.core.paths import Path_Config

try:
    from pynput import keyboard
except Exception:  # noqa: BLE001 - no X11/Wayland session, or pynput not installed
    keyboard = None

from src.constant import USER_FACING_SCREENS, Screen
from src.core.config import AppSettings, Config, apply_updates
from src.utils.cli.cli import print_settings
from src.utils.cli.config_utils import load_screens_from_config, write_screen_config
from src.utils.cli.wizard import check_dependencies, run_wizard
from src.utils.hotkeys import HotkeySettings, pynput_hotkey

console = Console()

# Paths
MAIN_ENTRY = Path_Config.PROJECT_ROOT / "main.py"


# Launch
def launch(screens: list[Screen], settings: AppSettings):
    """Launch the scanner with given settings."""

    write_screen_config(screens)

    print_settings(settings)

    console.print("\n[bold green]▶ Starting Scanner...[/bold green]\n")

    cmd = [sys.executable, str(MAIN_ENTRY)]
    if not settings.enable_sync:
        cmd.append("--offline")

    hotkeys = HotkeySettings.load()
    stop_event = Event()
    listener = None
    process = None
    paused = False

    def toggle_pause():
        nonlocal paused
        if process is None or process.poll() is not None or process.stdin is None:
            return
        try:
            # The scanner listens for these on stdin (src/core/run_control.py).
            process.stdin.write("resume\n" if paused else "pause\n")
            process.stdin.flush()
        except OSError:
            return
        # No message here: the scanner owns the terminal (its progress bar is
        # live), and it already logs "Paused" / "Resumed" itself.
        paused = not paused

    try:
        # stdin is a pipe so the hotkeys can pause/resume the scanner (text
        # mode, so the commands can be written as plain strings).
        process = subprocess.Popen(
            cmd, stdin=subprocess.PIPE, text=True, encoding="utf-8"
        )

        if keyboard is not None:
            listener = keyboard.GlobalHotKeys(
                {
                    pynput_hotkey(hotkeys.stop): stop_event.set,
                    pynput_hotkey(hotkeys.pause): toggle_pause,
                }
            )
            listener.start()
        else:
            console.print(
                "[yellow]pynput unavailable[/yellow] [dim]- the stop and pause "
                "hotkeys are disabled, use Ctrl+C instead.[/dim]"
            )

        while process.poll() is None:
            if stop_event.is_set():
                console.print("[yellow]\nScan interrupted.[/yellow]")
                process.terminate()
                break

            stop_event.wait(0.1)

        process.wait()

    except KeyboardInterrupt:
        console.print("[yellow]\nScan interrupted.[/yellow]")
        process.terminate()
        process.wait()

    except subprocess.CalledProcessError as e:
        console.print("[red]\nScanner crashed. Check logs.[/red]")
        sys.exit(e.returncode)

    finally:
        if listener is not None:
            listener.stop()
            listener.join()
        if process is not None and process.stdin is not None:
            try:
                process.stdin.close()
            except OSError:
                pass


# Entry
def main(argv: list[str] | None = None):
    console.print(
        Panel(
            "[bold cyan]Blue Archive Resource Scanner[/bold cyan]",
            border_style="cyan",
        )
    )

    args = _parse_args(argv)
    Path_Config.ensure_directories()

    first_launch = not Path_Config.SETTINGS_FILE.exists()
    previous_settings = Config.settings

    if args.edit or first_launch:
        if args.edit:
            console.print(
                "[dim]Edit mode - previous settings loaded as defaults.[/dim]\n"
            )
        else:
            console.print("[dim]First launch - let's get you set up.[/dim]\n")
            check_dependencies()
        updates, screens, hotkeys = run_wizard(previous=previous_settings)
        settings = apply_updates(previous_settings, updates)
        hotkeys.save()
    else:
        # Saved settings exist and no --edit flag - use them silently
        console.print("[green]Using saved settings.[/green]\n")
        console.print("[dim]Run with -e / --edit to change them.\n")
        settings = previous_settings
        screens = load_screens_from_config() or USER_FACING_SCREENS

    if not Path_Config.HOTKEYS_FILE.exists():
        HotkeySettings.load().save()  # write the defaults once

    if args.debug:
        settings = apply_updates(settings, {"debug": True})
    Config.save(settings)  # once per launch
    launch(screens, settings)


def _parse_args(argv: list[str] | None = None):
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "-e",
        "--edit",
        action="store_true",
        help="Re-run the setup wizard.",
    )

    parser.add_argument(
        "--debug",
        action="store_true",
        help="Enable debug mode.",
    )
    return parser.parse_args(argv)


if __name__ == "__main__":
    main()
