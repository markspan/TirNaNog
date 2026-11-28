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


def _door_world(door: dict):
    from tirnanog.world.loader import world_from_dict
    return world_from_dict({
        "gateway": {"pos": [0, 0], "facing": "N"},
        "paths": [[[-5, 0], [5, 0]], [[100, -5], [100, 5]], [[200, 0], [210, 0]]],
        "doors": [door]})


def _walk_through(world, screen_dir: int):
    from tirnanog.events import EventBus
    from tirnanog.geometry import Facing
    from tirnanog.systems.movement import MovementSystem
    hero, door = world.hero, next(iter(world.doors.values()))
    hero.pos = door.pos
    hero.camera = next(f for f in Facing
                       if (f.right if screen_dir > 0 else f.left) == door.direction)
    hero.heading = door.direction
    move = MovementSystem(world, EventBus())
    for _ in range(50):
        move.update(0.02, screen_dir)
        if hero.pos == door.target:
            break
    return hero


def test_area_door_keeps_the_screen_direction_and_turns_the_camera():
    from tirnanog.geometry import Facing
    door = {"id": "d", "pos": [0, 0], "direction": "N", "target": [100, 0],
            "target_facing": "W"}            # walking right: arrive heading north
    hero = _walk_through(_door_world(door), +1)
    assert (hero.camera, hero.heading) == (Facing.WEST, Facing.NORTH)
    hero = _walk_through(_door_world(door), -1)
    assert (hero.camera, hero.heading) == (Facing.EAST, Facing.NORTH)   # still walking left


def test_corridor_door_keeps_the_camera():
    from tirnanog.geometry import Facing
    door = {"id": "d", "pos": [0, 0], "direction": "N", "target": [200, 0],
            "exit_heading": "E"}
    hero = _walk_through(_door_world(door), -1)
    assert hero.heading == Facing.EAST and hero.heading == hero.camera.left
