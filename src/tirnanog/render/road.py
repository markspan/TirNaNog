r"""The hero's road on the stage: its edges, side-road wedges and outline.

The original draws the stage column by column (0x6F22). For each column
it draws (0x7001..0x7227):

* a *wedge* where a side road crosses the line half a world unit beyond
  the hero's road (0xCA, in the far edge, bottom at stage row 48) or half
  a unit in front of it (0xCC, in the near edge, bottom at row 64);
* the hero's road as two dotted edges, a far one (rows 40-47, inset a
  quarter unit at each end) and a near one (rows 56-63), tiled from 16
  pixel bitmaps locked to the map, with gaps where wedges sit;
* the road's *outline* (0xCB, a road leading in, ``/    \\``): in the last
  half unit at each end of the hero's road it is drawn half a unit in
  from the end, so its one slanted side closes the road off; beyond the
  road, it outlines each side road within that side road's wedge.

Checked against the original under emulation at junctions, corners and
road ends in the Central Plain.
"""

from __future__ import annotations

from dataclasses import dataclass

import pygame

from ..geometry import Facing
from ..world.paths import PathNetwork
from .bitmaps import InkLayer
from .stageview import PX, STAGE_Y, StageView

EDGE_FAR, EDGE_NEAR = 0xCD, 0xCE        # 16-pixel edge tiles
FAR_ROW, NEAR_ROW = 40, 56              # stage rows of the two edges
FAR_INSET = 0.25                        # the far edge stops this short of each end
WEDGE_IN, WEDGE_OUT = 0xCA, 0xCC        # side road away from / towards the camera
WEDGE_IN_BOTTOM, WEDGE_OUT_BOTTOM = 48, 64
OUTLINE, OUTLINE_BOTTOM = 0xCB, 56      # a road leading in, '/    \'
REACH = 0.5                             # wedges test this far either side of the road;
                                        # the outline covers this much of each end
TILE = 16                               # pixels per edge tile
TILE_SHIFT = 0.25                       # world units; see RoadPainter._tile_origin
EPS = 1e-6


@dataclass(frozen=True)
class SideRoads:
    """Where side roads cross the stage, as positions along the hero's
    road: ``far`` ones lead away from the camera, ``near`` ones towards it."""

    far: list[float]
    near: list[float]


class RoadPainter:
    """Draws the road under the hero onto an :class:`InkLayer`."""

    def __init__(self, layer: InkLayer) -> None:
        """Draw onto ``layer``."""
        self.layer = layer
        self.rot = 0                            # the area's turn, set by draw()

    def draw(self, net: PathNetwork, hero_pos, view: StageView, rot: int = 0) -> None:
        """Draw the road through ``hero_pos`` and the side roads seen from
        it, as the camera of ``view`` sees them; ``rot`` is how the area's
        own frame is turned (its region style), which sets where the edge
        tiles start."""
        self.rot = rot
        horizontal = abs(view.right.x) > 0.5
        span = net.interval_at(hero_pos, horizontal)
        sign = view.right.x + view.right.y          # +1 if screen-right is up the axis
        road = None
        if span is not None:
            a, b = span[0] * sign, span[1] * sign
            road = (min(a, b), max(a, b))
        sides = self._side_roads(net, view, horizontal)
        if road is not None:                    # edges first: their gaps are erased
            lo, hi = road
            self._edge(EDGE_NEAR, NEAR_ROW, lo, hi, sides.near, WEDGE_OUT, view)
            self._edge(EDGE_FAR, FAR_ROW, lo + FAR_INSET, hi - FAR_INSET,
                       sides.far, WEDGE_IN, view)
            self._outline(lo + REACH, (lo, lo + REACH), view)
            self._outline(hi - REACH, (hi - REACH, hi), view)
        for a in sides.far:
            self.layer.standing(WEDGE_IN, view.x(a), STAGE_Y + WEDGE_IN_BOTTOM)
        for a in sides.near:
            self.layer.standing(WEDGE_OUT, view.x(a), STAGE_Y + WEDGE_OUT_BOTTOM)
        self._side_outlines(sides, road, view)

    # ------------------------------------------------------------ parts
    @staticmethod
    def _side_roads(net: PathNetwork, view: StageView, horizontal: bool) -> SideRoads:
        """Side roads that cross the line ``REACH`` beyond the hero's road
        (far) or ``REACH`` in front of it (near), as the original tests
        them (0x7061): the side road must run past that line."""
        far: list[float] = []
        near: list[float] = []
        for seg in net.segments:
            if seg.is_horizontal == horizontal:
                continue
            a = seg.a.dot(view.right)
            f0, f1 = sorted((seg.a.dot(view.forward), seg.b.dot(view.forward)))
            for line, found in ((view.depth + REACH, far), (view.depth - REACH, near)):
                if f0 + EPS < line < f1 - EPS:
                    found.append(a)
        return SideRoads(far, near)

    def _edge(self, index: int, row: int, lo: float, hi: float, gaps: list[float],
              wedge: int, view: StageView) -> None:
        """Tile edge bitmap ``index`` along [lo, hi], phase-locked to the
        map, leaving gaps where wedges sit."""
        layer = self.layer
        surf = layer.bmp.get(index)
        if surf is None or hi <= lo:
            return
        half_gap = self._half_width(wedge)
        x0, x1 = max(view.x(lo), -TILE), min(view.x(hi), layer.width + TILE)
        phase = view.x(self._tile_origin(view, self.rot)) % TILE
        x = x0 - ((x0 - phase) % TILE)
        y = STAGE_Y + row
        with self._clip(x0, x1, y, 8):
            while x < x1:
                layer.blit(surf, x, y)
                x += TILE
            for a in gaps:
                gx = view.x(a)
                layer.erase((round(gx - half_gap * PX), y, round(2 * half_gap * PX), 8))

    def _outline(self, at: float, cols: tuple[float, float], view: StageView) -> None:
        """The road outline centred on ``at``, showing only between the
        positions ``cols`` along the road."""
        with self._clip(view.x(cols[0]), view.x(cols[1]), 0, self.layer.surface.get_height()):
            self.layer.standing(OUTLINE, view.x(at), STAGE_Y + OUTLINE_BOTTOM)

    def _side_outlines(self, sides: SideRoads, road: tuple[float, float] | None,
                       view: StageView) -> None:
        """Outline each side road beyond the hero's road, within the
        columns its wedge covers (0x71C5)."""
        for wedge, positions in ((WEDGE_IN, sides.far), (WEDGE_OUT, sides.near)):
            half = self._half_width(wedge)
            for a in positions:
                for lo, hi in self._outside(a - half, a + half, road):
                    self._outline(a, (lo, hi), view)

    # ------------------------------------------------------------ helpers
    @staticmethod
    def _tile_origin(view: StageView, rot: int) -> float:
        """A position along the road where an edge tile starts.

        The original picks the tile half from the area-local coordinate
        along the road (0x715D): a tile starts on an even half value when
        screen-right points the way that coordinate grows (local east or
        south), on an odd one when it points the other way. The map keeps
        that parity (areas are turned with 254 - u and placed 256 apart),
        so in engine units a tile starts on a multiple of half a unit, or
        a quarter unit later. ``rot`` turns local directions into true
        ones (checked against the emulator in Central Plain, rot 0, and
        Lon Liath, rot 1, for all four cameras)."""
        local = (int(view.camera.right) - rot) & 3
        return 0.0 if local in (Facing.EAST, Facing.SOUTH) else TILE_SHIFT

    def _half_width(self, index: int) -> float:
        """Half the width of bitmap ``index``, in world units."""
        return self.layer.bmp.width_chars(index) * 4 / PX

    @staticmethod
    def _outside(lo: float, hi: float, road: tuple[float, float] | None
                 ) -> list[tuple[float, float]]:
        """The parts of [lo, hi] that are not on ``road``."""
        if road is None or hi <= road[0] or lo >= road[1]:
            return [(lo, hi)]
        return [(a, b) for a, b in ((lo, road[0]), (road[1], hi)) if b > a]

    def _clip(self, x0: float, x1: float, y: int, h: int) -> _Clip:
        """Limit drawing to columns [x0, x1) and rows [y, y + h) while in
        a ``with`` block."""
        return _Clip(self.layer.surface, pygame.Rect(round(x0), y, round(x1) - round(x0), h))


class _Clip:
    """Context manager that sets a surface's clip rectangle and restores it."""

    def __init__(self, surface: pygame.Surface, rect: pygame.Rect) -> None:
        """Clip ``surface`` to ``rect`` (within its current clip)."""
        self.surface, self.rect = surface, rect

    def __enter__(self) -> None:
        """Apply the clip."""
        self.saved = self.surface.get_clip()
        self.surface.set_clip(self.rect.clip(self.saved))

    def __exit__(self, *_) -> None:
        """Restore the previous clip."""
        self.surface.set_clip(self.saved)
