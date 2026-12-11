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

    stop_event = Event()
    listener = None

    if keyboard is not None:

        def on_press(key):
            if key == keyboard.Key.f2:  # to be configurable later
                stop_event.set()
                return False  # stop pynput listener

        listener = keyboard.Listener(on_press=on_press)
        listener.start()
    else:
        console.print(
            "[yellow]pynput unavailable[/yellow] [dim]- F2 to stop is disabled, "
            "use Ctrl+C instead.[/dim]"
        )

    try:
        process = subprocess.Popen(cmd)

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
        updates, screens = run_wizard(previous=previous_settings)
        settings = apply_updates(previous_settings, updates)
    else:
        # Saved settings exist and no --edit flag - use them silently
        console.print("[green]Using saved settings.[/green]\n")
        console.print("[dim]Run with -e / --edit to change them.\n")
        settings = previous_settings
        screens = load_screens_from_config() or USER_FACING_SCREENS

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
