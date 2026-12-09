from enum import Enum

from src.core.area import Location, Region
from src.core.aspect import AspectLocation, AspectRegion, cxy, cy, rx


class StudentInfo:
    class BUTTONS(Enum):
        PREVIOUS: AspectLocation = AspectLocation(
            standard=cy(Location(22, 24)),
            wide_18_9=cy(Location(21, 27)),
            max_wide=cy(Location(31, 28)),
        )
        NEXT: AspectLocation = AspectLocation(
            standard=cy(rx(Location(-22, 24))),
            wide_18_9=cy(rx(Location(-21, 27))),
            max_wide=cy(rx(Location(-30, 28))),
        )


class StudentList(Enum):
    FIRST_STUDENT: AspectRegion = AspectRegion(
        standard=cxy(Region(-588, -160, 176, 198)),
        wide_18_9=cxy(Region(-660, -136, 196, 223)),
        max_wide=cxy(Region(-678, -129, 202, 228)),
    )


class Home:
    MENU_REGION = AspectRegion(standard=rx(Region(-270, 0, 270, 70)))


class Page:
    MENU_REGION = AspectRegion(standard=rx(Region(-270, 0, 270, 70)))
