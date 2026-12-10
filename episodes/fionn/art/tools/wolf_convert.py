"""Convert Mark's own 8-frame wolf walk (pencil, 2 x 4 panels) to game sprites.

Pipeline, per panel:
1. **Strokes by hysteresis**: pixels clearly darker than the local paper
   (STRONG) seed a stroke; fainter pixels (WEAK) are kept only where they
   connect to a seed. Faint parts of real strokes survive; the free-floating
   construction circles and pencil specks do not. The drawn ground line is
   removed (it would wall off the paper under the paws).
2. **Centrelines** at full resolution (skeletonize), so line quality is
   decided where the drawing has detail, not after shrinking.
3. **Gap joining**: stroke ends that point at each other across a gap of up
   to JOIN px are connected, closest pairs first, each end used once. That
   closes the sketchy outline so the body can be filled.
4. **Silhouette**: everything not reachable from the panel border.
5. **Reduction**: centreline pixels are mapped onto the target grid (so a
   continuous source line stays continuous), the silhouette is area-reduced,
   then everything is mirrored to face right.

All frames share one scale (FIGURE_H for the tallest frame) and each stands
on its own paws. Output per frame: 0 transparent, 1 paper, 2 ink.
``dark=True`` gives Bran: ink coat with paper detail lines.
"""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
from skimage.morphology import skeletonize

SRC = str(Path(__file__).resolve().parents[1] / "source" / "wolf_walk.png")
YS, XS = [0, 362, 770, 1182, 1601], [0, 497, 993]
STRONG, WEAK = 30, 15          # darkness below local paper, 0-255
JOIN, EXTEND = 48, 30          # px: careful joining, for the visible lines
JOIN_FILL, EXTEND_FILL = 62, 44  # px: aggressive joining, only to find the body area
MIN_STROKE = 30                # px: shorter strokes are specks
FIGURE_H = 118
FRAME_W, FRAME_H = 176, 124
_N8 = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]


def panels() -> list[np.ndarray]:
    """The eight wolf panels of the drawing as greyscale, padded to one height."""
    g = cv2.cvtColor(cv2.imread(SRC), cv2.COLOR_BGR2GRAY)
    out = [g[YS[r] + 4:YS[r + 1] - 4, XS[c] + 4:XS[c + 1] - 4][:, :489]
           for r in range(4) for c in range(2)]
    h = max(p.shape[0] for p in out)               # pad, never crop: rows differ
    # a white margin on top: the top-row wolves touch the panel edge
    return [np.pad(p, ((24, h - p.shape[0]), (0, 0)), constant_values=255) for p in out]


def strokes(gray: np.ndarray) -> np.ndarray:
    """Hysteresis-thresholded pencil strokes without the ground line."""
    d = cv2.medianBlur(gray, 41).astype(int) - gray.astype(int)
    weak = (d > WEAK).astype(np.uint8)
    # the drawn ground line: long and horizontal, but only near the bottom;
    # higher up a long horizontal stroke is the wolf's back and must stay
    ground = cv2.morphologyEx(weak, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (120, 1)))
    ground[: int(weak.shape[0] * 0.8)] = 0
    weak &= ~cv2.dilate(ground, np.ones((7, 1), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(weak, 8)
    seeded = np.zeros(n, bool)
    seeded[np.unique(lab[(d > STRONG) & (weak > 0)])] = True
    seeded[0] = False
    keep = seeded[lab] & (st[lab, 4] >= MIN_STROKE)
    return keep.astype(np.uint8)


def endpoints(skel: np.ndarray):
    """Skeleton ends with their outward direction (unit vector)."""
    nb = cv2.filter2D(skel.astype(np.uint8), -1, np.ones((3, 3), np.float32)) - skel
    ys, xs = np.nonzero((skel > 0) & (nb == 1))
    out = []
    for y, x in zip(ys, xs, strict=True):
        # walk back a few pixels along the stroke to estimate its direction
        path, (cy, cx), prev = [(y, x)], (y, x), None
        for _ in range(8):
            nxt = [(cy + dy, cx + dx) for dy, dx in _N8
                   if 0 <= cy + dy < skel.shape[0] and 0 <= cx + dx < skel.shape[1]
                   and skel[cy + dy, cx + dx] and (cy + dy, cx + dx) != prev
                   and (cy + dy, cx + dx) not in path]
            if not nxt:
                break
            prev, (cy, cx) = (cy, cx), nxt[0]
            path.append((cy, cx))
        v = np.array([x - path[-1][1], y - path[-1][0]], float)
        n = np.linalg.norm(v)
        out.append(((x, y), v / n if n else v))
    return out


def join_gaps(skel: np.ndarray, join: int | None = None, extend: int | None = None) -> np.ndarray:
    """Connect stroke ends that face each other across a small gap
    (``join``) and extend loose ends along their stroke (``extend``)."""
    join, extend = join or JOIN, extend or EXTEND
    ends = endpoints(skel)
    pairs = []
    for i in range(len(ends)):
        (p, u) = ends[i]
        for j in range(i + 1, len(ends)):
            (q, v) = ends[j]
            gap = np.array(q, float) - np.array(p, float)
            dist = np.linalg.norm(gap)
            if not 2 < dist <= join:
                continue
            g = gap / dist
            # both ends must point roughly into the gap
            if u.dot(g) > 0.35 and v.dot(-g) > 0.35:
                pairs.append((dist / (u.dot(g) + v.dot(-g)), i, j))
    used = set()
    out = skel.copy().astype(np.uint8)
    for _, i, j in sorted(pairs):
        if i in used or j in used:
            continue
        used.update((i, j))
        cv2.line(out, ends[i][0], ends[j][0], 1, 1)
    # T-junctions: a stroke that stops just short of another stroke is
    # extended along its own direction until it meets one
    h, w = out.shape
    for k, ((x, y), u) in enumerate(ends):
        if k in used or not u.any():
            continue
        for step in range(3, extend + 1):
            px, py = round(x + u[0] * step), round(y + u[1] * step)
            if not (0 <= px < w and 0 <= py < h):
                break
            if out[py, px] and step > 3:
                cv2.line(out, (x, y), (px, py), 1, 1)
                break
    return out


def silhouette(lines: np.ndarray) -> np.ndarray:
    """Everything the line art encloses: not reachable from the panel's
    edges without crossing a line."""
    wall = cv2.dilate(lines, np.ones((3, 3), np.uint8))
    h, w = wall.shape
    flood = wall.copy()
    mask = np.zeros((h + 2, w + 2), np.uint8)
    for seed in ((0, 0), (w - 1, 0), (0, h // 2), (w - 1, h // 2), (0, h - 1), (w - 1, h - 1),
                 (w // 2, h - 1)):
        if flood[seed[1], seed[0]] == 0:
            cv2.floodFill(flood, mask, seed, 2)
    return (flood != 2).astype(np.uint8)


def analyse(gray: np.ndarray):
    """Visible centrelines (careful joins) and the body area (aggressive joins)."""
    raw = skeletonize(strokes(gray) > 0).astype(np.uint8)
    return join_gaps(raw), silhouette(join_gaps(raw, JOIN_FILL, EXTEND_FILL))


def grow_fill(lines: np.ndarray, target_area: float) -> np.ndarray:
    """Fallback for an outline that still leaks: bridge with growing round
    closings until the body reaches ``target_area`` (a fraction of the other
    frames' median), so one open outline cannot leave Bran half-coated."""
    for close in (9, 13, 17, 21, 27, 33, 41):
        k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (close, close))
        sil = cv2.erode(silhouette(cv2.dilate(lines, k)), k) | lines
        if sil.sum() >= target_area:
            break
    return sil


def convert(dark: bool = False, data: list | None = None) -> list[np.ndarray]:
    """The walk cycle at game size; ``dark`` coats the body in ink (Bran)
    rather than paper (Sceolang). ``data`` reuses :func:`analyse` results."""
    data = data or [analyse(p) for p in panels()]
    median = float(np.median([sil.sum() for _, sil in data]))
    data = [(sk, sil if sil.sum() >= 0.95 * median else grow_fill(sk, 0.97 * median))
            for sk, sil in data]
    tops = [np.nonzero(sk.any(axis=1))[0].min() for sk, _ in data]
    bottoms = [np.nonzero(sk.any(axis=1))[0].max() for sk, _ in data]
    tall = max(b - t for t, b in zip(tops, bottoms, strict=True))
    s = FIGURE_H / tall
    frames = []
    for (skel, sil), ground in zip(data, bottoms, strict=True):
        top = ground - tall
        w = round(skel.shape[1] * s)
        # centrelines: map every source line pixel onto the target grid
        ys, xs = np.nonzero(skel[top:ground + 1])
        line = np.zeros((FIGURE_H + 1, w + 1), bool)
        line[np.clip(np.round(ys * s).astype(int), 0, FIGURE_H),
             np.clip(np.round(xs * s).astype(int), 0, w)] = True
        line = skeletonize(line)[:FIGURE_H, :w]
        body = cv2.resize(sil[top:ground + 1].astype(np.float32), (w, FIGURE_H),
                          interpolation=cv2.INTER_AREA) > 0.5
        edge = body & ~cv2.erode(body.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
        out = np.zeros(body.shape, np.uint8)
        if dark:
            out[body] = 2
            out[line & body & ~edge] = 1           # paper detail lines on an ink coat
        else:
            out[body] = 1
            out[(line | edge) & body] = 2
        out = out[:, ::-1]                         # face right
        frame = np.zeros((FRAME_H, FRAME_W), np.uint8)
        x0 = (FRAME_W - w) // 2
        frame[FRAME_H - FIGURE_H - 2:FRAME_H - 2, x0:x0 + w] = out[:, :FRAME_W - x0]
        frames.append(frame)
    return frames
