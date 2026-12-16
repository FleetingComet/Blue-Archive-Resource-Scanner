"""
Centralized wait/delay logic for the scanner.

  wait(seconds, nav=False)
      Sleeps `seconds`, scaled by Config.settings.wait_multiplier
      (and also wait_screen_nav_multiplier if nav=True).

  wait_until(condition, timeout=5.0, interval=0.2, nav=False)
      Polls `condition()` every `interval` seconds until it returns True
      or `timeout` is reached. Use this instead of a fixed sleep whenever
      you can actually check "did the thing I'm waiting for happen yet?"
      (e.g. "has the screen changed", "did the button appear").
      Returns True if the condition was met, False if it timed out.

Usage:
    from src.utils.wait_utils import wait, wait_until

    wait(2.0, nav=True)

    changed = wait_until(lambda: navigator.at_home(), timeout=5)
    if not changed:
        logger.warning("Never reached Home screen.")
"""

import time
from collections.abc import Callable

from src.core.config import Config
from src.core.run_control import run_control
from src.utils.log import get_logger

logger = get_logger("wait")


def _multiplier(nav: bool) -> float:
    mult = Config.settings.wait_multiplier
    if nav:
        mult *= Config.settings.wait_screen_nav_multiplier
    return mult


def wait(seconds: float, nav: bool = False) -> None:
    """Sleep for `seconds`, scaled by the configured wait multipliers.

    The sleep pauses with the run: while paused, no time passes.
    """
    duration = seconds * _multiplier(nav)
    logger.debug(
        f"wait: sleeping {duration:.2f}s (base={seconds}, nav={nav})"
    )
    run_control.sleep(duration)


def wait_until(
    condition: Callable[..., bool], 
    timeout: float = 5.0,
    interval: float = 0.2,
    nav: bool = False,
) -> bool:
    """
    Poll `condition()` (a zero-arg callable returning bool) until it's True
    or `timeout` seconds pass. Both timeout and interval are scaled by the
    same wait multipliers as `wait()`. Time spent paused does not count
    against `timeout`.

    Returns:
        True if `condition()` became True, False if it timed out.
    """
    mult = _multiplier(nav)
    deadline = time.monotonic() + timeout * mult
    scaled_interval = interval * mult

    while True:
        before = time.monotonic()
        run_control.check()  # may block while paused
        deadline += time.monotonic() - before  # paused time doesn't count

        now = time.monotonic()
        if now >= deadline:
            break
        if condition():
            return True
        run_control.sleep(min(scaled_interval, deadline - now))

    logger.debug(f"wait_until: timed out after {timeout}s")
    return False
