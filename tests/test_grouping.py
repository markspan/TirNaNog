"""The shared helpers: union-find grouping and segment geometry."""

from __future__ import annotations

from tirnanog.geometry import Facing, Vec2
from tirnanog.grouping import DisjointSet, connected_groups
from tirnanog.world.paths import PathNetwork, Segment


def test_disjoint_set_joins_transitively():
    sets = DisjointSet(5)
    sets.union(0, 3)
    sets.union(3, 4)
    assert sets.find(0) == sets.find(4) != sets.find(1)
    assert sets.groups() == [[0, 3, 4], [1], [2]]


def test_connected_groups_tests_each_pair_once_at_most():
    asked: list[tuple[int, int]] = []

    def linked(i: int, j: int) -> bool:
        asked.append((i, j))
        return j == i + 1

    assert connected_groups(4, linked) == [[0, 1, 2, 3]]
    assert len(asked) == len(set(asked)) and all(i < j for i, j in asked)


def test_segment_distance_and_touch():
    s = Segment(Vec2(0, 0), Vec2(4, 0))
    assert s.closest_point(Vec2(6, 3)) == Vec2(4, 0)
    assert s.distance(Vec2(2, -3)) == 3
    assert s.touches(Segment(Vec2(2, 0), Vec2(2, 5)))
    assert s.touches(Segment(Vec2(4, 0), Vec2(4, 1)))          # meeting end to end
    assert not s.touches(Segment(Vec2(5, 0), Vec2(5, 1)))


def test_straight_way_needs_unbroken_road_within_reach():
    net = PathNetwork([Segment(Vec2(0, 0), Vec2(10, 0)), Segment(Vec2(12, 0), Vec2(20, 0))])
    assert net.straight_way(Vec2(2, 0), Vec2(8, 0)) is Facing.EAST
    assert net.straight_way(Vec2(8, 0), Vec2(2, 0)) is Facing.WEST
    assert net.straight_way(Vec2(2, 0), Vec2(8, 0), reach=5) is None
    assert net.straight_way(Vec2(8, 0), Vec2(14, 0)) is None     # a gap in the road
    assert net.straight_way(Vec2(2, 0), Vec2(2, 0)) is None
