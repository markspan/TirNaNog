"""Pure geometry primitives shared by world logic and rendering.

Tir Na Nog's world is a flat 2D plane criss-crossed by axis-aligned paths.
The camera always looks along one of the four compass directions, and the
hero walks along the axis that runs left/right on screen. Everything in
this module is pygame-free so it can be unit tested headless.

Coordinate convention: +x is east, +y is north (mathematical, not screen).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import IntEnum

#: The original's map unit in world units: one step of the hero, one
#: frame of a walking animation, 4 pixels on the stage.
STEP = 1 / 8


@dataclass(frozen=True, slots=True)
class Vec2:
    """Immutable 2D vector in world units."""

    x: float
    y: float

    def __add__(self, other: Vec2) -> Vec2:
        """Component-wise sum."""
        return Vec2(self.x + other.x, self.y + other.y)

    def __sub__(self, other: Vec2) -> Vec2:
        """Component-wise difference."""
        return Vec2(self.x - other.x, self.y - other.y)

    def __mul__(self, k: float) -> Vec2:
        """Scale by ``k`` (also ``k * v``)."""
        return Vec2(self.x * k, self.y * k)

    __rmul__ = __mul__

    def dot(self, other: Vec2) -> float:
        """Dot product; with a unit vector, the length along it."""
        return self.x * other.x + self.y * other.y

    def length(self) -> float:
        """Euclidean length."""
        return math.hypot(self.x, self.y)

    def distance(self, other: Vec2) -> float:
        """Euclidean distance to ``other``."""
        return (self - other).length()

    def snapped(self, eps: float = 1e-6) -> Vec2:
        """Round coordinates that are within ``eps`` of an eighth of a unit.

        Movement accumulates float error; snapping keeps walkers exactly
        on junction nodes so path lookups stay exact. Everything in the
        original map lies on whole map units (:data:`STEP`), eighths here.
        """
        def snap(v: float) -> float:
            """``v`` moved onto the nearest eighth if it is within ``eps``."""
            r = round(v / STEP) * STEP
            return r if abs(v - r) < eps else v

        return Vec2(snap(self.x), snap(self.y))

    def to_list(self) -> list[float]:
        """``[x, y]``, for JSON."""
        return [self.x, self.y]

    @staticmethod
    def from_seq(seq: "list[float] | tuple[float, float]") -> Vec2:
        """Build from ``[x, y]`` (as stored in JSON)."""
        return Vec2(float(seq[0]), float(seq[1]))


class Facing(IntEnum):
    """Compass direction. Values increase clockwise so rotation is modular."""

    NORTH = 0
    EAST = 1
    SOUTH = 2
    WEST = 3

    @property
    def vector(self) -> Vec2:
        """Unit vector pointing this way."""
        return _FACING_VECTORS[self]

    def rotated(self, quarter_turns: int) -> Facing:
        """Rotate clockwise by ``quarter_turns`` (negative is anticlockwise)."""
        return Facing((self.value + quarter_turns) % 4)

    @property
    def right(self) -> Facing:
        """Direction that appears as screen-right when the camera looks here."""
        return self.rotated(1)

    @property
    def left(self) -> Facing:
        """Direction that appears as screen-left when the camera looks here."""
        return self.rotated(-1)

    @property
    def opposite(self) -> Facing:
        """The reverse direction."""
        return self.rotated(2)

    @property
    def is_horizontal(self) -> bool:
        """True for east/west, i.e. movement along the x axis."""
        return self in (Facing.EAST, Facing.WEST)

    @property
    def sign(self) -> int:
        """+1 if moving along this facing increases the coordinate."""
        return 1 if self in (Facing.NORTH, Facing.EAST) else -1

    @property
    def letter(self) -> str:
        """``"N"``, ``"E"``, ``"S"`` or ``"W"``."""
        return self.name[0]

    @staticmethod
    def parse(text: str) -> Facing:
        """Accept 'N', 'north', 'NORTH' etc."""
        key = text.strip().upper()
        for f in Facing:
            if f.name == key or f.letter == key:
                return f
        raise ValueError(f"Unknown facing: {text!r}")


_FACING_VECTORS: dict[Facing, Vec2] = {
    Facing.NORTH: Vec2(0.0, 1.0),
    Facing.EAST: Vec2(1.0, 0.0),
    Facing.SOUTH: Vec2(0.0, -1.0),
    Facing.WEST: Vec2(-1.0, 0.0),
}
