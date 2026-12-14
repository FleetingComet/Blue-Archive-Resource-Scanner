"""The logging setup: one root, child loggers by name, console + file."""

import logging

from src.utils.log import get_logger, reset_logging, setup_logging


def test_child_loggers_share_one_root():
    reset_logging()

    logger = get_logger("students")

    assert logger.name == "scanner.students"
    # Nothing is attached to the child itself: it reaches the root's handlers.
    assert logger.handlers == []
    assert logger.parent.name == "scanner"


def test_setup_logging_adds_console_and_file_once(tmp_path):
    reset_logging()

    setup_logging(debug=False, log_dir=tmp_path)
    setup_logging(debug=False, log_dir=tmp_path)

    root = logging.getLogger("scanner")
    file_handlers = [h for h in root.handlers if isinstance(h, logging.FileHandler)]
    assert len(root.handlers) == 2  # rich console + file, not four
    assert len(file_handlers) == 1
    assert root.level == logging.INFO

    reset_logging()


def test_file_log_is_plain_text_with_module_names(tmp_path):
    reset_logging()
    setup_logging(log_dir=tmp_path)

    get_logger("students").info("Scanned %s", "Wakamo")
    for handler in logging.getLogger("scanner").handlers:
        handler.flush()

    (log_file,) = tmp_path.glob("*.log")
    line = log_file.read_text(encoding="utf-8").strip()
    # No Rich markup survives to the file: the message was plain to begin with.
    assert "scanner.students" in line
    assert "Scanned Wakamo" in line
    assert "[" not in line.split("|")[-1]

    reset_logging()


def test_debug_switches_the_root_level(tmp_path):
    reset_logging()

    setup_logging(debug=True, log_dir=tmp_path)
    assert logging.getLogger("scanner").level == logging.DEBUG

    setup_logging(debug=False, log_dir=tmp_path)
    assert logging.getLogger("scanner").level == logging.INFO

    reset_logging()
