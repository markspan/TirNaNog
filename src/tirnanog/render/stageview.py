"""Geometry of the original's stage: where a world point lands on screen.

The stage (screen rows 64-127) has no perspective. The hero stands at the
centre; along his road one map unit is 4 pixels, so one world unit is 32.
Things are placed by their *depth*, the distance beyond the hero's road
in the direction the camera looks: the road itself is depth 0, scenery
a little further away stands a few rows higher.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..geometry import Facing, Vec2
from ..world.model import World

STAGE_Y = 64        # screen row of the stage's top
STAGE_H = 64
PX = 32.0           # pixels per world unit along the road
UNIT = 8.0          # map units per world unit
HERO_X = 128        # screen column of the hero's centre
GROUND_ROW = 60     # stage row the hero and creatures stand on
OBJECT_ROW = 57     # stage row objects lie on


@dataclass(frozen=True)
class StageView:
    """The camera for one frame: the hero's position and the view axes."""

    camera: Facing
    right: Vec2         # world direction of screen-right
    forward: Vec2       # world direction the camera looks
    along: float        # hero's coordinate along ``right``
    depth: float        # hero's coordinate along ``forward``

    @staticmethod
    def of(world: World) -> StageView:
        """The view from the hero's position and camera."""
        hero = world.hero
        cam = hero.camera
        right, fwd = cam.right.vector, cam.vector
        return StageView(cam, right, fwd, hero.pos.dot(right), hero.pos.dot(fwd))

    def x(self, along: float) -> float:
        """Screen column of a point at ``along`` on the left-right axis."""
        return HERO_X + (along - self.along) * PX

    def screen_x(self, p: Vec2) -> float:
        """Screen column of world point ``p``."""
        return self.x(p.dot(self.right))

    def depth_of(self, p: Vec2) -> float:
        """How far beyond the hero's road ``p`` lies, in world units."""
        return p.dot(self.forward) - self.depth

    def on_road(self, p: Vec2) -> bool:
        """True if ``p`` is on (within half a world unit of) the hero's
        road line, close enough to be drawn standing on it."""
        return abs(self.depth_of(p)) * UNIT < 4
