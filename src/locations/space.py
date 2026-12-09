"""The per-session script space: one transform plus its resolved locations."""

from dataclasses import dataclass
from enum import Enum
from types import SimpleNamespace

from src.core.area import Location, Region, Size
from src.core.aspect import Anchored, AspectTarget
from src.core.script_transform import ScriptTransform
from src.locations import entrypoint, screens, search

_LOCATION_MODULES = (screens, entrypoint, search)
# Values a table can declare; each resolves through the transform (plain
# Location/Region pass through unchanged).
_DECLARATIONS = (AspectTarget, Anchored, Location, Region)


def _resolve_value(value, transform: ScriptTransform):
    if isinstance(value, _DECLARATIONS):
        return transform.resolve(value)
    if isinstance(value, type):
        return _resolve_class(value, transform)
    return value


def _resolve_class(cls: type, transform: ScriptTransform) -> SimpleNamespace:
    attrs: dict[str, object] = {}

    if issubclass(cls, Enum):
        for name, member in cls.__members__.items():
            attrs[name] = _resolve_value(member.value, transform)

    for name, attr in vars(cls).items():
        if name.startswith("_") or name in attrs:
            continue
        if isinstance(attr, (type, *_DECLARATIONS)):
            attrs[name] = _resolve_value(attr, transform)

    return SimpleNamespace(**attrs)


def _resolve_module(module, transform: ScriptTransform) -> dict[str, object]:
    attrs: dict[str, object] = {}
    for name, value in vars(module).items():
        if name.startswith("_"):
            continue
        if isinstance(value, type):
            if value.__module__ != module.__name__:
                continue
        elif not isinstance(value, _DECLARATIONS):
            continue
        attrs[name] = _resolve_value(value, transform)
    return attrs


def resolve_locations(transform: ScriptTransform) -> SimpleNamespace:
    """Resolve every declared location once, for one script transform.

    Returns a flat namespace mirroring the location tables, e.g.
    ``locations.SearchPattern.EQUIPMENT.GRID`` or
    ``locations.StudentInfo.BUTTONS.NEXT`` - plain ``Region`` / ``Location``
    values, no lazy targets, no global state.
    """
    resolved: dict[str, object] = {}

    for module in _LOCATION_MODULES:
        for name, value in _resolve_module(module, transform).items():
            if name in resolved:
                raise ValueError(
                    f"Duplicate location name {name!r} in {module.__name__}"
                )
            resolved[name] = value

    return SimpleNamespace(**resolved)


@dataclass(frozen=True)
class ScriptSpace:
    """Everything script-space for one connected screen.

    ``transform`` converts script coordinates to device pixels;
    ``locations`` is the resolved location table for that transform.
    Immutable: create a new one when the screen size changes.
    """

    transform: ScriptTransform
    locations: SimpleNamespace

    @classmethod
    def resolve(cls, transform: ScriptTransform) -> "ScriptSpace":
        return cls(transform, resolve_locations(transform))

    @classmethod
    def for_screen(cls, screen_size: Size) -> "ScriptSpace":
        return cls.resolve(ScriptTransform.for_screen(screen_size))
