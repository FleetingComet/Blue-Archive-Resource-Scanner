import pytest

from src.core.area import Region, Size
from src.core.aspect import Anchored, AspectRegion
from src.locations.screens import Home
from src.locations.search import StudentSearchPattern
from src.locations.space import ScriptSpace


def test_resolves_declared_values():
    space = ScriptSpace.for_screen(Size(1280, 720))

    assert space.locations.EntryPointTitles.PAGE == Region(100, 5, 220, 50)
    assert space.locations.SearchPattern.EQUIPMENT.GRID == Region(675, 150, 580, 540)
    assert space.locations.StudentInfo.BUTTONS.NEXT.x == 1258


def test_declarations_are_inert_without_a_space():
    # Declarations are data, not a proxy: nothing resolves until a
    # ScriptSpace's transform does it.
    target = StudentSearchPattern.LEVEL.value

    assert isinstance(target, AspectRegion)
    assert isinstance(target.standard, Anchored)
    assert not hasattr(target, "x")

    with pytest.raises(AttributeError):
        _ = target.x
    with pytest.raises(AttributeError):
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


def test_one_declaration_resolves_differently_per_transform():
    standard = ScriptSpace.for_screen(Size(1920, 1080))
    widest = ScriptSpace.for_screen(Size(2400, 1080))

    assert (
        standard.locations.SearchPattern.EQUIPMENT.GRID
        != widest.locations.SearchPattern.EQUIPMENT.GRID
    )


@pytest.mark.parametrize(
    ("width", "height", "path", "expected"),
    [
        # Values captured from the pre-refactor implementation; every
        # declaration was verified identical at these three aspects.
        (1920, 1080, ("SearchPattern", "AP"), (534, 18, 87, 35)),
        (2160, 1080, ("SearchPattern", "AP"), (601, 23, 98, 36)),
        (2400, 1080, ("SearchPattern", "AP"), (699.6666666666666, 22, 102, 39)),
        (1920, 1080, ("SearchPattern", "EQUIPMENT", "GRID"), (675, 150, 580, 540)),
        (2160, 1080, ("SearchPattern", "EQUIPMENT", "GRID"), (759, 169, 653, 517)),
        (
            2400,
            1080,
            ("SearchPattern", "EQUIPMENT", "GRID"),
            (863.6666666666666, 173, 671, 512),
        ),
        (1920, 1080, ("StudentSearchPattern", "SKILL", "SUB"), (1008, 402, 80, 22)),
        (2160, 1080, ("StudentSearchPattern", "SKILL", "SUB"), (1133, 407, 90, 25)),
        (2400, 1080, ("StudentSearchPattern", "SKILL", "SUB"), (1208, 408, 92, 25)),
        (1920, 1080, ("Home", "MENU_REGION"), (1010, 0, 270, 70)),
        (
            2400,
            1080,
            ("Home", "MENU_REGION"),
            (1295.3333333333333, 0, 270, 70),
        ),
    ],
)
def test_resolved_values_are_pinned(width, height, path, expected):
    node = ScriptSpace.for_screen(Size(width, height)).locations
    for name in path:
        node = getattr(node, name)

    assert tuple(node) == pytest.approx(expected)
