from pathlib import Path

import pytest

from src.core.area import Size
from src.core.paths import Path_Config
from src.locations.space import ScriptSpace


@pytest.fixture
def path_config(tmp_path, monkeypatch):
    """Rebase the global ``Path_Config`` onto a per-test ``tmp_path``.

    Every path attribute keeps its relative location (e.g.
    ``assets/data/items_processed.json``) but resolves under ``tmp_path``, so
    processors and other consumers that read ``Path_Config.<attr>`` read and
    write inside the sandbox. Parent directories are created up front.
    """
    root = Path_Config.PROJECT_ROOT

    for name, value in list(vars(Path_Config).items()):
        if name == "PROJECT_ROOT" or not isinstance(value, Path):
            continue
        target = tmp_path / value.relative_to(root)
        target.parent.mkdir(parents=True, exist_ok=True)
        monkeypatch.setattr(Path_Config, name, target)

    monkeypatch.setattr(Path_Config, "PROJECT_ROOT", tmp_path)
    return Path_Config


@pytest.fixture
def set_game_area():
    """Resolve a ``ScriptSpace`` for a given device resolution.

    Region lookups are in 1280x720 script space, so screenshot tests call this
    with the width/height of the image under test and pass the result to the
    worker.
    """

    def _set(width: int, height: int) -> ScriptSpace:
        return ScriptSpace.for_screen(Size(width, height))

    return _set
