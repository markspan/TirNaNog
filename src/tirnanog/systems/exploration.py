"""What the hero has seen, for the map (key M).

The map shows only what has been on the stage, so it fills in as the
hero explores. Every step this marks, in the world's ``seen_*`` sets:

* the stretch of his road on screen: ``SCREEN_HALF`` world units either
  side of him (the stage is 256 pixels wide at 32 a unit), as far as the
  road goes;
* side roads where they cross it, ``SIDE_REACH`` either side of his road,
  the part the stage shows as a junction wedge;
* doors and portals on that stretch that can be seen: visible ones, and
  hidden ones only while he carries what shows them (the Crystal);
* the area he is in.

Road points are kept on the map's grid of whole steps (:data:`STEP`), so
the map can draw exactly the pieces that were seen.
"""

from __future__ import annotations

import math

from ..geometry import STEP, Vec2
from ..world.model import World

SCREEN_HALF = 4.0       # world units from the hero to the stage's edge (128 px / 32)
SIDE_REACH = 0.5        # how far a side road shows beyond and before his road
EPS = 1e-6


def grid(p: Vec2) -> tuple[int, int]:
    """The road point ``p`` as whole steps, the key of ``World.seen_roads``."""
    return (round(p.x / STEP), round(p.y / STEP))


class ExplorationSystem:
    """Marks what is on the stage as seen."""

    def __init__(self, world: World) -> None:
        """Track what the hero of ``world`` sees."""
        self.world = world

    def update(self) -> None:
        """Mark what is on screen now."""
        w = self.world
        hero = w.hero
        at = w.road_anchor()
        w.seen_areas.add(w.region_name(at))
        right, forward = hero.camera.right.vector, hero.camera.vector
        horizontal = abs(right.x) > 0.5
        along, depth = at.dot(right), at.dot(forward)
        lo, hi = along - SCREEN_HALF, along + SCREEN_HALF
        span = w.roads.interval_at(at, horizontal)
        if span is not None:
            a0, a1 = sorted(v * (right.x + right.y) for v in span)
            self._mark_line(right, forward, depth, max(a0, lo), min(a1, hi))
        for seg in w.roads.segments:
            if seg.is_horizontal == horizontal:
                continue
            a = seg.a.dot(right)
            f0, f1 = sorted((seg.a.dot(forward), seg.b.dot(forward)))
            d0, d1 = max(f0, depth - SIDE_REACH), min(f1, depth + SIDE_REACH)
            if lo - EPS <= a <= hi + EPS and d0 <= d1 + EPS:
                self._mark_line(forward, right, a, d0, d1)
        sees_hidden = w.hero_sees_hidden()
        for d in w.doors.values():
            if d.id in w.seen_doors or not (d.visible or sees_hidden):
                continue
            if lo - EPS <= d.pos.dot(right) <= hi + EPS and abs(d.pos.dot(forward) - depth) <= SIDE_REACH:
                w.seen_doors.add(d.id)

    def _mark_line(self, way: Vec2, across: Vec2, at: float, a0: float, a1: float) -> None:
        """Mark the road points from ``a0`` to ``a1`` along ``way``, on the
        line ``at`` along ``across``."""
        seen = self.world.seen_roads
        for i in range(math.ceil(a0 / STEP - EPS), math.floor(a1 / STEP + EPS) + 1):
            seen.add(grid(way * (i * STEP) + across * at))
