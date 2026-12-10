"""Extract the Tir Na Nog road network from a photo/scan of the printed map.

Pipeline:
1. rectify: the map is a perspective view of a square grid. North-south
   roads converge on a vanishing point above the map; east-west roads are
   parallel. Sending both vanishing points to infinity and aligning their
   directions with the axes gives a top-down (affine-correct) image.
2. detect roads with a stripe matched filter (bright core between two dark
   pen outlines), in two widths: normal and the thin pale southern roads.
3. remove label scrolls (large filled cream areas), merge collinear pieces,
   prune isolated fragments and snap endpoints onto the roads they meet.
4. detect coloured door/portal dots (red cave door, green tunnel/transport,
   blue invisible door) and attach each to the nearest road.

Output: JSON with segments and doors in rectified pixels plus a debug overlay.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from roadfilter import (  # noqa: E402
    merge_collinear,
    prune,
    road_colour,
    segments,
    snap,
    stripe_response,
)

ROI = np.array([(178, 900), (1535, 900), (1335, 212), (415, 212)], np.int32)


# ------------------------------------------------------------ rectification
def vanishing_point(lines: np.ndarray) -> np.ndarray:
    """Least-squares intersection of line segments (length-weighted)."""
    rows = []
    for x1, y1, x2, y2 in lines:
        l = np.cross([x1, y1, 1.0], [x2, y2, 1.0])
        rows.append(l / np.linalg.norm(l[:2]) * np.sqrt(np.hypot(x2 - x1, y2 - y1)))
    return np.linalg.svd(np.array(rows))[2][-1]


def rectify(img: np.ndarray, out_w: int = 1500):
    """Undo the map's perspective: find both vanishing points from the
    road lines, send them to infinity and align them with the axes.
    Returns the top-down image (``out_w`` wide) and the homography used."""
    from skimage.morphology import skeletonize
    mask = road_colour(img).astype(np.uint8)
    roi = np.zeros_like(mask)
    cv2.fillPoly(roi, [ROI], 1)
    mask = cv2.morphologyEx(mask & roi, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    sk = (skeletonize(mask > 0) * 255).astype(np.uint8)
    lines = cv2.HoughLinesP(sk, 1, np.pi / 720, 25, None, 45, 4).reshape(-1, 4).astype(float)
    ang = np.degrees(np.arctan2(lines[:, 3] - lines[:, 1], lines[:, 2] - lines[:, 0])) % 180
    v_ns = vanishing_point(lines[(ang > 50) & (ang < 130)])
    v_ew = vanishing_point(lines[(ang < 10) | (ang > 170)])
    horizon = np.cross(v_ns, v_ew)
    H1 = np.array([[1, 0, 0], [0, 1, 0], horizon / horizon[2]])
    d_ns, d_ew = (H1 @ v_ns)[:2], (H1 @ v_ew)[:2]
    d_ns, d_ew = d_ns / np.linalg.norm(d_ns), d_ew / np.linalg.norm(d_ew)
    if d_ew[0] < 0:
        d_ew = -d_ew
    if d_ns[1] > 0:
        d_ns = -d_ns
    A = np.eye(3)
    A[:2, :2] = np.linalg.inv(np.column_stack([d_ew, -d_ns]))
    H = A @ H1
    P = np.c_[ROI, np.ones(4)] @ H.T
    P = P[:, :2] / P[:, 2:]
    mn, mx = P.min(0), P.max(0)
    s = out_w / (mx - mn)[0]
    T = np.array([[s, 0, -mn[0] * s + 20], [0, s, -mn[1] * s + 20], [0, 0, 1]])
    Hf = T @ H
    size = (int((mx - mn)[0] * s) + 40, int((mx - mn)[1] * s) + 40)
    return cv2.warpPerspective(img, Hf, size), Hf


# ------------------------------------------------------------ roads
def label_mask(img: np.ndarray) -> np.ndarray:
    """Large filled cream areas (scrolls, parchment) that are not roads."""
    cream = road_colour(img).astype(np.uint8)
    blobs = cv2.morphologyEx(cream, cv2.MORPH_OPEN, np.ones((17, 17), np.uint8))
    return cv2.dilate(blobs, np.ones((9, 9), np.uint8)) > 0


def detect_roads(img: np.ndarray):
    """Find the roads on the rectified map with the stripe filter, in
    two widths (normal and the thin pale southern roads), drop the label
    scrolls, merge collinear pieces and prune fragments. Returns the
    horizontal and vertical segments as (axis, start, end) in pixels."""
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    g = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(g)
    col = road_colour(img).astype(np.float32)
    labels = label_mask(img)
    H, V = [], []
    for half_core, flank, min_len in ((2, (3, 7), 26), (1, (2, 5), 30)):   # normal, thin
        rh = stripe_response(g, True, half_core, flank, run=21, min_core=150)
        rv = stripe_response(g, False, half_core, flank, run=17, min_core=150)
        bh = ((rh > 32) & (cv2.blur(col, (1, 5)) > 0.5) & ~labels).astype(np.uint8)
        bv = ((rv > 32) & (cv2.blur(col, (5, 1)) > 0.5) & ~labels).astype(np.uint8)
        bh = cv2.morphologyEx(bh, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (25, 1)))
        bv = cv2.morphologyEx(bv, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, 19)))
        H += segments(bh, True, min_len)
        V += segments(bv, False, min_len - 8)
    H, V = merge_collinear(H), merge_collinear(V)
    H, V = prune(H, V)
    H, V = snap(H, V)
    return merge_collinear(H), merge_collinear(V)


# ------------------------------------------------------------ doors
DOT_COLOURS = {   # HSV ranges (OpenCV hue 0-179); the paint is muted
    "cave_door": [((0, 70, 100), (15, 255, 255)), ((168, 70, 100), (179, 255, 255))],
    "tunnel": [((45, 60, 60), (95, 255, 230))],
    "invisible": [((96, 70, 60), (130, 255, 255))],
}


def detect_doors(img: np.ndarray, H, V, max_dist=26):
    """Coloured ellipses on cream paper next to a road.

    Grass shares the dots' hues, so a candidate must also be small,
    ellipse-like (fill ratio of its bounding box) and surrounded by a mostly
    light ring, i.e. drawn on the road-side paper rather than on landscape.
    """
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    light = (cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) > 165) | road_colour(img)
    doors = []
    for kind, ranges in DOT_COLOURS.items():
        m = np.zeros(hsv.shape[:2], np.uint8)
        for lo, hi in ranges:
            m |= cv2.inRange(hsv, np.array(lo), np.array(hi))
        m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
        n, lab, st, cen = cv2.connectedComponentsWithStats(m, 8)
        for i in range(1, n):
            x, y, w, h, a = st[i]
            if not (6 <= w <= 18 and 5 <= h <= 15 and a >= 20 and a / (w * h) >= 0.5):
                continue
            blob = (lab[max(0, y - 6):y + h + 6, max(0, x - 6):x + w + 6] == i).astype(np.uint8)
            ring = cv2.dilate(blob, np.ones((11, 11), np.uint8)) - cv2.dilate(blob, np.ones((5, 5), np.uint8))
            lit = light[max(0, y - 6):y + h + 6, max(0, x - 6):x + w + 6]
            if ring.sum() == 0 or (lit & (ring > 0)).sum() / ring.sum() < 0.6:
                continue
            cx, cy = cen[i]
            road = nearest_road(cx, cy, H, V)
            if road and road["dist"] <= max_dist:
                doors.append({"kind": kind, "dot": [round(float(cx), 1), round(float(cy), 1)], **road})
    return doors


def nearest_road(x, y, H, V):
    """The road point nearest pixel (x, y): its distance, the point and
    which side of the road (x, y) lies on."""
    best = None
    for horizontal, segs in ((True, H), (False, V)):
        for c, a0, a1 in segs:
            along, across = (x, y) if horizontal else (y, x)
            a = min(max(along, a0), a1)
            d = float(np.hypot(along - a, across - c))
            if best is None or d < best["dist"]:
                p = (a, c) if horizontal else (c, a)
                best = {"dist": round(d, 1), "attach": [round(float(p[0]), 1), round(float(p[1]), 1)],
                        "side": side(x, y, p, horizontal)}
    return best


def side(x, y, p, horizontal):
    """Which side of the road the dot is drawn on (where the door leads)."""
    if horizontal:
        return "N" if y < p[1] else "S"
    return "W" if x < p[0] else "E"


# ------------------------------------------------------------ main
def main() -> None:
    """Read the map image named on the command line and write the roads."""
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("map_image", type=Path)
    ap.add_argument("--out", type=Path, default=Path(".tnn_cache/roads_from_map.json"))
    ap.add_argument("--debug", type=Path, default=Path(".tnn_cache/roads_overlay.jpg"))
    args = ap.parse_args()
    img = cv2.imread(str(args.map_image))
    rect, Hm = rectify(img)
    H, V = detect_roads(rect)
    doors = detect_doors(rect, H, V)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps({
        "units": "rectified map pixels; x east, y south",
        "homography": Hm.tolist(),
        "horizontal": [[round(float(c), 1), round(float(a0), 1), round(float(a1), 1)] for c, a0, a1 in H],
        "vertical": [[round(float(c), 1), round(float(a0), 1), round(float(a1), 1)] for c, a0, a1 in V],
        "doors": doors}, indent=1), "utf-8")
    dbg = rect.copy()
    for c, a0, a1 in H:
        cv2.line(dbg, (int(a0), int(c)), (int(a1), int(c)), (0, 0, 255), 2)
    for c, a0, a1 in V:
        cv2.line(dbg, (int(c), int(a0)), (int(c), int(a1)), (255, 0, 0), 2)
    colours = {"cave_door": (0, 0, 255), "tunnel": (0, 200, 0), "invisible": (255, 128, 0)}
    for d in doors:
        cv2.circle(dbg, tuple(int(v) for v in d["dot"]), 9, colours[d["kind"]], 2)
        cv2.line(dbg, tuple(int(v) for v in d["dot"]), tuple(int(v) for v in d["attach"]),
                 (255, 255, 255), 1)
    cv2.imwrite(str(args.debug), dbg)
    print(f"{len(H)} horizontal, {len(V)} vertical segments, {len(doors)} doors -> {args.out}")


if __name__ == "__main__":
    main()
