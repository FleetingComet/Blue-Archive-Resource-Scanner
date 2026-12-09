import pytest

from src.core.area import Location, Region, Size
from src.core.aspect import Anchored, AspectTarget, by, cx, cxy, cy, rx
from src.core.script_transform import ScriptTransform


def test_identity_at_720p():
    transform = ScriptTransform.for_screen(Size(1280, 720))

    assert transform.scale == 1
    assert transform.to_device(100, 50) == (100, 50)
    assert transform.to_script(100, 50) == (100, 50)
    assert transform.wide_factor == 0


def test_ultrawide_scales_by_height_and_pillarboxes():
    transform = ScriptTransform.for_screen(Size(2400, 1080))

    # 1080/720 is the limiting scale; the game area is capped at MAX_GAME_ASPECT
    assert transform.scale == pytest.approx(1.5)
    assert transform.wide_factor == pytest.approx(1.0)

    bar = (2400 - round(1080 * (2348 / 1080))) // 2
    assert transform.to_device(0, 0) == (bar, 0)
    assert transform.to_device(1280, 720) == (bar + 1920, 1080)


def test_to_device_region_maps_both_corners():
    transform = ScriptTransform.for_screen(Size(1920, 1080))

    region = transform.to_device_region(Region(0, 0, 1280, 720))

    assert region == Region(0, 0, 1920, 1080)


def test_to_script_region_maps_both_corners_back():
    transform = ScriptTransform.for_screen(Size(1920, 1080))
    script_region = Region(100, 50, 200, 100)

    device_region = transform.to_device_region(script_region)

    assert device_region == Region(150, 75, 300, 150)
    assert transform.to_script_region(device_region) == script_region


def test_length_conversions_round_trip():
    transform = ScriptTransform.for_screen(Size(2400, 1080))

    assert transform.to_script_length(transform.to_device_length(80)) == pytest.approx(
        80
    )


def test_wide_factor_interpolates_between_16_9_and_max():
    standard = ScriptTransform.for_screen(Size(1920, 1080))
    eighteen_nine = ScriptTransform.for_screen(Size(2000, 1000))
    widest = ScriptTransform.for_screen(Size(2400, 1080))

    assert standard.wide_factor == 0
    assert 0 < eighteen_nine.wide_factor < 1
    assert widest.wide_factor == pytest.approx(1.0)


def test_anchors_measure_from_the_named_edges():
    transform = ScriptTransform.for_screen(Size(1280, 720))
    region = Region(10, 20, 30, 40)

    assert transform.resolve(Anchored(region)) == region
    assert transform.resolve(cx(region)) == region + Location(transform.center.x, 0)
    assert transform.resolve(cy(region)) == region + Location(0, transform.center.y)
    assert transform.resolve(rx(region)) == region + Location(transform.right, 0)
    assert transform.resolve(by(region)) == region + Location(0, transform.bottom)
    assert transform.resolve(cxy(region)) == region + transform.center


def test_anchors_compose_on_both_axes():
    transform = ScriptTransform.for_screen(Size(1280, 720))
    location = Location(-22, 24)

    resolved = transform.resolve(cy(rx(location)))

    assert resolved == location + Location(transform.right, transform.center.y)
    assert isinstance(resolved, Location)


def test_aspect_target_interpolates_by_wide_factor():
    target = AspectTarget(
        standard=Anchored(Region(0, 0, 10, 10)),
        max_wide=Anchored(Region(100, 0, 20, 10)),
    )
    standard = ScriptTransform.for_screen(Size(1920, 1080))
    widest = ScriptTransform.for_screen(Size(2400, 1080))

    assert standard.resolve(target) == Region(0, 0, 10, 10)
    assert widest.resolve(target) == Region(100, 0, 20, 10)


def test_aspect_target_uses_the_18_9_variant():
    # 2160x1080 is exactly 18:9, the declared middle keyframe.
    eighteen_nine = ScriptTransform.for_screen(Size(2160, 1080))
    target = AspectTarget(
        standard=Anchored(Region(0, 0, 10, 10)),
        wide_18_9=Anchored(Region(50, 0, 10, 10)),
        max_wide=Anchored(Region(100, 0, 10, 10)),
    )

    assert eighteen_nine.resolve(target) == Region(50, 0, 10, 10)


def test_aspect_target_without_variants_is_its_standard():
    transform = ScriptTransform.for_screen(Size(2400, 1080))
    target = AspectTarget(standard=Anchored(Region(5, 6, 7, 8)))

    assert transform.resolve(target) == Region(5, 6, 7, 8)
