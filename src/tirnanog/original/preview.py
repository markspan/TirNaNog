"""A picture of a decoded world: regions, roads, doors and objects.

Needs opencv (``pip install opencv-python-headless``); only used by
``tools/extract_world.py --png``.
"""

from __future__ import annotations

from pathlib import Path

SCALE, PAD = 8, 20          # pixels per world unit, border in pixels
BACKGROUND = 236
REGION, REGION_TEXT = (200, 200, 200), (0, 0, 150)
ROAD = (0, 0, 0)
DOOR_LOCKED, DOOR_OPEN = (0, 0, 200), (0, 150, 0)
OBJECT, OBJECT_TEXT = (200, 0, 200), (150, 0, 150)


def render_png(world: dict, path: Path) -> None:
    """Draw ``world`` (a world JSON) to ``path``, north up."""
    import cv2
    import numpy as np
    pts = [p for seg in world["paths"] for p in seg]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    x0, y1 = min(xs), max(ys)
    w, h = int((max(xs) - x0) * SCALE) + 2 * PAD, int((y1 - min(ys)) * SCALE) + 2 * PAD
    img = np.full((h, w, 3), BACKGROUND, np.uint8)

    def px(p) -> tuple[int, int]:
        """A world point in image pixels."""
        return int((p[0] - x0) * SCALE) + PAD, int((y1 - p[1]) * SCALE) + PAD

    for r in world["regions"]:
        a, b = px((r["rect"][0], r["rect"][3])), px((r["rect"][2], r["rect"][1]))
        cv2.rectangle(img, a, b, REGION, 1)
        cv2.putText(img, r["name"].lower(), (a[0] + 4, a[1] + 16), 0, 0.5, REGION_TEXT, 1)
    for a, b in world["paths"]:
        cv2.line(img, px(a), px(b), ROAD, 3)
    for d in world["doors"]:
        cv2.circle(img, px(d["pos"]), 6, DOOR_LOCKED if d.get("locked") else DOOR_OPEN, 2)
    for i in world["items"]:
        if "pos" not in i:
            # Hidden until revealed (gifts, treasures, the torc): no place yet.
            continue
        p = px(i["pos"])
        cv2.circle(img, p, 4, OBJECT, -1)
        cv2.putText(img, i["name"].lower(), (p[0] + 5, p[1] - 4), 0, 0.35, OBJECT_TEXT, 1)
    cv2.imwrite(str(path), img)
