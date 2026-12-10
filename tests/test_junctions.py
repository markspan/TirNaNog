"""Road ends meet the road they join instead of overshooting it."""

from __future__ import annotations

from tirnanog.original.records import JUNCTION_MARGIN, Road, meet_at_junctions


def test_overshooting_ends_move_onto_the_crossing_axis():
    crossing = [Road(17, 0, 100), Road(77, 0, 100)]          # north-south roads
    road = Road(50, 17 - JUNCTION_MARGIN, 77 + JUNCTION_MARGIN)
    assert meet_at_junctions([road], crossing) == [Road(50, 17, 77)]


def test_border_and_dead_ends_are_kept():
    crossing = [Road(17, 0, 100)]
    assert meet_at_junctions([Road(50, 0, 255)], crossing) == [Road(50, 0, 255)]
    assert meet_at_junctions([Road(50, 40, 60)], crossing) == [Road(50, 40, 60)]


def test_end_only_moves_when_the_crossing_road_reaches_this_road():
    short = [Road(17, 0, 30)]                                # stops before v = 50
    assert meet_at_junctions([Road(50, 15, 79)], short) == [Road(50, 15, 79)]


def test_reversed_extent_keeps_its_order():
    crossing = [Road(17, 0, 100), Road(77, 0, 100)]
    assert meet_at_junctions([Road(50, 79, 15)], crossing) == [Road(50, 77, 17)]


def test_drawn_roads_get_the_overhang_back_at_junctions_only():
    from tirnanog.geometry import Vec2
    from tirnanog.world.paths import JUNCTION_OVERHANG, Segment, with_overhang

    o = JUNCTION_OVERHANG
    cross = Segment(Vec2(10, -5), Vec2(10, 5))           # north-south road at x = 10
    tee = Segment(Vec2(0, 0), Vec2(10, 0))               # ends on it: a T-junction
    dead = Segment(Vec2(10, 3), Vec2(14, 3))             # starts on it, dead end at 14
    out = {(s.a.x, s.a.y, s.b.x, s.b.y) for s in with_overhang([cross, tee, dead])}
    assert (0, 0, 10 + o, 0) in out                       # junction end: overhang; dead end at 0 kept
    assert (10 - o, 3, 14, 3) in out                      # junction end: overhang; dead end at 14 kept
    assert (10, -5, 10, 5) in out                         # ends meet no crossing road: unchanged


def test_extracted_world_draws_the_taps_stored_roads():
    """The rebuilt overhang must equal the road table exactly."""
    import os
    from pathlib import Path

    import pytest
    tap = os.environ.get("TNN_TAP")
    if not tap:
        pytest.skip("set TNN_TAP to your TIRNANOG.TAP to run")
    import tirnanog.original.records as R
    from tirnanog.original.builder import build
    from tirnanog.original.memory import Memory
    from tirnanog.world.loader import world_from_dict
    from tirnanog.world.paths import with_overhang

    mem = Memory.from_tap(Path(tap))
    def key(s):
        return (round(min(s.a.x, s.b.x), 6), round(min(s.a.y, s.b.y), 6),
                         round(max(s.a.x, s.b.x), 6), round(max(s.a.y, s.b.y), 6))
    drawn = sorted(map(key, with_overhang(world_from_dict(build(mem)[0]).segments)))
    original, R.meet_at_junctions = R.meet_at_junctions, lambda roads, crossing: list(roads)
    try:
        stored = sorted(map(key, world_from_dict(build(mem)[0]).segments))
    finally:
        R.meet_at_junctions = original
    assert drawn == stored
