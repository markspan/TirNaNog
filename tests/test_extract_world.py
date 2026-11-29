"""Tests for the binary road/door decoder (synthetic data; TAP test is opt-in)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

from tirnanog.original.checks import border_check as check  # noqa: E402
from tirnanog.original.frames import Frame, grid_layout, snap  # noqa: E402
from tirnanog.original.records import Area, Road  # noqa: E402

TAP = os.environ.get("TNN_TAP")


def test_frame_rotation_turns_local_north_clockwise():
    f0, f1 = Frame((0, 0), 0), Frame((0, 0), 1)
    # Local "north" is decreasing v. Unrotated it points up, rotated once east.
    (x0, y0), (x1, y1) = f0.raw(127.5, 0), f0.raw(127.5, 255)
    assert x0 == x1 and y0 > y1
    (x0, y0), (x1, y1) = f1.raw(127.5, 0), f1.raw(127.5, 255)
    assert y0 == y1 and x0 > x1
    assert f1.facing(0) == "E" and f1.facing(3) == "N"


def test_grid_layout_uses_rotated_exits():
    # 1's north side leads to 2. Area 2 is rotated once, so the way back
    # south is its local side 1 ((1 + 1) & 3 = 2), and its local side 2
    # ((2 + 1) & 3 = 3) is true west, where area 3 must appear.
    areas = {1: Area(1, neighbours=[2, 0, 0, 0]),
             2: Area(2, neighbours=[0, 1, 3, 0], rot=1),
             3: Area(3)}
    assert grid_layout(areas) == {1: (0, 0), 2: (0, 1), 3: (-1, 1)}


def test_border_check_matches_roads_across_areas():
    # Two areas side by side, an east-west road crossing the shared border.
    areas = {1: Area(1, neighbours=[0, 2, 0, 0], ew=[Road(100, 10, 255)]),
             2: Area(2, neighbours=[0, 0, 0, 1], ew=[Road(100, 0, 90)])}
    grid = grid_layout(areas)
    assert grid == {1: (0, 0), 2: (1, 0)}
    assert check(areas, grid) == {"border_road_ends_matched": 2, "unmatched": 0}
    areas[2].ew = [Road(140, 0, 90)]          # misaligned: must be reported
    assert check(areas, grid)["unmatched"] == 2


def test_snap_pulls_door_onto_nearest_road():
    area = Area(0, ew=[Road(50, 50, 98)], ns=[Road(120, 0, 40)])
    assert snap(area, 70, 46) == (70, 50, 4)
    assert snap(area, 124, 20) == (120, 20, 4)


def test_turned_areas_flip_about_127_and_border_roads_reach_the_border():
    # The original turns u into 254 - u (Central Plain u 154 -> Lon Liath v 354).
    f1 = Frame((0, 0), 1)
    assert f1.raw(10, 77)[0] == 254 - 77
    # A road of a turned area ending on the border reaches the square's edge.
    (x0, y0), (x1, y1) = f1.road(100, 0, 40, east_west=True)
    assert y0 == 255.5 / 4 and y1 == (254 - 40) / 4


@pytest.mark.skipif(not TAP, reason="set TNN_TAP to your TIRNANOG.TAP to run")
def test_decoded_world_from_tap_is_consistent_and_loads():
    from tirnanog.original.builder import build
    from tirnanog.original.memory import Memory
    from tirnanog.world.loader import world_from_dict

    world, report = build(Memory.from_tap(Path(TAP)))
    assert report["check"] == {"border_road_ends_matched": 24, "unmatched": 0,
                               "door_snap_max_half_units": report["check"]["door_snap_max_half_units"],
                               "door_snaps_over_8": 0}
    grid = {a["name"]: list(a["grid"]) for a in report["areas"] if a["grid"]}
    assert grid["central plain"] == [0, 0] and grid["badhelm"] == [-1, 1]
    assert grid["glasmarsh"] == [1, -1]
    names = {i["name"] for i in world["items"]}
    assert {"DAISY", "HONEYCOMB", "LUGHS SPEAR", "FEATHER"} <= names
    w = world_from_dict(world)
    assert w.paths.contains(w.gateway)


@pytest.mark.skipif(not TAP, reason="set TNN_TAP to your TIRNANOG.TAP to run")
def test_actions_and_their_gifts_come_from_the_tap():
    from collections import Counter

    from tirnanog.original.builder import build
    from tirnanog.original.memory import Memory

    world, _ = build(Memory.from_tap(Path(TAP)))
    kinds = Counter(a["kind"] for a in world["actions"])
    assert kinds["wight"] == 6 and kinds["cave_face"] == 2 and kinds["seal"] == 1
    seal = next(a for a in world["actions"] if a["kind"] == "seal")
    assert "".join(s["letter"] for s in seal["stamps"]) == "ogam"
    wards = {a["ward_gfx"] for a in world["actions"] if a["kind"] == "wight"}
    assert wards <= {0x29, 0x2A, 0x2B, 0x2C, 0x2F}          # the gems
    hidden = {i["name"] for i in world["items"] if "pos" not in i}
    assert {"HARP", "NUADAS SWORD", "TORC", "STONE OF FAL", "CALUMS HAMMER"} <= hidden
    assert world["combine"]["into"] == "torc" and world["oracle_area"] == "CNOC SUIL"
    forest = next(c for c in world["creatures"] if c["id"] == "sidhe_forest_of_cern")
    assert forest["leads"]["charm"] == "charm"
