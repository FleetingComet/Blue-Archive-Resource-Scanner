import pytest

from src.core.area import Region, Size
from src.locations.common import AspectRegion, resolving_transform
from src.locations.screens import Home
from src.locations.space import ScriptSpace


def test_resolves_declared_values():
    space = ScriptSpace.for_screen(Size(1280, 720))

    assert space.locations.EntryPointTitles.PAGE == Region(100, 5, 220, 50)
    assert space.locations.SearchPattern.EQUIPMENT.GRID == Region(675, 150, 580, 540)
    assert space.locations.StudentInfo.BUTTONS.NEXT.x == 1258


def test_locations_cannot_resolve_outside_a_space():
    with pytest.raises(RuntimeError):
        resolving_transform()

    target = AspectRegion(standard=lambda: Region(0, 0, 10, 10))
    with pytest.raises(RuntimeError):
        target.resolve()


def test_import_time_constants_stay_lazy():
    # Home.MENU_REGION used to resolve against the global at import time.
    assert isinstance(Home.MENU_REGION, AspectRegion)


def test_spaces_are_transform_specific_and_isolated():
    standard = ScriptSpace.for_screen(Size(1280, 720))
    wide = ScriptSpace.for_screen(Size(2400, 1080))

    assert standard.locations.SearchPattern.AP != wide.locations.SearchPattern.AP

    # Resolving the wide space must not perturb the standard one.
    assert standard.locations.SearchPattern.AP == Region(534, 18, 87, 35)
