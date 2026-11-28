"""World-to-screen projection for the perspective renderer.

The camera sits "in front of" the hero's road and looks along
``hero.camera``. For a world point we compute

* ``lateral``: the offset along screen-right (``camera.right``), and
* ``depth``: the distance beyond the road (along ``camera``).

Depth 0 is the road the hero walks on; positive depth recedes towards the
horizon with a simple pinhole perspective; a small negative depth is
foreground between viewer and hero. The hero is always centred, so the
world scrolls past him as in the original.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..config import DEFAULT, Perspective
from ..geometry import Facing, Vec2


@dataclass(frozen=True, slots=True)
class Projected:
    """A world point on screen."""

    x: float       # screen x in canvas pixels
    y: float       # screen y of the point's ground contact
    scale: float   # sprite scale (1.0 on the hero's road)
    depth: float   # for back-to-front sorting


def depth_scale(depth: float, view: Perspective = DEFAULT.perspective) -> float:
    """Perspective scale at ``depth``.

    Clamped so points behind the viewer stay finite; :func:`visible`
    rejects those, the clamp only prevents a division by zero first.
    """
    return view.focal / max(view.focal + depth, 0.1)


def project(p: Vec2, eye: Vec2, camera: Facing, view: Perspective = DEFAULT.perspective,
            width: int = DEFAULT.display.width) -> Projected:
    """Project ``p`` as seen from ``eye`` looking along ``camera``,
    regardless of visibility (see :func:`visible`)."""
    rel = p - eye
    lateral = rel.dot(camera.right.vector)
    depth = rel.dot(camera.vector)
    s = depth_scale(depth, view)
    x = width / 2 + lateral * view.px_per_unit * s
    y = view.horizon_y + (view.path_y - view.horizon_y) * s
    return Projected(x, y, s, depth)


def visible(pr: Projected, view: Perspective = DEFAULT.perspective,
            width: int = DEFAULT.display.width, margin_px: float = 48) -> bool:
    """True if ``pr`` is within the drawn depth and near the screen."""
    return (view.near_depth <= pr.depth <= view.view_depth
            and -margin_px <= pr.x <= width + margin_px)


def clip_depth(a: Vec2, b: Vec2, eye: Vec2, camera: Facing,
               view: Perspective = DEFAULT.perspective) -> tuple[Vec2, Vec2] | None:
    """Clip segment ``ab`` to the visible depth slab, or None if outside."""
    da = (a - eye).dot(camera.vector)
    db = (b - eye).dot(camera.vector)
    t0, t1 = 0.0, 1.0
    for bound, sign in ((view.near_depth, 1), (view.view_depth, -1)):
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
