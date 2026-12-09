from dataclasses import dataclass

from src.core.area import Location, Region, Size
from src.core.aspect import Anchored, AspectTarget, XAnchor, YAnchor
from src.core.game_area import MAX_GAME_ASPECT, GameAreaManager
from src.utils.math.lerp import lerp_object

# The wide factor at 18:9 (2.0 aspect ratio), the declared middle keyframe.
WIDE_FACTOR_AT_18_9 = (2.0 - (16 / 9)) / (MAX_GAME_ASPECT - (16 / 9))


@dataclass(frozen=True)
class ScriptTransform:
    """
    Maps the 720p script coordinate space onto one device screen.

    Every ``Region`` / ``Location`` in this codebase is expressed in script
    space (1280x720 design coordinates). This value converts them to / from
    device pixels for a single connected screen, accounting for scale and
    pillarbox bars.

    It is a value owned by the scan session - never a process global.
    """

    manager: GameAreaManager

    @classmethod
    def for_screen(cls, screen_size: Size) -> "ScriptTransform":
        return cls(GameAreaManager(screen_size))

    @property
    def scale(self) -> float:
        """Device pixels per script pixel."""
        return self.manager.scale

    @property
    def is_wide(self) -> bool:
        return self.manager.is_wide

    @property
    def wide_factor(self) -> float:
        """0.0 at 16:9, 1.0 at the widest supported aspect ratio."""
        return self.manager.wide_factor

    @property
    def script_width(self) -> float:
        """Script-space width of the full screen, ignoring borders/insets.

        Use this for aspect-ratio decisions and UI interpolation.
        Use `game_width` (game-area based) for image cropping / game-area math.
        """
        return self.manager.screen_size.width / self.manager.scale

    @property
    def script_height(self) -> float:
        """Script-space height of the full screen, ignoring borders/insets.

        Use this for aspect-ratio decisions and UI interpolation.
        Use `game_height` (game-area based) for image cropping / game-area math.
        """
        return self.manager.screen_size.height / self.manager.scale

    @property
    def game_width(self) -> float:
        return self.manager.game_area.width / self.manager.scale

    @property
    def game_height(self) -> float:
        return self.manager.game_area.height / self.manager.scale

    @property
    def center(self) -> Location:
        return Location(self.game_width / 2, self.game_height / 2)

    @property
    def right(self) -> float:
        return self.game_width

    @property
    def bottom(self) -> float:
        return self.game_height

    # Location declarations -> concrete script-space values
    def resolve(
        self, target: Anchored | AspectTarget | Location | Region
    ) -> Location | Region:
        """Resolve a declared location against this screen's transform.

        Plain ``Location``/``Region`` values are returned unchanged; anchored
        values are offset from the named edges, and aspect targets are
        interpolated between their variants by the wide factor.
        """
        if isinstance(target, AspectTarget):
            return self._resolve_aspect(target)
        if isinstance(target, Anchored):
            return self._resolve_anchored(target)
        return target

    def _resolve_anchored(self, target: Anchored) -> Location | Region:
        dx = {
            XAnchor.LEFT: 0.0,
            XAnchor.CENTER: self.center.x,
            XAnchor.RIGHT: self.right,
        }[target.x_anchor]
        dy = {
            YAnchor.TOP: 0.0,
            YAnchor.CENTER: self.center.y,
            YAnchor.BOTTOM: self.bottom,
        }[target.y_anchor]
        return target.value + Location(dx, dy)

    def _resolve_aspect(self, target: AspectTarget) -> Location | Region:
        standard = self._resolve_anchored(target.standard)

        t = self.wide_factor
        if t <= 0.0:
            return standard

        # A missing max-wide variant means "same as 16:9".
        max_wide = self._resolve_anchored(target.max_wide or target.standard)

        if target.wide_18_9 is not None:
            wide_18_9 = self._resolve_anchored(target.wide_18_9)
            if t <= WIDE_FACTOR_AT_18_9:
                return lerp_object(standard, wide_18_9, t / WIDE_FACTOR_AT_18_9)
            return lerp_object(
                wide_18_9,
                max_wide,
                (t - WIDE_FACTOR_AT_18_9) / (1.0 - WIDE_FACTOR_AT_18_9),
            )

        return lerp_object(standard, max_wide, t)

    # Script space <-> device space
    def to_device(self, x: float, y: float) -> tuple[int, int]:
        return self.manager.script_to_device(x, y)

    def to_script(self, x: float, y: float) -> tuple[int, int]:
        return self.manager.device_to_script(x, y)

    def to_device_region(self, region: Region) -> Region:
        x1, y1 = self.to_device(region.x, region.y)
        x2, y2 = self.to_device(region.right, region.bottom)
        return Region(x1, y1, x2 - x1, y2 - y1)

    def to_script_region(self, region: Region) -> Region:
        x1, y1 = self.to_script(region.x, region.y)
        x2, y2 = self.to_script(region.right, region.bottom)
        return Region(x1, y1, x2 - x1, y2 - y1)

    def to_device_length(self, length: float) -> float:
        return length * self.manager.scale

    def to_script_length(self, length: float) -> float:
        return length / self.manager.scale
