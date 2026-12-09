import datetime
import logging
import os
import time
from enum import Enum, auto

from rich.console import Console
from rich.logging import RichHandler
from rich.progress import (
    BarColumn,
    Progress,
    SpinnerColumn,
    TaskID,
    TextColumn,
    TimeElapsedColumn,
)
from tenacity import retry, stop_after_attempt, wait_fixed

from src.constant import (
    SCREEN_GRAPH,
    Screen,
    ScreenSpec,
    child_screens,
    enabled_screens_from_config,
    with_child_screens,
)
from src.core.config import Config
from src.core.navigator import ScreenNavigator
from src.core.paths import Path_Config
from src.locations.space import ScriptSpace
from src.utils.data.io import read_json_or
from src.utils.log.plain_text_formatter import PlainTextFormatter
from src.utils.wait_utils import wait


class NavState(Enum):
    INIT = auto()
    CHECKING_CONTEXT = auto()
    NAVIGATING = auto()
    PROCESSING = auto()
    COMPLETED = auto()
    FAILED = auto()


class ScreenState:
    """
    A state machine that manages screen navigation and triggers
    data collection/matching processes for each defined screen.
    """

    def __init__(
        self,
        navigator: ScreenNavigator,
        space: ScriptSpace,
        config_path: str | None = None,
    ):
        self.navigator = navigator
        self.space = space
        self.console = Console()
        self.config = self._load_config(
            config_path or os.path.join("config", "screen_config.json")
        )

        self.visited: set[Screen] = set()
        self.attempted: set[Screen] = set()
        self.current_state = NavState.INIT
        self.target_screen: Screen | None = None

        self._init_logging()

    def _init_logging(self):
        self.logger = logging.getLogger("BA-Scanner")
        self.logger.setLevel(logging.DEBUG if Config.settings.debug else logging.INFO)

        # Clear existing handlers to prevent duplicate logs on re-init
        if self.logger.handlers:
            self.logger.handlers.clear()

        rich_handler = RichHandler(
            console=self.console,
            show_path=False,
            rich_tracebacks=True,
            markup=True,
            omit_repeated_times=False,
        )
        # Console format: only the message (Rich adds the timestamp column itself)
        rich_handler.setFormatter(logging.Formatter("%(message)s"))

        log_path = (
            Path_Config.LOGS_DIR / f"{datetime.date.today()}_scanner.log"
        )  # I don't need timezone aware date because it lives in your local filesystem
        file_handler = logging.FileHandler(log_path, encoding="utf-8")

        file_format = logging.Formatter(
            fmt="%(asctime)s | %(levelname)-8s | %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )

        file_handler.setFormatter(
            PlainTextFormatter(file_format._fmt, file_format.datefmt)
        )

        self.logger.addHandler(rich_handler)
        self.logger.addHandler(file_handler)
        self.logger.propagate = False

    @staticmethod
    def _load_config(path: str) -> dict[Screen, ScreenSpec]:
        """Enabled screens from disk, keyed by the graph's typed screens.

        The graph is the schema: entries for screens it does not know are
        ignored, and enabled screens map to their Spec (which owns all
        per-screen behaviour). Enabling a screen also enables its sub-screens
        (e.g. Students -> Student).
        """
        data = read_json_or(path, {})

        enabled = enabled_screens_from_config(data.get("screens", data))
        for screen in with_child_screens(enabled):
            enabled.setdefault(screen, None)

        return {screen: SCREEN_GRAPH[screen] for screen in enabled}

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_fixed(2),
        before_sleep=lambda rs: logging.getLogger("BA-Scanner").warning(
            f"[bold red]⚠ Match Failed.[/bold red] Retrying... (Attempt {rs.attempt_number}/3)"
        ),
    )
    def _safe_navigate(self, spec: ScreenSpec):
        res = self.navigator.navigate_to_target(spec.menu_location, spec.uses_menu_tab)
        wait(2, nav=True)
        if not res.success:
            self.navigator.ensure_at_home()  # Go home on failure
            raise RuntimeError(f"Navigation to {spec.screen} failed")

        # Verify OCR matches target
        detected = self.navigator.identify_screen()
        if detected != spec.screen:
            raise RuntimeError(
                f"Verification failed: Expected {spec.screen}, got {detected}"
            )

    def _is_skipped(self, screen: Screen) -> bool:
        deps = self.config[screen].skip_if_visited
        return any(d in self.visited for d in deps)

    def _mark_scanned(self, screen: Screen) -> None:
        """Record a successful read, including the containers it rolls up into."""
        while screen is not None:
            self.visited.add(screen)
            screen = SCREEN_GRAPH[screen].parent

    def _already_at_target(self, spec: ScreenSpec) -> bool:
        """Whether the device is already showing this screen.

        A home screen is whatever is visible at Home, so it is checked by the
        home marker; every other screen is checked by its page title.
        """
        if spec.home_screen:
            return self.navigator.at_home()
        return self.navigator.identify_screen() == spec.screen

    def _transition(self, progress: Progress, task_id: TaskID) -> NavState:
        """
        Transitions to the given state and initiates its associated process.
        """

        state = self.current_state
        self.logger.debug(f"[dim]_transition: entering state={state.name}[/dim]")

        if state == NavState.INIT:
            progress.update(
                task_id, description="[cyan]Checking current screen...[/cyan]"
            )
            # Identify what screen we are currently sitting on. At Home there
            # is no page title, so the graph's home screen is the one we are on.
            detected = self.navigator.identify_screen()
            if detected is None and self.navigator.at_home():
                detected = next(
                    (s for s in self.config if self.config[s].home_screen), None
                )

            # If current screen is enabled in config, set as target immediately
            if detected is not None and detected in self.config:
                self.logger.info(
                    f"[bold green]Starting from current screen:[/bold green] {detected}"
                )
                self.target_screen = detected
                progress.update(
                    task_id, description=f"[cyan]Targeting:[/cyan] {self.target_screen}"
                )
                return NavState.NAVIGATING

            # Otherwise, fall back to default order
            return NavState.CHECKING_CONTEXT

        if state == NavState.CHECKING_CONTEXT:
            # Find next screen that was neither attempted nor skipped
            self.target_screen = next(
                (
                    s
                    for s in self.config
                    if s not in self.attempted and not self._is_skipped(s)
                ),
                None,
            )
            if self.target_screen is None:
                return NavState.COMPLETED

            progress.update(
                task_id, description=f"[cyan]Targeting:[/cyan] {self.target_screen}"
            )
            return NavState.NAVIGATING

        if state == NavState.NAVIGATING:
            spec = self.config[self.target_screen]

            try:
                if self._already_at_target(spec):
                    self.logger.info(
                        f"[bold green]Already on[/bold green] {spec.screen}. Skipping navigation."
                    )
                    if spec.home_screen:
                        self.navigator.ensure_menu_state(should_open=False)
                    return NavState.PROCESSING

                # Ensure a clean Home state for screens that require it
                if spec.requires_home:
                    progress.update(
                        task_id,
                        description=f"[bold blue]Going Home[/bold blue] for {spec.screen}...",
                    )
                    self.navigator.ensure_at_home()
                    self.navigator.ensure_menu_state(should_open=False)
                    wait(2, nav=True)

                # A home screen is already reached by going Home.
                if not spec.home_screen:
                    progress.update(
                        task_id,
                        description=f"[bold blue]Navigating to[/bold blue] {spec.screen}",
                    )
                    self._safe_navigate(spec)

                return NavState.PROCESSING
            except Exception as e:  # noqa: BLE001
                self.logger.error(
                    f"[bold red]Error:[/bold red] Abandoning {self.target_screen} - {e!s}"
                )
                self.attempted.add(self.target_screen)
                progress.advance(task_id)
                # Ensure we return home to clear any stuck menus before trying the next screen
                self.navigator.ensure_at_home()
                return NavState.CHECKING_CONTEXT

        if state == NavState.PROCESSING:
            spec = self.config[self.target_screen]

            progress.update(
                task_id,
                description=f"[bold yellow]Processing[/bold yellow] {spec.screen}",
            )

            children = [c for c in child_screens(spec.screen) if c in self.config]

            if children:
                # Nothing to read on the list screen itself: enter the
                # sub-screen. The container only counts as read once that
                # sub-screen has actually been scanned.
                self.logger.info(
                    f"[bold blue]Reached {spec.screen} List.[/bold blue] Entering detail view..."
                )
                res = self.navigator.navigate_to_target(
                    self.config[children[0]].menu_location, in_menu_tab=False
                )
                wait(2, nav=True)
                self.attempted.add(spec.screen)
                progress.advance(task_id)
                if not res.success:
                    self.logger.warning(
                        f"[bold red]Entering {children[0]} failed; skipping post-processing.[/bold red]"
                    )
                    return NavState.CHECKING_CONTEXT
                # Force the sub-screen as target so the scan cannot get derailed.
                self.target_screen = children[0]
                return NavState.NAVIGATING

            self.logger.info(f"[bold yellow]Scanning[/bold yellow] {spec.screen}...")
            success = (
                spec.scan(self.navigator.device, self.space, spec)
                if spec.scan is not None
                else True
            )
            self.attempted.add(spec.screen)
            progress.advance(task_id)

            if not success:
                self.logger.warning(
                    f"[bold red]Scan of {spec.screen} failed; skipping post-processing.[/bold red]"
                )
                return NavState.CHECKING_CONTEXT

            self._mark_scanned(spec.screen)
            return NavState.CHECKING_CONTEXT

        return NavState.FAILED

    def run(self) -> bool:
        """
        Execute the loop until completion or failure.

        Returns:
            bool: True if all screens processed, False otherwise.
        """

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            BarColumn(bar_width=40),
            TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
            TimeElapsedColumn(),
            console=self.console,
            transient=True,  # Collapses the bar when finished
        ) as progress:

            task_id = progress.add_task("[cyan]Initializing...", total=len(self.config))

            while self.current_state not in (NavState.COMPLETED, NavState.FAILED):
                self.current_state = self._transition(progress, task_id)
                time.sleep(0.1)  # Yield slightly to avoid tight loops

        if self.current_state == NavState.COMPLETED:
            self.console.print(
                "[bold green]✔ All tasks finished successfully.[/bold green]"
            )
            return True

        self.console.print("[bold red]✘ Scanning failed or aborted.[/bold red]")
        return False
