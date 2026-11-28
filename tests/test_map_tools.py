"""Tests for the printed-map converter (no image needed)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).parents[1] / "tools"))

from map_to_world import build, components  # noqa: E402

from tirnanog.world.loader import world_from_dict  # noqa: E402


def test_slightly_misaligned_crossing_is_snapped_into_a_junction():
    # A vertical road that stops 4 px short of a horizontal one, drawn by hand.
    roads = {"horizontal": [[470.0, 300.0, 900.0]],
             "vertical": [[600.0, 474.0, 700.0]],
             "doors": []}
    world = build(roads)
    assert components(world["paths"]) == [2]
    w = world_from_dict(world)
    gate = w.gateway
    assert w.paths.contains(gate)
    assert any(w.paths.is_junction(n) for n in w.paths.nodes)
