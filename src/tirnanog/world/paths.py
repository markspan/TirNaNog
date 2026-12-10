"""The road network: where the hero and the creatures may stand.

In the original every mobile thing is confined to roads. The network is a
set of axis-aligned segments, merged per line into disjoint intervals, so
the questions movement asks are cheap:

* how far can I travel from point P in direction D before the road ends?
* which directions can I leave P in (is it a junction)?
* where is the next node (crossing, road end, door) along my way?

Collinear segments that touch are merged, so walking straight through a
crossroads is seamless, exactly like the original. Nodes are the places a
walker may stop or turn: interval ends, crossings and doors.
"""

from __future__ import annotations

import itertools
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Protocol

from ..geometry import STEP, Facing, Vec2

EPS = 1e-6
"""Tolerance for "on the same line" and "at the same point"."""

_KEY_DIGITS = 6

Edge = tuple[Facing, Vec2, float]
"""One step in the node graph: (direction, next node, distance to it)."""


def _key(v: float) -> float:
    """Hashable line key, robust against tiny float drift."""
    return round(v, _KEY_DIGITS)


@dataclass(frozen=True, slots=True)
class Segment:
    """Axis-aligned road segment between two points."""

    a: Vec2
    b: Vec2

    def __post_init__(self) -> None:
        """Reject diagonal segments: every road runs east-west or north-south."""
        if abs(self.a.x - self.b.x) > EPS and abs(self.a.y - self.b.y) > EPS:
            raise ValueError(f"Segment {self} is not axis-aligned")

    @property
    def is_horizontal(self) -> bool:
        """True for an east-west segment."""
        return abs(self.a.y - self.b.y) <= EPS

    def closest_point(self, p: Vec2) -> Vec2:
        """The point of the segment nearest ``p``."""
        lo_x, hi_x = sorted((self.a.x, self.b.x))
        lo_y, hi_y = sorted((self.a.y, self.b.y))
        return Vec2(min(max(p.x, lo_x), hi_x), min(max(p.y, lo_y), hi_y))

    def distance(self, p: Vec2) -> float:
        """How far ``p`` is from the segment."""
        return self.closest_point(p).distance(p)

    def touches(self, other: Segment, eps: float = EPS) -> bool:
        """True if the two segments share a point (cross, meet or overlap)."""
        return (min(self.a.x, self.b.x) <= max(other.a.x, other.b.x) + eps
                and min(other.a.x, other.b.x) <= max(self.a.x, self.b.x) + eps
                and min(self.a.y, self.b.y) <= max(other.a.y, other.b.y) + eps
                and min(other.a.y, other.b.y) <= max(self.a.y, self.b.y) + eps)


JUNCTION_OVERHANG = 0.5       # world units a road is drawn past a junction


def with_overhang(segments: Iterable[Segment],
                  overhang: float = JUNCTION_OVERHANG) -> list[Segment]:
    """The roads as the original's stage routine draws them.

    The original stores every road half a world unit longer at each end
    that meets a crossing road: that is the width its stage routine needs
    for the road outline and the side-road wedges. The engine walks the
    trimmed roads (ends on the junction, see
    ``original.records.meet_at_junctions``); this puts the overhang back
    for drawing. In the TAP every junction end has it and no other end
    does, so the original's extents come back exactly. Dead ends and ends
    on an area border meet no crossing road and are left as they are.
    """
    segs = list(segments)

    def meets_crossing(p: Vec2, horizontal: bool) -> bool:
        """True if ``p`` lies on a segment crossing a ``horizontal`` one."""
        for c in segs:
            if c.is_horizontal == horizontal:
                continue
            if horizontal:      # crossing road runs north-south at x = c.a.x
                lo, hi = sorted((c.a.y, c.b.y))
                if abs(c.a.x - p.x) <= EPS and lo - EPS <= p.y <= hi + EPS:
                    return True
            else:
                lo, hi = sorted((c.a.x, c.b.x))
                if abs(c.a.y - p.y) <= EPS and lo - EPS <= p.x <= hi + EPS:
                    return True
        return False

    out = []
    for s in segs:
        h = s.is_horizontal
        a, b = (s.a, s.b) if (s.a.x, s.a.y) <= (s.b.x, s.b.y) else (s.b, s.a)
        step = Vec2(overhang, 0.0) if h else Vec2(0.0, overhang)
        if meets_crossing(a, h):
            a = a - step
        if meets_crossing(b, h):
            b = b + step
        out.append(Segment(a, b))
    return out


class Walker(Protocol):
    """Anything :meth:`PathNetwork.walk` can move: a creature or a Sidhe."""

    pos: Vec2
    heading: Facing
    stride: float


def _merge(intervals: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Merge overlapping or touching closed intervals."""
    merged: list[tuple[float, float]] = []
    for lo, hi in sorted(intervals):
        if merged and lo <= merged[-1][1] + EPS:
            merged[-1] = (merged[-1][0], max(merged[-1][1], hi))
        else:
            merged.append((lo, hi))
    return merged


class PathNetwork:
    """Queryable, immutable view of all walkable segments."""

    def __init__(self, segments: Iterable[Segment],
                 extra_nodes: Iterable[Vec2] = ()) -> None:
        """Index ``segments`` by line. ``extra_nodes`` marks stopping points
        that are not crossings, such as doors in the middle of a road."""
        rows: dict[float, list[tuple[float, float]]] = defaultdict(list)
        cols: dict[float, list[tuple[float, float]]] = defaultdict(list)
        self._segments: tuple[Segment, ...] = tuple(segments)
        for s in self._segments:
            if s.is_horizontal:
                rows[_key(s.a.y)].append((min(s.a.x, s.b.x), max(s.a.x, s.b.x)))
            else:
                cols[_key(s.a.x)].append((min(s.a.y, s.b.y), max(s.a.y, s.b.y)))
        # rows: y -> intervals in x; cols: x -> intervals in y
        self._rows = {k: _merge(v) for k, v in rows.items()}
        self._cols = {k: _merge(v) for k, v in cols.items()}
        self._nodes = self._compute_nodes() | frozenset(
            n for n in extra_nodes if self.contains(n))
        self._graph: dict[Vec2, list[Edge]] | None = None

    # ------------------------------------------------------------ nodes
    def _compute_nodes(self) -> frozenset[Vec2]:
        """Interval endpoints plus every row/column crossing.

        Crossings must be computed explicitly because a long road crossing
        another mid-span has no segment endpoint at the crossing.
        """
        nodes: set[Vec2] = set()
        for y, line in self._rows.items():
            for lo, hi in line:
                nodes.update((Vec2(lo, y), Vec2(hi, y)))
        for x, line in self._cols.items():
            for lo, hi in line:
                nodes.update((Vec2(x, lo), Vec2(x, hi)))
        for y, row in self._rows.items():
            for x, col in self._cols.items():
                in_row = any(lo - EPS <= x <= hi + EPS for lo, hi in row)
                in_col = any(lo - EPS <= y <= hi + EPS for lo, hi in col)
                if in_row and in_col:
                    nodes.add(Vec2(x, y))
        return frozenset(nodes)

    @property
    def nodes(self) -> frozenset[Vec2]:
        """Every place a walker may stop or turn."""
        return self._nodes

    @property
    def segments(self) -> tuple[Segment, ...]:
        """The segments the network was built from."""
        return self._segments

    @property
    def graph(self) -> dict[Vec2, list[Edge]]:
        """Node adjacency: for every node, the next node in each direction
        it can be left in, with the distance to it. Built on first use."""
        if self._graph is None:
            g: dict[Vec2, list[Edge]] = {n: [] for n in self._nodes}
            rows: dict[float, list[Vec2]] = defaultdict(list)
            cols: dict[float, list[Vec2]] = defaultdict(list)
            for n in self._nodes:
                rows[_key(n.y)].append(n)
                cols[_key(n.x)].append(n)
            for line, horizontal in ((rows, True), (cols, False)):
                for nodes in line.values():
                    nodes.sort(key=lambda n: n.x if horizontal else n.y)
                    for a, b in itertools.pairwise(nodes):
                        span = self.interval_at(a, horizontal)
                        if span is None or self.interval_at((a + b) * 0.5, horizontal) != span:
                            continue                   # a gap in the road between them
                        d = a.distance(b)
                        fwd = Facing.EAST if horizontal else Facing.NORTH
                        g[a].append((fwd, b, d))
                        g[b].append((fwd.opposite, a, d))
            self._graph = g
        return self._graph

    def nearest_node(self, p: Vec2, radius: float) -> Vec2 | None:
        """Closest node within ``radius`` of ``p`` on a line through ``p``."""
        best, best_d = None, radius
        for n in self._nodes:
            if abs(n.x - p.x) > EPS and abs(n.y - p.y) > EPS:
                continue                # only nodes reachable along our line
            d = n.distance(p)
            if d <= best_d:
                best, best_d = n, d
        return best

    def distance_to_next_node(self, p: Vec2, direction: Facing) -> float:
        """Distance to the next node strictly ahead, capped by the road end."""
        limit = self.travel_limit(p, direction)
        v = direction.vector
        best = limit
        for n in self._nodes:
            rel = n - p
            along = rel.dot(v)
            lateral = abs(rel.x * v.y - rel.y * v.x)
            if lateral < EPS < along < best:
                best = along
        return best

    def next_node(self, p: Vec2, direction: Facing) -> tuple[Vec2, float]:
        """The next node ahead of ``p`` and the distance to it."""
        step = self.distance_to_next_node(p, direction)
        return (p + direction.vector * step).snapped(), step

    def exits_with_next_nodes(self, p: Vec2) -> list[Edge]:
        """Like :attr:`graph` ``[p]``, but for any point on the network."""
        if p in self.graph:
            return self.graph[p]
        return [(d, *self.next_node(p, d)) for d in self.exits(p)]

    # ------------------------------------------------------------ lines
    def interval_at(self, p: Vec2, horizontal: bool) -> tuple[float, float] | None:
        """The stretch of road through ``p`` along one axis, as (lo, hi)
        coordinates on that axis, or None if ``p`` is not on such a road."""
        if horizontal:
            line, coord = self._rows.get(_key(p.y)), p.x
        else:
            line, coord = self._cols.get(_key(p.x)), p.y
        if not line:
            return None
        for lo, hi in line:
            if lo - EPS <= coord <= hi + EPS:
                return lo, hi
        return None

    def travel_limit(self, p: Vec2, direction: Facing) -> float:
        """Distance available from ``p`` moving along ``direction``.

        Returns 0.0 if ``p`` is not on a road running along that axis.
        """
        interval = self.interval_at(p, direction.is_horizontal)
        if interval is None:
            return 0.0
        coord = p.x if direction.is_horizontal else p.y
        lo, hi = interval
        limit = (hi - coord) if direction.sign > 0 else (coord - lo)
        return max(0.0, limit)

    def step(self, p: Vec2, direction: Facing, distance: float,
             stop_at_nodes: bool = False) -> tuple[Vec2, float]:
        """Move up to ``distance`` from ``p`` along ``direction``.

        Returns the new position and the distance actually travelled. With
        ``stop_at_nodes`` the walker halts on the next node, so the caller
        can decide where to go at every junction.
        """
        limit = (self.distance_to_next_node(p, direction) if stop_at_nodes
                 else self.travel_limit(p, direction))
        travelled = min(distance, limit)
        if travelled <= EPS:
            return p, 0.0
        return (p + direction.vector * travelled).snapped(), travelled

    def straight_way(self, src: Vec2, dst: Vec2, reach: float = float("inf")) -> Facing | None:
        """The way from ``src`` to ``dst`` if both lie on one straight road
        with nothing but road between them, no farther apart than ``reach``;
        else None (also when they coincide)."""
        rel = dst - src
        dist = rel.length()
        if dist < EPS or dist > reach:
            return None
        if abs(rel.y) < EPS:
            way = Facing.EAST if rel.x > 0 else Facing.WEST
        elif abs(rel.x) < EPS:
            way = Facing.NORTH if rel.y > 0 else Facing.SOUTH
        else:
            return None
        return way if self.travel_limit(src, way) >= dist - EPS else None

    def walk(self, walker: Walker, distance: float, choose: Callable[[], None]) -> None:
        """Walk ``walker`` up to ``distance`` along its heading, calling
        ``choose`` at every node (and wherever the road ends) to set a new
        heading. Stops early where ``choose`` leaves it facing no road."""
        while distance > EPS:
            walker.pos, moved = self.step(walker.pos, walker.heading, distance,
                                          stop_at_nodes=True)
            distance -= moved
            walker.stride += moved / STEP
            if walker.pos in self.nodes or moved <= EPS:
                choose()
                if moved <= EPS and self.travel_limit(walker.pos, walker.heading) <= EPS:
                    return

    def exits(self, p: Vec2) -> list[Facing]:
        """All directions in which one can leave ``p``."""
        return [f for f in Facing if self.travel_limit(p, f) > EPS]

    def nearest_point(self, p: Vec2) -> Vec2 | None:
        """The point on the roads closest to ``p`` (None without roads)."""
        points = (s.closest_point(p) for s in self._segments)
        return min(points, key=p.distance, default=None)

    def contains(self, p: Vec2) -> bool:
        """True if ``p`` lies on a road."""
        return (self.interval_at(p, True) is not None
                or self.interval_at(p, False) is not None)

    def is_junction(self, p: Vec2) -> bool:
        """True where roads of both axes meet (a place to rotate and turn)."""
        dirs = self.exits(p)
        return any(d.is_horizontal for d in dirs) and any(not d.is_horizontal for d in dirs)
