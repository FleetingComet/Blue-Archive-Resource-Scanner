"""Per-server UI templates: lookup by name, match in a screenshot.

Templates are script-space PNGs cut from client screenshots, stored under
``assets/images/templates/`` in three kinds of folder:

- ``<server>/`` (``global/``, ``jp/``, ...) - art that differs per server,
  e.g. screen titles. Only differing files need a copy.
- ``global/`` is the default server and the fallback for every other
  server (the role ``En/`` plays in FGA), so a missing ``jp/`` copy still
  resolves to the global art.
- ``common/`` - art identical on every server (button icons, ``MAX``),
  stored once, resolved last so a server copy can still override it.

Resolution order is ``global/<language>`` (Global only), then
``<server>``, ``global``, and ``common``.

Templates are decoded and scaled through the artwork cache
(:func:`load_artwork`), keyed by path, mtime and scale, so a server change
needs no cache clearing - the next lookup simply resolves elsewhere.
"""

from collections.abc import Mapping
from pathlib import Path
from typing import TypeVar

import numpy as np

from src.core.area import Region
from src.core.image import crop_image
from src.core.paths import Path_Config
from src.core.script_transform import ScriptTransform
from src.utils.log import get_logger
from src.utils.matching.artwork import load_artwork
from src.utils.matching.template import TemplateMatch, best_match

logger = get_logger("templates")

K = TypeVar("K")
DEFAULT_SERVER = "global"
COMMON = "common"

# Names already reported missing, so a missing template warns once per run
# instead of on every screenshot.
_warned_missing: set[tuple[str, str]] = set()


def _server_name(server: str | None) -> str:
    if server is not None:
        return str(getattr(server, "value", server)).lower()
    # Imported late: Config is a process singleton other modules may still
    # be building when this module is imported.
    from src.core.config import Config

    return Config.settings.server.value


def resolve(name: str | Path, server: str | None = None) -> Path | None:
    """Path of template ``name`` for ``server``, or None when it exists nowhere.

    ``name`` is relative to the templates folder (``"screens/students.png"``,
    ``"buttons/menu.png"``). Global language overrides are tried first,
    followed by the server, global, and common folders.
    """
    rel = Path(name)
    server_name = _server_name(server)
    folders = []
    if server_name == DEFAULT_SERVER:
        from src.constants.game_language import GLOBAL_LANGUAGE_LABELS
        from src.core.config import Config

        language = Config.settings.language
        if language in GLOBAL_LANGUAGE_LABELS and language != "en":
            folders.append(Path(DEFAULT_SERVER) / language)
    for folder in (Path(server_name), Path(DEFAULT_SERVER), Path(COMMON)):
        if folder not in folders:
            folders.append(folder)
    for folder in folders:
        path = Path_Config.TEMPLATES_DIR / folder / rel
        if path.is_file():
            return path
    key = (str(folders[0]), str(rel))
    if key not in _warned_missing:
        _warned_missing.add(key)
        logger.warning(
            f"Template {rel} not found for server {folders[0]!r} "
            "(global/common fallback also missing)"
        )
    return None


def _load(
    name: str | Path, server: str | None, scale: float
) -> tuple[np.ndarray, np.ndarray | None] | None:
    path = resolve(name, server)
    if path is None:
        return None
    loaded = load_artwork(path, scale)
    if loaded is None:
        return None
    image, mask = loaded
    # A fully opaque alpha channel carries no shape information; dropping
    # it lets matching use the faster unmasked path.
    if mask is not None and int(mask.min()) == 255:
        mask = None
    return image, mask


def score(
    image: np.ndarray,
    name: str | Path,
    *,
    scale: float = 1.0,
    server: str | None = None,
) -> TemplateMatch:
    """Best match of template ``name`` anywhere in ``image``.

    ``image`` is in device pixels and templates are authored in script
    space, so ``scale`` is the session transform's scale (device pixels
    per script pixel). The match location is measured in ``image`` pixels.
    """
    loaded = _load(name, server, scale)
    if loaded is None:
        return TemplateMatch(-1.0, scale, None, (0, 0))
    template, mask = loaded
    return best_match(image, template, mask, scales=(1.0,))


def find(
    image: np.ndarray,
    name: str | Path,
    *,
    scale: float = 1.0,
    threshold: float = 0.8,
    server: str | None = None,
) -> Region | None:
    """Where template ``name`` sits in ``image``, or None below ``threshold``."""
    match = score(image, name, scale=scale, server=server)
    logger.debug(
        f"template {Path(name).name}: score={match.score:.4f} (threshold={threshold})"
    )
    if match.location is None or match.score < threshold:
        return None
    return Region(match.location[0], match.location[1], match.size[0], match.size[1])


def find_in_region(
    image: np.ndarray,
    name: str | Path,
    region: Region,
    transform: ScriptTransform,
    *,
    threshold: float = 0.8,
    server: str | None = None,
) -> Region | None:
    """Find template ``name`` inside ``region``, in screenshot (device) pixels."""
    crop = crop_image(image, region, transform)
    found = find(crop, name, scale=transform.scale, threshold=threshold, server=server)
    if found is None:
        return None
    origin = transform.to_device_region(region)
    return Region(origin.x + found.x, origin.y + found.y, found.width, found.height)


def check(
    image: np.ndarray,
    name: str | Path,
    *,
    scale: float = 1.0,
    threshold: float = 0.8,
    server: str | None = None,
) -> bool:
    """True when template ``name`` is found anywhere in ``image``."""
    return (
        find(image, name, scale=scale, threshold=threshold, server=server) is not None
    )


def check_in_region(
    image: np.ndarray,
    name: str | Path,
    region: Region,
    transform: ScriptTransform,
    *,
    threshold: float = 0.8,
    server: str | None = None,
) -> bool:
    """True when template ``name`` is found inside ``region``."""
    return (
        find_in_region(
            image, name, region, transform, threshold=threshold, server=server
        )
        is not None
    )


def best_of[K](
    image: np.ndarray,
    candidates: Mapping[K, str | Path],
    *,
    scale: float = 1.0,
    threshold: float = 0.75,
    margin: float = 0.05,
    server: str | None = None,
) -> tuple[K, float, float] | None:
    """The candidate whose template scores highest in ``image``.

    Returns ``(winner, winner_score, runner_up_score)``, or None when no
    candidate resolves, the winner is below ``threshold``, or it beats the
    runner-up by less than ``margin`` - the caller then falls back (e.g.
    to OCR) instead of trusting a coin flip.
    """
    scored: list[tuple[float, K]] = []
    for key, name in candidates.items():
        match = score(image, name, scale=scale, server=server)
        if match.location is not None:
            scored.append((match.score, key))
            logger.debug(f"best_of {Path(name).name}: score={match.score:.4f}")
    if not scored:
        return None
    scored.sort(reverse=True)
    winner_score, winner = scored[0]
    runner_up = scored[1][0] if len(scored) > 1 else -1.0
    if winner_score < threshold or winner_score - runner_up < margin:
        logger.debug(
            f"best_of: winner={winner!r} score={winner_score:.4f} "
            f"runner_up={runner_up:.4f} - undecided"
        )
        return None
    return winner, winner_score, runner_up
