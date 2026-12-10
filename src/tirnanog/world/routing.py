"""Shortest road routes, for creatures that hunt the hero.

The original's Sidhe (0x8456) heads for the hero by walking to the next
crossing on his side and deciding again there. :class:`RoadRouter` gives
the same behaviour without its dead ends: it knows the road distance from
every node of an area to a target, so at each node a hunter simply takes
the exit whose route is shortest.
"""

from __future__ import annotations

import heapq
from collections.abc import Callable
from collections.abc import Set as AbstractSet

from ..geometry import Facing, Vec2
from .paths import PathNetwork


class RoadRouter:
    """Road distances to a target, confined to one area.

    ``area_of`` names the area a point belongs to. Routes never leave the
    area, as the original's Sidhe never does. Results are cached per
    target and area, and the area membership per network.
    """

    def __init__(self, area_of: Callable[[Vec2], str]) -> None:
        """Route within the areas ``area_of`` names."""
        self.area_of = area_of
        self._members: dict[tuple[int, str], frozenset[Vec2]] = {}
        self._last: tuple[int, Vec2, str, dict[Vec2, float]] | None = None

    def _nodes_in(self, net: PathNetwork, area: str) -> frozenset[Vec2]:
        """The network's nodes that lie in ``area``."""
        key = (id(net), area)
        if key not in self._members:
            stale = [k for k in self._members if k[0] != id(net)]
            for k in stale:                     # the network was rebuilt
                del self._members[k]
            self._members[key] = frozenset(n for n in net.graph if self.area_of(n) == area)
        return self._members[key]

    def distances(self, net: PathNetwork, target: Vec2, area: str) -> dict[Vec2, float]:
        """Road distance from every reachable node of ``area`` to ``target``
        (Dijkstra, starting from the nodes on either side of the target)."""
        if self._last and self._last[:3] == (id(net), target, area):
            return self._last[3]
        inside = self._nodes_in(net, area)
        heap: list[tuple[float, float, float]] = []
        if target in inside:
            heap.append((0.0, target.x, target.y))
        for d in net.exits(target):
            n, step = net.next_node(target, d)
            if n in inside:
                heapq.heappush(heap, (step, n.x, n.y))
        dist: dict[Vec2, float] = {}
        while heap:
            k, x, y = heapq.heappop(heap)
            n = Vec2(x, y)
            if n in dist:
                continue
            dist[n] = k
            for _, m, step in net.graph[n]:
                if m in inside and m not in dist:
                    heapq.heappush(heap, (k + step, m.x, m.y))
        self._last = (id(net), target, area, dist)
        return dist

    def best_exit(self, net: PathNetwork, at: Vec2, target: Vec2, area: str,
                  avoid: AbstractSet[Facing] = frozenset()) -> Facing | None:
        """The way out of ``at`` that starts the shortest road route to
        ``target`` within ``area``, ignoring directions in ``avoid`` (such
        as doorways). None if no route exists."""
        dist = self.distances(net, target, area)
        best, best_d = None, float("inf")
        for d, m, step in net.exits_with_next_nodes(at):
            if d not in avoid and m in dist and step + dist[m] < best_d:
                best, best_d = d, step + dist[m]
        return best
