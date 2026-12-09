"""Aspect-relative location declarations.

A declaration is pure data: a Region/Location plus the edges it is measured
from (left/top by default, or center/right/bottom). This module knows nothing
about a connected screen; ``ScriptTransform.resolve`` turns a declaration into
concrete script-space coordinates.
"""

from dataclasses import dataclass, replace
from enum import Enum, auto

from src.core.area import Location, Region

Value = Location | Region


class XAnchor(Enum):
    LEFT = auto()
    CENTER = auto()
    RIGHT = auto()


class YAnchor(Enum):
    TOP = auto()
    CENTER = auto()
    BOTTOM = auto()


@dataclass(frozen=True)
class Anchored:
    """A value plus the screen edges its coordinates are measured from."""

    value: Value
    x_anchor: XAnchor = XAnchor.LEFT
    y_anchor: YAnchor = YAnchor.TOP


@dataclass(frozen=True)
class AspectTarget:
    """A declaration's 16:9 value and its wider-screen variants.

    ``wide_18_9`` is optional: without it, interpolation between 16:9 and
    max-wide is linear in the wide factor. ``max_wide`` defaults to the
    standard value, i.e. a 16:9-only declaration.
    """

    standard: Anchored
    max_wide: Anchored | None = None
    wide_18_9: Anchored | None = None


AspectRegion = AspectTarget
AspectLocation = AspectTarget


def _anchor(value: Value | Anchored, **changes) -> Anchored:
    base = value if isinstance(value, Anchored) else Anchored(value)
    return replace(base, **changes)


def cx(value: Value | Anchored) -> Anchored:
    """Anchor X to the horizontal center."""
    return _anchor(value, x_anchor=XAnchor.CENTER)


def cy(value: Value | Anchored) -> Anchored:
    """Anchor Y to the vertical center."""
    return _anchor(value, y_anchor=YAnchor.CENTER)


def rx(value: Value | Anchored) -> Anchored:
    """Anchor X to the right edge."""
    return _anchor(value, x_anchor=XAnchor.RIGHT)


def by(value: Value | Anchored) -> Anchored:
    """Anchor Y to the bottom edge."""
    return _anchor(value, y_anchor=YAnchor.BOTTOM)


def cxy(value: Value | Anchored) -> Anchored:
    """Anchor both axes to the center."""
    return cy(cx(value))
