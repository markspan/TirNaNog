"""World-to-screen projection for the rotating side view.

The camera sits "in front of" the hero's path and looks along
``hero.camera``. For a world point we compute

* ``lateral``: offset along screen-right (``camera.right``), and
* ``depth``:   distance beyond the path plane (along ``camera``).

Depth 0 is the path the hero walks on; positive depth recedes towards the
horizon with a simple pinhole perspective; small negative depth is
foreground scenery between viewer and hero. The hero is always centred,
so the world scrolls past him exactly as in the original.
"""

from __future__ import annotations

from dataclasses import dataclass

from .. import config
from ..geometry import Facing, Vec2

NEAR_DEPTH = -0.8


@dataclass(frozen=True, slots=True)
class Projected:
    x: float       # screen x in logical pixels
    y: float       # screen y of the object's ground contact point
    scale: float   # sprite scale factor (1.0 on the hero's path)
    depth: float   # for painter's-algorithm sorting


def depth_scale(depth: float) -> float:
    """Perspective scale; clamped so points behind the viewer stay finite.

    Such points are rejected by :func:`visible`; the clamp only prevents a
    division by zero before that check.
    """
    return config.FOCAL / max(config.FOCAL + depth, 0.1)


def project(p: Vec2, eye: Vec2, camera: Facing) -> Projected:
    """Project ``p`` regardless of visibility (see :func:`visible`)."""
    rel = p - eye
    lateral = rel.dot(camera.right.vector)
    depth = rel.dot(camera.vector)
    s = depth_scale(depth)
    x = config.LOGICAL_W / 2 + lateral * config.PX_PER_UNIT * s
    y = config.HORIZON_Y + (config.PATH_Y - config.HORIZON_Y) * s
    return Projected(x, y, s, depth)


def visible(pr: Projected, margin_px: float = 48) -> bool:
    return (NEAR_DEPTH <= pr.depth <= config.VIEW_DEPTH
            and -margin_px <= pr.x <= config.LOGICAL_W + margin_px)


def clip_depth(a: Vec2, b: Vec2, eye: Vec2, camera: Facing,
               near: float = NEAR_DEPTH,
               far: float = config.VIEW_DEPTH) -> tuple[Vec2, Vec2] | None:
    """Clip segment ``ab`` to the visible depth slab, or None if outside."""
    da = (a - eye).dot(camera.vector)
    db = (b - eye).dot(camera.vector)
    t0, t1 = 0.0, 1.0
    for bound, sign in ((near, 1), (far, -1)):
        # Keep where sign * (depth - bound) >= 0.
        fa, fb = sign * (da - bound), sign * (db - bound)
        if fa < 0 and fb < 0:
            return None
        if fa < 0 or fb < 0:
            t = fa / (fa - fb)
            if fa < 0:
                t0 = max(t0, t)
            else:
                t1 = min(t1, t)
    if t0 > t1:
        return None
    d = b - a
    return a + d * t0, a + d * t1
