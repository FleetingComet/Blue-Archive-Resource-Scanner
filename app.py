"""The project's primary entry point: ``python -m app``.

The GUI is the default surface; the terminal wizard/scanner stays available
with ``--tui`` (or ``-e``/``--edit``). This module is also the one place that
sets up the environment both surfaces need (see :func:`bootstrap`), so nothing
else has to know about ``sys.path`` or Tcl/Tk data directories.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

_TCL_DIRS = (("TCL_LIBRARY", "tcl8.6"), ("TK_LIBRARY", "tk8.6"))


def bootstrap() -> Path:
    """Make the project importable and set up Tcl/Tk for the GUI.

    This handles two environment problems:

    - the project root may not be on ``sys.path`` yet, so it is added;
    - the uv / embeddable Python builds keep Tcl/Tk data outside the folders
      Tk looks in, so Tk fails with "Can't find a usable init.tcl" until
      ``TCL_LIBRARY``/``TK_LIBRARY`` are set. They are set only when the folder
      exists, and a value you set yourself wins.
    """
    root = Path(__file__).resolve().parent
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    for env_var, sub_dir in _TCL_DIRS:
        tcl_dir = Path(sys.base_prefix) / "tcl" / sub_dir
        if tcl_dir.is_dir():
            os.environ.setdefault(env_var, str(tcl_dir))
    return root


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app",
        description=(
            "Blue Archive Resource Scanner - opens the GUI by default, "
            "or the terminal flow with --tui."
        ),
    )
    parser.add_argument(
        "--tui",
        action="store_true",
        help="Use the terminal wizard/scanner instead of the GUI.",
    )
    parser.add_argument(
        "-e",
        "--edit",
        action="store_true",
        help="Re-run the setup wizard in the terminal (implies --tui).",
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Enable debug logging (also presets the GUI's debug option).",
    )
    return parser


def main(argv: list[str] | None = None) -> None:
    bootstrap()
    args, extra = _parser().parse_known_args(argv)

    forwarded = list(extra)
    if args.debug:
        forwarded.append("--debug")

    if args.tui or args.edit:
        if args.edit:
            forwarded.append("--edit")
        from launch import main as tui_main

        tui_main(forwarded)
        return

    from gui.app import main as gui_main

    gui_main(forwarded)


if __name__ == "__main__":
    main()
