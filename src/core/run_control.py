"""Pause and resume for the scanner

Every action the scanner takes - tap, screenshot, swipe, wait - asks this
gate first. The gate starts open. Pausing closes it, so the next ask blocks:
the run sits still, holding its place, until Resume opens it again. Nothing
is saved or restored; the code that was about to act simply waits.
"""

import subprocess
import sys
import threading
import time

from src.utils.log import get_logger

logger = get_logger("run_control")

# The command protocol between a launcher (GUI / TUI) and the scanner.
PAUSE_COMMAND = "pause"
RESUME_COMMAND = "resume"

# Longest stretch between two gate checks inside one wait.
SLEEP_SLICE_S = 0.1


def send_command(process: subprocess.Popen | None, command: str) -> bool:
    """Write one command line to a child's stdin; False when it can't.

    The one place that talks the pause/resume protocol from the sending
    side, shared by the GUI and the terminal launcher.
    """
    if process is None or process.stdin is None or process.poll() is not None:
        return False
    try:
        process.stdin.write(command + "\n")
        process.stdin.flush()
    except (OSError, ValueError):
        return False
    return True


class RunControl:
    """The shared gate. One per process (see ``run_control`` below)."""

    def __init__(self):
        self._resume = threading.Event()
        self._resume.set()  # open gate = running
        self._pause_logged = False

    @property
    def paused(self) -> bool:
        return not self._resume.is_set()

    def check(self) -> None:
        """Ask the gate before acting: blocks while paused."""
        if self._resume.is_set():
            return
        if not self._pause_logged:
            self._pause_logged = True
            logger.info("Paused - waiting for Resume...")
        self._resume.wait()
        self._pause_logged = False
        logger.info("Resumed.")

    def sleep(self, seconds: float) -> None:
        """Sleep that waits with the run instead of ticking through a pause."""
        remaining = seconds
        while remaining > 0:
            self.check()
            step = min(SLEEP_SLICE_S, remaining)
            time.sleep(step)
            remaining -= step

    def pause(self) -> bool:
        """Close the gate. True when this changed anything."""
        if self.paused:
            return False
        self._resume.clear()
        return True

    def resume(self) -> bool:
        """Open the gate. True when this changed anything."""
        if not self.paused:
            return False
        self._resume.set()
        return True

    def toggle(self) -> bool:
        """Pause if running, resume if paused. Returns the new paused state."""
        if self.paused:
            self.resume()
        else:
            self.pause()
        return self.paused

    def listen(self, stream=None) -> threading.Thread | None:
        """Read ``pause`` / ``resume`` commands from ``stream`` (stdin).

        The GUI sends them down the child's input pipe; in a terminal you can
        type them yourself. Runs in a daemon thread, so it dies with the
        process.
        """
        stream = stream if stream is not None else sys.stdin
        if stream is None:  # pythonw runs have no console
            return None
        thread = threading.Thread(
            target=self._read_commands, args=(stream,), name="run-control", daemon=True
        )
        thread.start()
        return thread

    def _read_commands(self, stream) -> None:
        try:
            for line in stream:
                command = line.strip().lower()
                if command == PAUSE_COMMAND:
                    self.pause()
                elif command == RESUME_COMMAND:
                    self.resume()
        except (OSError, ValueError):
            pass  # the pipe was closed - nothing left to listen to


# One gate per process: the scanner runs one command at a time.
run_control = RunControl()
