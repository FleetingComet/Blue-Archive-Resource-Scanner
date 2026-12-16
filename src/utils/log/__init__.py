"""The scanner's logging, configured once.

Every module logs through :func:`get_logger` with a short dotted name
(``scanner.students``) and plain messages. Styling - colours, icons - belongs
to the two outputs, not to the message:

- the console (Rich, pretty in a terminal; plain text through a pipe),
- the daily file in ``logs/`` (plain text, no markup).

Because messages carry no markup, the file needs no de-markup hack, and a GUI
can parse the same plain lines.
"""

import datetime
import logging
import os
import sys
from pathlib import Path

from rich.console import Console
from rich.logging import RichHandler

from src.core.paths import Path_Config

ROOT_NAME = "scanner"
FILE_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
FILE_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"
CONSOLE_WIDTH = 200  # a pipe reports no width; long messages would wrap at 80

_console: Console | None = None


def get_console() -> Console:
    """The one Console the console log handler writes to.

    Anything else that draws to the terminal while logging is live - the scan
    Progress bar, status prints - must use this same Console: Rich coordinates
    a live display and printed lines only through one Console instance, so a
    second one makes the two overwrite each other.
    """
    global _console
    if _console is None:
        _console = Console(width=CONSOLE_WIDTH if not sys.stdout.isatty() else None)
    return _console


def get_logger(name: str) -> logging.Logger:
    """Logger for ``name`` under the ``scanner`` root (e.g. ``scanner.students``)."""
    return logging.getLogger(f"{ROOT_NAME}.{name}")


def setup_logging(
    *, debug: bool = False, log_dir: Path | None = None
) -> logging.Logger:
    """Attach the console and file handlers to the ``scanner`` root.

    Safe to call more than once (switching debug on/off or redirecting the log
    folder): the root's handlers are always replaced, never duplicated.
    """
    root = logging.getLogger(ROOT_NAME)
    root.setLevel(logging.DEBUG if debug else logging.INFO)
    root.propagate = False

    for handler in list(root.handlers):
        root.removeHandler(handler)
        handler.close()

    console = get_console()

    console_handler = RichHandler(
        console=console,
        show_path=False,
        # The GUI log panel stamps lines itself; a terminal has no other clock.
        show_time=os.environ.get("BA_SCANNER_GUI") != "1",
        rich_tracebacks=True,
        markup=False,  # messages are plain text; styling is RichHandler's job
        omit_repeated_times=False,
    )
    console_handler.setFormatter(logging.Formatter("%(message)s"))
    root.addHandler(console_handler)

    folder = log_dir or Path_Config.LOGS_DIR
    os.makedirs(folder, exist_ok=True)
    file_handler = logging.FileHandler(
        os.path.join(folder, f"{datetime.date.today()}_scanner.log"),
        encoding="utf-8",
    )
    file_handler.setFormatter(
        logging.Formatter(fmt=FILE_FORMAT, datefmt=FILE_DATE_FORMAT)
    )
    root.addHandler(file_handler)

    return root


def reset_logging() -> None:
    """Detach every handler (tests, or a GUI that wants its own sink)."""
    root = logging.getLogger(ROOT_NAME)
    for handler in list(root.handlers):
        root.removeHandler(handler)
        handler.close()
