"""Headless tests for geometry, paths, movement, combat, quests and saves."""

from __future__ import annotations

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pytest

from tirnanog.config import DEFAULT
from tirnanog.input import Action
from tirnanog.game import Simulation
from tirnanog.geometry import Facing, Vec2
from tirnanog.input import InputState
from tirnanog.render.projection import clip_depth, project
from tirnanog.save import restore, snapshot
from tirnanog.world.loader import load_world
from tirnanog.world.paths import PathNetwork, Segment


# ------------------------------------------------------------------ helpers
def sim(seed: int = 1) -> Simulation:
    s = Simulation(load_world(), seed=seed)
    # Isolate rules from wandering AI: drop hostiles, root the harper.
    s.world.creatures = {k: c for k, c in s.world.creatures.items() if not c.hostile}
    for c in s.world.creatures.values():
        c.speed = 0.0
    return s


def walk_to(s: Simulation, target: Vec2, max_steps: int = 5000) -> None:
    """Walk the hero in a straight line to ``target`` on his current axis."""
    hero = s.world.hero
    for _ in range(max_steps):
        if hero.pos.distance(target) < 1e-6:
            return
        rel = target - hero.pos
        right = hero.camera.right.vector
        lateral = rel.dot(right)
        if abs(lateral) < 1e-6:
            s.handle(Action.ROTATE_RIGHT)   # target is along the depth axis
            continue
        dt = min(1 / 50, abs(lateral) / 2.5)
        s.step(dt, InputState(held={Action.WALK_RIGHT if lateral > 0 else Action.WALK_LEFT}))
    raise AssertionError(f"could not reach {target}, stuck at {hero.pos}")


def route(s: Simulation, *points: tuple[float, float]) -> None:
    for p in points:
        walk_to(s, Vec2(*p))


def through(s: Simulation, key: Action, limit: float = 3.0) -> None:
    """Walk ``key`` until the hero has gone through a door."""
    hero, t, found = s.world.hero, 0.0, False
    while t < limit:
        s.step(0.02, InputState(held={key}))
        t += 0.02
        found = found or hero.entering is not None
        if found and hero.entering is None:
            return
    raise AssertionError(f"no door gone through, at {hero.pos}")


# ------------------------------------------------------------------ geometry
def test_facing_rotation_and_right():
    assert Facing.NORTH.right is Facing.EAST
    assert Facing.WEST.rotated(1) is Facing.NORTH
    assert Facing.parse("s") is Facing.SOUTH


# ------------------------------------------------------------------ paths
def test_collinear_segments_merge_and_crossings_are_nodes():
    net = PathNetwork([Segment(Vec2(0, 0), Vec2(5, 0)), Segment(Vec2(5, 0), Vec2(10, 0)),
                       Segment(Vec2(3, -2), Vec2(3, 2))])
    assert net.travel_limit(Vec2(1, 0), Facing.EAST) == pytest.approx(9)
    assert Vec2(3, 0) in net.nodes
    assert net.is_junction(Vec2(3, 0))
    assert net.distance_to_next_node(Vec2(0, 0), Facing.EAST) == pytest.approx(3)


def test_non_axis_aligned_segment_rejected():
    with pytest.raises(ValueError):
        Segment(Vec2(0, 0), Vec2(1, 1))


# ------------------------------------------------------------------ projection
def test_hero_projects_to_centre_of_path():
    pr = project(Vec2(3, 4), Vec2(3, 4), Facing.NORTH)
    assert (pr.x, pr.scale) == (128, 1.0)


def test_clip_depth_cuts_far_part():
    a, b = clip_depth(Vec2(0, 0), Vec2(0, 50), Vec2(0, 0), Facing.NORTH)
    assert b.y == pytest.approx(10)


# ------------------------------------------------------------------ movement
def test_hero_confined_to_path_end():
    s = sim()
    s.step(100.0, InputState(held={Action.WALK_LEFT}))   # huge dt
    assert s.world.hero.pos == Vec2(-20, 0)


def test_rotation_snaps_to_junction_and_turns():
    s = sim()
    s.world.hero.pos = Vec2(9.8, 0)
    s.handle(Action.ROTATE_LEFT)                         # camera W: right is N
    assert s.world.hero.pos == Vec2(10, 0)
    s.step(1.0, InputState(held={Action.WALK_RIGHT}))
    assert s.world.hero.pos.x == 10 and s.world.hero.pos.y > 0


def test_a_door_is_found_a_unit_ahead_and_gone_through_after_half_a_stride():
    s = sim()
    w, hero = s.world, s.world.hero
    door = w.doors["hut_out"]                            # at (100, 0), leading west
    hero.pos, hero.camera, hero.heading = Vec2(101, 0), Facing.NORTH, Facing.WEST
    s.step(0.02, InputState(held={Action.WALK_LEFT}))
    assert hero.entering == door.id                      # found within a unit
    s.step(0.02, InputState())                           # keys no longer matter
    assert hero.walking and hero.pos.x < 101
    for _ in range(40):
        s.step(0.02, InputState())
        if hero.vanished_for > 0:
            break
    assert hero.stride % 7 == 0 and hero.pos.x > door.pos.x
    s.step(DEFAULT.loop_time, InputState())
    assert hero.pos == door.target and hero.entering is None


def test_a_hero_setting_off_from_a_doorway_is_through_after_three_steps():
    s = sim()
    hero = s.world.hero
    door = s.world.doors["hut_in"]                       # at (5, 0), leading north
    hero.pos, hero.camera, hero.heading, hero.stride = door.pos, Facing.WEST, Facing.EAST, 2.6
    for _ in range(40):
        s.step(0.02, InputState(held={Action.WALK_RIGHT}))
        if hero.vanished_for > 0:
            break
    assert hero.pos == door.pos + Facing.NORTH.vector * (3 / 8)


def test_locked_door_needs_key():
    s = sim()
    route(s, (10, 0), (10, -12), (20, -12))
    s.step(0.5, InputState(held={Action.WALK_RIGHT}))
    assert s.world.doors["vault_in"].locked


# ------------------------------------------------------------------ full quest
def test_complete_seal_quest_scripted():
    s = sim()
    w = s.world

    def take(): s.handle(Action.PICK_UP)

    def drop_named(item_id):
        w.hero.selected = w.hero.pockets.index(item_id)
        s.handle(Action.DROP)

    route(s, (-18, 0)); take()                                   # seal 1
    route(s, (-10, 0), (-10, 15)); take()                        # key
    route(s, (-10, 0), (10, 0), (10, -11)); take()               # honeycomb
    route(s, (10, 0), (-10, 0), (-10, 8))
    drop_named("honeycomb")                                      # persuade harper
    take()                                                       # seal 3
    route(s, (-10, 0), (5, 0))
    s.world.hero.camera = Facing.WEST                            # door to the N is on screen-right
    through(s, Action.WALK_RIGHT)                                # enter hut
    assert w.hero.pos == Vec2(100, 0)
    route(s, (111, 0)); take()                                   # seal 2
    route(s, (101, 0))                                           # a unit short of the door
    through(s, Action.WALK_LEFT)                                 # leave hut
    assert w.hero.pos == Vec2(5, 0)
    assert "iron_key" in w.hero.pockets
    route(s, (10, 0), (10, -12), (20, -12))
    w.hero.camera = Facing.NORTH                                 # vault door is screen-right
    s.step(0.1, InputState(held={Action.WALK_RIGHT}))            # unlock
    through(s, Action.WALK_RIGHT)                                # enter vault
    assert w.hero.pos == Vec2(200, 0)
    assert len(w.hero.pockets) == 4
    drop_named("iron_key")                                       # pockets are full
    route(s, (205, 0)); take()                                   # seal 4
    route(s, (201, 0)); w.hero.camera = Facing.NORTH; through(s, Action.WALK_LEFT)
    route(s, (10, -12), (10, 0), (0, 0))
    for sid in [p for p in list(w.hero.pockets) if "seal" in w.items[p].tags]:
        drop_named(sid)
    assert s.won


# ------------------------------------------------------------------ combat
def test_dissipation_drops_everything_and_returns_to_gateway():
    s = sim()
    route(s, (-18, 0)); s.handle(Action.PICK_UP)
    s.world.hero.shade = 0.0
    s.step(1 / 50, InputState())
    assert not s.world.hero.pockets and s.world.items["seal_1"].pos == Vec2(-18, 0)
    assert s.world.hero.pos == Vec2(-18, 0) and s.world.hero.busy    # lies there a while
    s.step(DEFAULT.respawn_time, InputState())
    assert s.world.hero.pos == Vec2(0, 0) and not s.world.hero.busy


# ------------------------------------------------------------------ saves
def test_save_roundtrip():
    s = sim()
    route(s, (-18, 0)); s.handle(Action.PICK_UP)
    data = snapshot(s.world)
    fresh = load_world()
    restore(fresh, data)
    assert fresh.hero.pockets == ["seal_1"] and fresh.hero.pos == Vec2(-18, 0)


def test_ai_runs_without_leaving_paths():
    s = Simulation(load_world(), seed=42)
    for _ in range(3000):
        s.step(1 / 50, InputState())
    for c in s.world.creatures.values():
        assert s.world.paths.contains(c.pos), c.id
