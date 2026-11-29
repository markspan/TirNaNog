"""The top half of the stage view: sky, horizon and their animation.

Rows 0-63 of the original screen, drawn as the game draws them (see
docs/reverse-engineering.md, "The screen"):

* open land: sky colours per compass point (8 attribute rows), the
  horizon picture for the direction the camera looks, clouds when
  looking east or west, and the grass edge at row 48;
* interiors and caves: the area's sky and ground colours, with a ragged
  edge between them.

Animation (0x7BDF, called once per game loop from the main loop at
0xF50D, so 12.5 times a second; open land only): looking east or west
the clouds drift 1 pixel a loop; looking north the birds change wings
every other loop; looking south the volcano's smoke takes the next of
its 4 pictures every loop. Walking scrolls the grass
edge 1 pixel per map unit, slower than the stage's 4 (parallax); indoors
the edge scrolls with the stage. A full redraw (turning, entering an area)
puts every layer back to its start.
"""

from __future__ import annotations

from ..geometry import Facing
from .bitmaps import InkLayer

# Bitmaps (original numbers) and where they go.
GRASS_EDGE = 0xD1           # also the ragged edge indoors
HORIZONS = 0xD2             # + camera direction: N, E, S (volcano), W
VOLCANO_HORIZON = 0xD4
VOLCANO, SMOKE = 0xAD, 0xD7  # smoke: 4 frames from 0xD7
NORTH_HORIZON = 0xD2
TOWER, BIRDS = 0xD6, 0xDE    # birds: 2 frames from 0xDE
CLOUDS = 0xCF

GRASS_ROW = 48              # pixel row of the grass edge
HORIZON_ROW = 24            # pixel row of the horizon picture (32 behind the volcano)
CLOUD_ROW = 8
OPEN_LAND_GROUND = 0x30     # attribute of the rows below the sky on open land

TV_FRAMES_PER_SECOND = 50   # the original's FRAMES counter, which the world clock follows
TV_FRAMES_PER_LOOP = 4      # one game loop, and one animation step, every 4 TV frames
BIRD_LOOPS = 2              # loops per bird picture (0x7C2A: every other call)

MAP_UNITS = 8.0             # map units per world unit
STAGE_PX = 32.0             # stage pixels per world unit


class Backdrop:
    """Draws the backdrop and keeps its animation state between frames."""

    def __init__(self) -> None:
        """Start with every layer at its first position."""
        self.frame = 0                      # game loops so far
        self._view: tuple | None = None     # (camera, area) of the last full redraw
        self._along0 = 0.0                  # hero's position along the view then
        self._clouds = 0                    # cloud scroll in pixels
        self.walked = 0.0                   # world units walked since then

    def update(self, camera: Facing, area: str | None, along: float, clock: float) -> None:
        """Bring the animation up to ``clock`` (seconds of game time, see
        :attr:`~tirnanog.world.model.World.clock`): one step per game loop,
        however often the screen is drawn. ``along`` is the hero's
        position along the screen's left-right axis."""
        loop = int(clock * TV_FRAMES_PER_SECOND) // TV_FRAMES_PER_LOOP
        steps = max(0, loop - self.frame)
        self.frame = loop
        view = (camera, area)
        if view != self._view:
            self._view, self._along0, self._clouds = view, along, 0
        elif camera in (Facing.EAST, Facing.WEST):
            self._clouds += steps * (-1 if camera == Facing.EAST else 1)
        self.walked = along - self._along0

    def draw(self, layer: InkLayer, style: dict, camera: Facing, rows: int) -> list[int]:
        """Draw onto ``layer``; return one attribute per character row
        (``rows`` of them, for the whole play area)."""
        if style.get("bg", 0) == 0:
            return self._open_land(layer, camera, rows)
        return self._indoors(layer, style, rows)

    def _open_land(self, layer: InkLayer, camera: Facing, rows: int) -> list[int]:
        """Sky, horizon, birds or smoke, clouds and the grass edge."""
        c = int(camera)
        attrs = layer.bmp.sky[8 * c:8 * c + 8] + [OPEN_LAND_GROUND] * (rows - 8)
        layer.strip(GRASS_EDGE, -self.walked * MAP_UNITS, GRASS_ROW)
        horizon, y = HORIZONS + c, HORIZON_ROW
        if horizon == VOLCANO_HORIZON:
            layer.bitmap(VOLCANO, 128, 24)
            layer.bitmap(SMOKE + self.frame % 4, 128, 0)
            y = 32
        layer.bitmap(horizon, 0, y)
        if horizon == NORTH_HORIZON:
            layer.bitmap(TOWER, 64, 16)
            layer.bitmap(BIRDS + (self.frame // BIRD_LOOPS) % 2, 96, 16)
        if c & 1:                                   # east or west
            layer.strip(CLOUDS, self._clouds, CLOUD_ROW)
        return attrs

    def _indoors(self, layer: InkLayer, style: dict, rows: int) -> list[int]:
        """The area's sky and ground colours with a ragged edge between."""
        sky, ground = style.get("sky", 0), style.get("ground", 0x28)
        edge_row = 5 if style.get("bg") == 1 else 7
        mixed = (ground & 0xF8) | ((sky >> 3) & 7)  # ground paper, sky colour as ink
        layer.strip(GRASS_EDGE, -self.walked * STAGE_PX, 8 * edge_row)
        return [sky] * edge_row + [mixed] + [ground] * (rows - edge_row - 1)
