"""Placing every area on one map.

Each area is a 256 x 256 square of half values in its own frame: ``u``
east, ``v`` south, turned by the area's compass offset (so one road table
serves several areas). The overworld is a 3 x 3 grid around Central Plain,
found by following each area's neighbours; areas without neighbours are
interiors, reached through doors, and are laid out in a row below.

Engine coordinates are world units with y north: one world unit is
:data:`UNIT` half values (8 map units, one step of the hero's walk).

The original turns an area's frame about half value 127, not about the
middle of its 256 values: a turned coordinate is 254 - u. Measured where
the hero walks north out of Central Plain (rot 0) at u = 154 (full units)
into Lon Liath (rot 1): he arrives at v = 354, on the line of Lon Liath's
road, so 154 / 2 and 354 / 2 add up to 254. With the middle (255 - u) the
roads of areas turned once or twice missed their neighbours' by half a
value (a quarter of a world unit).

Every area keeps its full square on the map, edge to edge with its
neighbours, so a turned area's content lies one half value off-centre in
it; roads that reach the area's border are stretched onto the border
line (:meth:`Frame.road`), where the neighbour's road starts.
"""

from __future__ import annotations

from collections.abc import Mapping

from .records import Area

UNIT = 4.0                  # half values per world unit
AREA_RAW = 256              # half values per area side
CENTRE = 127                # the original turns areas about this half value (254 - u)
BORDER = (0, 255)           # half values of a road end on the area border
COMPASS = "NESW"
STEPS = [(0, 1), (1, 0), (0, -1), (-1, 0)]   # N E S W as (dx, dy), y north
FIRST_AREA = 1              # Central Plain, the middle of the grid


class Frame:
    """Maps an area's local (u, v) half values to engine coordinates.

    ``origin`` is the area's lower-left corner in half values on the big
    map; ``rot`` turns local directions clockwise into true ones.
    """

    def __init__(self, origin: tuple[float, float], rot: int) -> None:
        """Place the area's lower-left corner at ``origin`` (half values), turned by ``rot``."""
        self.ox, self.oy, self.rot = origin[0], origin[1], rot

    def raw(self, u: float, v: float) -> tuple[float, float]:
        """(u, v) in half values on the big map, y north."""
        x, y = u - CENTRE, CENTRE - v
        for _ in range(self.rot):
            x, y = y, -x                     # clockwise quarter turn
        return self.ox + x + CENTRE, self.oy + y + CENTRE

    def __call__(self, u: float, v: float) -> list[float]:
        """(u, v) in engine coordinates, as JSON ``[x, y]``."""
        x, y = self.raw(u, v)
        return [round(x / UNIT, 3), round(y / UNIT, 3)]

    def cell(self) -> tuple[float, float, float, float]:
        """The area's square on the big map, in half values: (x0, y0, x1, y1)."""
        return (self.ox - 0.5, self.oy - 0.5, self.ox + AREA_RAW - 0.5, self.oy + AREA_RAW - 0.5)

    def road(self, axis: float, e1: float, e2: float, east_west: bool) -> list[list[float]]:
        """A road of this area as a JSON polyline: ``axis`` is its ``v``
        (``east_west``) or ``u``, ``e1``..``e2`` its extent. An end on the
        area border is put on the border line of the area's square, so it
        meets the neighbour's road there."""
        ends = []
        for e in (e1, e2):
            x, y = self.raw(e, axis) if east_west else self.raw(axis, e)
            if e in BORDER:
                other = self.raw(e2 if e == e1 else e1, axis) if east_west else \
                    self.raw(axis, e2 if e == e1 else e1)
                x0, y0, x1, y1 = self.cell()
                if abs(x - other[0]) > abs(y - other[1]):
                    x = x0 if abs(x - x0) < abs(x - x1) else x1
                else:
                    y = y0 if abs(y - y0) < abs(y - y1) else y1
            ends.append([round(x / UNIT, 3), round(y / UNIT, 3)])
        return ends

    def facing(self, local: int) -> str:
        """Local direction ``local`` (0-3, N E S W) as a true compass letter."""
        return COMPASS[(local + self.rot) & 3]


def grid_layout(areas: Mapping[int, Area]) -> dict[int, tuple[int, int]]:
    """Grid cell (x east, y north) of every area reachable from Central
    Plain through neighbours. Local side k leads to true direction
    (k + rot) & 3."""
    pos, todo = {FIRST_AREA: (0, 0)}, [FIRST_AREA]
    while todo:
        n = todo.pop()
        for k, t in enumerate(areas[n].neighbours):
            if t and t not in pos:
                dx, dy = STEPS[(k + areas[n].rot) & 3]
                pos[t] = (pos[n][0] + dx, pos[n][1] + dy)
                todo.append(t)
    return pos


def frames_for(areas: Mapping[int, Area]) -> tuple[dict[int, Frame], dict[int, tuple[int, int]]]:
    """A frame for every area, and the overworld grid: grid areas side by
    side, interiors in a row below (one and a quarter areas apart)."""
    grid = grid_layout(areas)
    frames = {n: Frame((gx * AREA_RAW, gy * AREA_RAW), areas[n].rot)
              for n, (gx, gy) in grid.items()}
    interiors = [n for n in areas if n not in grid]
    for i, n in enumerate(interiors):
        frames[n] = Frame(((i - 1) * AREA_RAW * 1.25, -3 * AREA_RAW), areas[n].rot)
    return frames, grid


def snap(area: Area, u: float, v: float) -> tuple[float, float, float]:
    """The nearest road point to (u, v) in ``area``, and its distance.

    Door records give the scenery position beside the road; the game only
    tests the along-road coordinate, and arrivals are pulled onto the road
    by PathIntersect (0x60FD), so the nearest road point is where the door is.
    """
    best = (u, v, float("inf"))
    for axis, e1, e2 in area.ew:
        cu = min(max(u, e1), e2)
        d = abs(cu - u) + abs(axis - v)
        if d < best[2]:
            best = (cu, axis, d)
    for axis, e1, e2 in area.ns:
        cv = min(max(v, e1), e2)
        d = abs(axis - u) + abs(cv - v)
        if d < best[2]:
            best = (axis, cv, d)
    return best
