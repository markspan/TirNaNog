"""The path network: where creatures (and the hero) are allowed to stand.

In the original game every mobile creature is confined to roads and paths.
We model the network as a set of axis-aligned segments, merged per line into
disjoint intervals. That makes the two questions movement needs cheap:

* how far can I travel from point P in direction D before the path ends?
* which directions can I leave point P in? (junction detection)

Collinear segments that touch are merged, so walking straight through a
crossroads is seamless, exactly like the original.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Iterable

from ..geometry import Facing, Vec2

EPS = 1e-6
_KEY_DIGITS = 6


def _key(v: float) -> float:
    """Hashable line key, robust against tiny float drift."""
    return round(v, _KEY_DIGITS)


@dataclass(frozen=True, slots=True)
class Segment:
    """Axis-aligned path segment between two points."""

    a: Vec2
    b: Vec2

    def __post_init__(self) -> None:
        if abs(self.a.x - self.b.x) > EPS and abs(self.a.y - self.b.y) > EPS:
            raise ValueError(f"Segment {self} is not axis-aligned")

    @property
    def is_horizontal(self) -> bool:
        return abs(self.a.y - self.b.y) <= EPS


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
        """``extra_nodes`` marks stopping points that are not crossings,
        such as locked or invisible doors in the middle of a road."""
        rows: dict[float, list[tuple[float, float]]] = defaultdict(list)
        cols: dict[float, list[tuple[float, float]]] = defaultdict(list)
        self._segments: tuple[Segment, ...] = tuple(segments)
        for s in self._segments:
            if s.is_horizontal:
                rows[_key(s.a.y)].append(tuple(sorted((s.a.x, s.b.x))))
            else:
                cols[_key(s.a.x)].append(tuple(sorted((s.a.y, s.b.y))))
        # rows: y -> intervals in x; cols: x -> intervals in y
        self._rows = {k: _merge(v) for k, v in rows.items()}
        self._cols = {k: _merge(v) for k, v in cols.items()}
        self._nodes = self._compute_nodes() | frozenset(
            n for n in extra_nodes if self.contains(n))

    def _compute_nodes(self) -> frozenset[Vec2]:
        """Interval endpoints plus every row/column crossing.

        Nodes are where a walker may stop, turn, or meet a door. Crossings
        must be computed explicitly because a long road crossing another
        mid-span has no segment endpoint at the crossing.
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
        return self._nodes

    def nearest_node(self, p: Vec2, radius: float) -> Vec2 | None:
        """Closest node within ``radius`` of ``p`` that lies on p's line."""
        best, best_d = None, radius
        for n in self._nodes:
            # Only nodes reachable along the line we are standing on.
            if abs(n.x - p.x) > EPS and abs(n.y - p.y) > EPS:
                continue
            d = n.distance(p)
            if d <= best_d:
                best, best_d = n, d
        return best

    def distance_to_next_node(self, p: Vec2, direction: Facing) -> float:
        """Distance to the next node strictly ahead, capped by the path end."""
        limit = self.travel_limit(p, direction)
        v = direction.vector
        best = limit
        for n in self._nodes:
            rel = n - p
            along = rel.dot(v)
            lateral = abs(rel.x * v.y - rel.y * v.x)
            if lateral < EPS and EPS < along < best:
                best = along
        return best

    @property
    def segments(self) -> tuple[Segment, ...]:
        return self._segments

    def _interval_at(self, p: Vec2, horizontal: bool) -> tuple[float, float] | None:
        """Return the interval on the line through ``p`` that contains it."""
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

        Returns 0.0 if ``p`` is not on a path running along that axis.
        """
        interval = self._interval_at(p, direction.is_horizontal)
        if interval is None:
            return 0.0
        coord = p.x if direction.is_horizontal else p.y
        lo, hi = interval
        limit = (hi - coord) if direction.sign > 0 else (coord - lo)
        return max(0.0, limit)

    def exits(self, p: Vec2) -> list[Facing]:
        """All directions in which one can leave ``p``."""
        return [f for f in Facing if self.travel_limit(p, f) > EPS]

    def contains(self, p: Vec2) -> bool:
        return (self._interval_at(p, True) is not None
                or self._interval_at(p, False) is not None)

    def is_junction(self, p: Vec2) -> bool:
        """True where paths of both axes meet (a place to rotate and turn)."""
        dirs = self.exits(p)
        return any(d.is_horizontal for d in dirs) and any(not d.is_horizontal for d in dirs)
