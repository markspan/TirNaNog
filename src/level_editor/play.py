"""Play from here: run the game on the map being edited, from a chosen point.

The editor writes the map to a scratch file and starts
``python -m tirnanog --map FILE --start X,Y`` in a process of its own, so
the game gets its own window and a crash or a quit leaves the editor
untouched. :func:`start_simulation` does the same headless, which is how
the tests play an edited map.
"""

from __future__ import annotations

import copy
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from tirnanog.config import DEFAULT, Settings
from tirnanog.game import Simulation
from tirnanog.geometry import Facing, Vec2
from tirnanog.world.loader import world_from_dict

from .document import MapDocument


def start_simulation(doc: MapDocument, at: tuple[float, float] | None = None,
                     camera: Facing | None = None, seed: int | None = 1,
                     settings: Settings = DEFAULT) -> Simulation:
    """A headless game of the edited map, the hero on the road nearest
    ``at`` (default: the gateway). Raises ``ValueError`` for a map the
    game would refuse."""
    world = world_from_dict(copy.deepcopy(doc.data))
    sim = Simulation(world, seed=seed, settings=settings,
                     save_dir=Path(tempfile.gettempdir()) / "tirnanog-editor-saves")
    if at is not None:
        sim.place_hero(Vec2(*at), camera)
    return sim


def play_command(map_path: Path, at: tuple[float, float] | None = None,
                 camera: Facing | None = None, assets: Path | None = None) -> list[str]:
    """The command line that plays ``map_path`` from ``at``."""
    cmd = [sys.executable, "-m", "tirnanog", "--map", str(map_path)]
    if at is not None:
        cmd += ["--start", f"{at[0]},{at[1]}"]
    if camera is not None:
        cmd += ["--facing", camera.letter]
    if assets is not None:
        cmd += ["--assets", str(assets)]
    return cmd


def scratch_path() -> Path:
    """Where the map to play is written."""
    folder = Path(tempfile.gettempdir()) / "tirnanog-editor"
    folder.mkdir(exist_ok=True)
    return folder / "play.json"


def launch(doc: MapDocument, at: tuple[float, float] | None = None,
           camera: Facing | None = None, assets: Path | None = None) -> subprocess.Popen:
    """Check the map, write it out and start the game on it.

    Raises ``ValueError`` (with the validator's list) for a map the game
    would refuse, before anything is started.
    """
    world_from_dict(copy.deepcopy(doc.data))
    path = scratch_path()
    path.write_text(doc.to_json(), "utf-8")
    src = Path(__file__).resolve().parents[1]       # .../src, for an uninstalled checkout
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(p for p in (str(src), env.get("PYTHONPATH")) if p)
    return subprocess.Popen(play_command(path, at, camera, assets), env=env)
