from dataclasses import dataclass

from src.core.area import Location, Region, Size
from src.core.game_area import GameAreaManager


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

    def x_from_center(self, loc: Location) -> Location:
        return loc + Location(self.center.x, 0)

    def x_from_right(self, loc: Location) -> Location:
        return loc + Location(self.right, 0)

    def y_from_center(self, loc: Location) -> Location:
        return loc + Location(0, self.center.y)

    def y_from_bottom(self, loc: Location) -> Location:
        return loc + Location(0, self.bottom)

    # Region versions
    def region_x_from_center(self, region: Region) -> Region:
        return region + Location(self.center.x, 0)

    def region_x_from_right(self, region: Region) -> Region:
        return region + Location(self.right, 0)

    def region_y_from_center(self, region: Region) -> Region:
        return region + Location(0, self.center.y)

    def region_y_from_bottom(self, region: Region) -> Region:
        return region + Location(0, self.bottom)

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
