"""The hero's road on the stage: its edges, side-road wedges and ends.

The original draws the road the hero walks along as two dotted edges, a
far one (stage rows 40-47) and a near one (rows 56-63), tiled from 16
pixel bitmaps that stay locked to the map as he walks. A side road leading
away from the camera is a wedge in the far edge (bottom at row 48); one
leading towards it is a wide wedge in the near edge (bottom at row 64).
Where the road stops without a side road there is an end marker. Checked
against the original under emulation at four Central Plain junctions.
"""

from __future__ import annotations

import pygame

from ..world.paths import PathNetwork
from .bitmaps import InkLayer
from .stageview import PX, STAGE_Y, StageView

EDGE_FAR, EDGE_NEAR = 0xCD, 0xCE        # 16-pixel edge tiles
FAR_ROW, NEAR_ROW = 40, 56              # stage rows of the two edges
WEDGE_IN, WEDGE_OUT = 0xCA, 0xCC        # side road away from / towards the camera
WEDGE_IN_BOTTOM, WEDGE_OUT_BOTTOM = 48, 64
ROAD_END, ROAD_END_BOTTOM = 0xCB, 56
TILE = 16                               # pixels per edge tile
OVERSHOOT = 0.5                         # a side road must reach this far past ours
END_CLEARANCE = 0.6                     # no end marker this close to a wedge
EPS = 1e-6


class RoadPainter:
    """Draws the road under the hero onto an :class:`InkLayer`."""

    def __init__(self, layer: InkLayer) -> None:
        """Draw onto ``layer``."""
        self.layer = layer

    def draw(self, net: PathNetwork, hero_pos, view: StageView) -> None:
        """Draw the road through ``hero_pos`` as seen in ``view``.

        Standing across a road (just out of a door, say) there are no edges,
        only the wedges of the road under the hero's feet.
        """
        horizontal = abs(view.right.x) > 0.5
        span = net.interval_at(hero_pos, horizontal)
        sign = view.right.x + view.right.y          # +1 if screen-right is up the axis
        if span is None:
            lo = hi = view.along
        else:
            lo, hi = sorted((span[0] * sign, span[1] * sign))
        wedges_in, wedges_out = self._side_roads(net, view, lo, hi, horizontal)
        if span is not None:
            self._edge(EDGE_NEAR, NEAR_ROW, lo, hi, wedges_out, WEDGE_OUT, view)
            self._edge(EDGE_FAR, FAR_ROW, lo + 0.25, hi - 0.25, wedges_in, WEDGE_IN, view)
        for a in wedges_in:
            self.layer.standing(WEDGE_IN, view.x(a), STAGE_Y + WEDGE_IN_BOTTOM)
        for a in wedges_out:
            self.layer.standing(WEDGE_OUT, view.x(a), STAGE_Y + WEDGE_OUT_BOTTOM)
        for end in ((lo, hi) if span is not None else ()):
            if not any(abs(end - a) < END_CLEARANCE for a in wedges_in + wedges_out):
                self.layer.standing(ROAD_END, view.x(end), STAGE_Y + ROAD_END_BOTTOM)

    @staticmethod
    def _side_roads(net: PathNetwork, view: StageView, lo: float, hi: float,
                    horizontal: bool) -> tuple[list[float], list[float]]:
        """Positions along our road of side roads leading away from the
        camera (in) and towards it (out). A road ending less than half a
        unit past ours is only an overshoot, not a side road."""
        wedges_in, wedges_out = [], []
        for seg in net.segments:
            if seg.is_horizontal == horizontal:
                continue
            a_pos = seg.a.dot(view.right)
            if not (lo - EPS <= a_pos <= hi + EPS):
                continue
            f0, f1 = sorted((seg.a.dot(view.forward), seg.b.dot(view.forward)))
            if not (f0 - EPS <= view.depth <= f1 + EPS):
                continue
            if f1 - view.depth > OVERSHOOT + EPS:
                wedges_in.append(a_pos)
            if view.depth - f0 > OVERSHOOT + EPS:
                wedges_out.append(a_pos)
        return wedges_in, wedges_out

    def _edge(self, index: int, row: int, lo: float, hi: float, gaps: list[float],
              wedge: int, view: StageView) -> None:
        """Tile edge bitmap ``index`` along [lo, hi], phase-locked to the
        map, leaving gaps where wedges sit."""
        layer = self.layer
        surf = layer.bmp.get(index)
        if surf is None or hi <= lo:
            return
        half_gap = layer.bmp.width_chars(wedge) * 4 / PX
        x0, x1 = max(view.x(lo), -TILE), min(view.x(hi), layer.width + TILE)
        phase = view.x(0) % TILE
        x = x0 - ((x0 - phase) % TILE)
        y = STAGE_Y + row
        clip = layer.surface.get_clip()
        layer.surface.set_clip(pygame.Rect(round(x0), y, round(x1 - x0), 8))
        while x < x1:
            layer.blit(surf, x, y)
            x += TILE
        for a in gaps:
            gx = view.x(a)
            layer.erase((round(gx - half_gap * PX), y, round(2 * half_gap * PX), 8))
        layer.surface.set_clip(clip)
