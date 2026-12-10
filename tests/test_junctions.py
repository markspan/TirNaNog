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
