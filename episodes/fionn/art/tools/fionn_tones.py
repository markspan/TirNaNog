"""Part-aware conversion of Mark's Fionn drawing to game frames.

The original hero reads at its size because it is designed in masses (solid
ink hair and trousers against outlined skin and cloth), not because every
line survives. So:

1. split each frame into the closed regions of the line art,
2. give each region a *part* (hair, face, cloak, stocking, ...): frame 0 is
   labelled by hand from its region ids, later frames inherit parts from
   the previous frame by pixel overlap,
3. each part has a tone: solid ink or paper,
4. keep only the lines that separate *different* parts; folds and pleats
   inside one part are dropped,
5. reduce to the frame size (:data:`fionn_convert.FRAME_W` x ``FRAME_H``)
   by area averaging and threshold.
"""
from __future__ import annotations

import cv2
import numpy as np
from fionn_convert import FEET, FIGURE_H, FRAME_H, FRAME_W, TOP, masks
from skimage.morphology import skeletonize

INK_PARTS = {"hair", "stocking", "garter", "belt", "lining"}

# Frame 0 region id -> part (from regions0.png).
FRAME0 = {
    2: "hair", 5: "hair", 15: "face", 13: "face",   # 15: front lock kept light so the face reads
    27: "torso", 31: "torso", 33: "torso", 35: "torso", 36: "torso", 38: "torso",
    40: "arm", 47: "arm", 45: "arm", 65: "arm",
    37: "cloak", 50: "lining", 49: "belt",
    53: "skirt", 54: "skirt", 56: "skirt", 61: "skirt", 73: "thigh", 75: "skirt",
    78: "garter", 80: "garter", 83: "stocking", 84: "panel", 88: "thigh",
    94: "stocking", 106: "boot", 107: "boot", 111: "boot",
}
# Hand labels for later keyframes (from regions_keys.png); they stop the
# overlap tracking from swapping the legs where they cross. Regions not
# listed still inherit from the previous frame.
KEYFRAMES = {
    0: FRAME0,
    6: {2: "hair", 6: "hair", 13: "face", 17: "face", 30: "torso", 31: "torso",
        38: "torso", 40: "arm", 69: "arm", 43: "cloak", 72: "lining",
        53: "skirt", 54: "skirt", 55: "skirt", 56: "skirt", 57: "skirt",
        73: "garter", 77: "garter", 78: "garter", 84: "stocking", 86: "stocking",
        75: "panel", 101: "boot", 109: "boot", 112: "boot"},
    12: {2: "hair", 6: "hair", 13: "face", 20: "face", 28: "torso", 35: "torso",
         37: "torso", 29: "cloak", 33: "cloak", 76: "cloak", 34: "arm", 43: "arm",
         44: "arm", 45: "arm", 56: "arm", 46: "belt", 52: "skirt", 53: "skirt",
         54: "skirt", 55: "skirt", 65: "skirt", 48: "panel", 63: "garter",
         82: "garter", 84: "garter", 87: "stocking", 92: "stocking",
         102: "boot", 103: "boot", 107: "boot"},
    18: {2: "hair", 6: "hair", 13: "face", 17: "face", 25: "torso", 33: "torso",
         34: "torso", 26: "cloak", 65: "lining", 45: "arm", 46: "arm", 48: "arm",
         49: "arm", 50: "arm", 59: "arm", 67: "skirt", 71: "skirt", 72: "garter",
         73: "garter", 80: "garter", 79: "thigh", 87: "stocking",
         97: "boot", 105: "boot", 108: "boot"},
}
PARTS = sorted({p for k in KEYFRAMES.values() for p in k.values()})
PART_ID = {p: i + 1 for i, p in enumerate(PARTS)}          # 0 = none


def regions(rgb: np.ndarray) -> tuple[np.ndarray, np.ndarray, int, np.ndarray, np.ndarray]:
    """Ink, silhouette and the closed regions inside the line art (count,
    label image and stats, as :func:`cv2.connectedComponentsWithStats`)."""
    ink, sil = masks(rgb)
    inside = ((sil > 0) & (ink == 0)).astype(np.uint8)
    inside = cv2.erode(inside, np.ones((2, 2), np.uint8))   # same ids as regions0.png
    n, lab, st, _ = cv2.connectedComponentsWithStats(inside, 4)
    return ink, sil, n, lab, st


def part_map(lab, n, assign) -> np.ndarray:
    """Pixel map of part ids from a region -> part assignment."""
    lut = np.zeros(n, np.int32)
    for r, p in assign.items():
        lut[r] = PART_ID[p]
    return lut[lab]


def inherit(prev_parts: np.ndarray, lab, n, st) -> dict[int, str]:
    """Give each region the part it overlaps most in the previous frame."""
    out = {}
    for r in range(1, n):
        if st[r, 4] < 30:
            continue
        ids = prev_parts[lab == r]
        ids = ids[ids > 0]
        if ids.size:
            out[r] = PARTS[np.bincount(ids).argmax() - 1]
    return out


def tone_frame(rgb, parts: np.ndarray, ink: np.ndarray, sil: np.ndarray):
    """Full-resolution tone image: 0 outside, 1 paper, 2 ink."""
    # spread parts over the line pixels so every line knows its neighbours
    k = np.ones((7, 7), np.uint8)
    hi = cv2.dilate(parts.astype(np.uint8), k)
    parts_masked = np.where(parts > 0, parts, 255).astype(np.uint8)
    lo = cv2.erode(parts_masked, k)
    boundary = (ink > 0) & ((hi != lo) | (lo == 255))     # between parts or at the edge
    tone = np.zeros(parts.shape, np.uint8)
    tone[sil > 0] = 1
    for p in INK_PARTS:
        if p in PART_ID:
            tone[parts == PART_ID[p]] = 2
    return tone, boundary


def reduce(tone: np.ndarray, boundary: np.ndarray, x_centre: float) -> np.ndarray:
    """One frame at game size from its tones (0 outside, 1 paper, 2 solid
    ink) and part boundaries, cropped around ``x_centre``."""
    s = FIGURE_H / (FEET - TOP)
    box_w = FRAME_W / s
    x0 = round(x_centre - box_w / 2)

    def crop(m: np.ndarray) -> np.ndarray:
        """The figure's box out of mask ``m``, padded so it never runs off."""
        m = np.pad(m, ((0, 0), (200, 200)))
        return m[TOP:FEET, x0 + 200:x0 + 200 + round(box_w)].astype(np.float32)

    size = (FRAME_W, FIGURE_H)
    solid = cv2.resize(crop(tone == 2), size, interpolation=cv2.INTER_AREA) > 0.45
    paper = cv2.resize(crop(tone >= 1), size, interpolation=cv2.INTER_AREA) > 0.5
    lines = skeletonize(cv2.resize(crop(boundary), size, interpolation=cv2.INTER_AREA) > 0.14)
    edge = paper & ~cv2.erode(paper.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
    body = np.zeros((FIGURE_H, FRAME_W), np.uint8)
    body[paper] = 1
    body[(solid | lines | edge) & paper] = 2
    out = np.zeros((FRAME_H, FRAME_W), np.uint8)
    out[FRAME_H - FIGURE_H - 1:FRAME_H - 1] = body
    return out


def convert_cycle(paths: list[str]) -> list[np.ndarray]:
    """The walk cycle's drawing frames as game frames, parts carried from
    frame to frame and every frame centred on the cycle's mean position."""
    rgbs = [cv2.imread(p)[..., ::-1] for p in paths]
    xs = [np.nonzero(masks(r)[0][TOP:FEET - 15])[1].mean() for r in rgbs]
    xc = float(np.mean(xs))
    out, prev = [], None
    for i, rgb in enumerate(rgbs):
        ink, sil, n, lab, st = regions(rgb)
        assign = {} if i == 0 else inherit(prev, lab, n, st)
        assign.update(KEYFRAMES.get(i, {}))
        parts = part_map(lab, n, assign)
        tone, boundary = tone_frame(rgb, parts, ink, sil)
        out.append(reduce(tone, boundary, xc))
        prev = parts
    return out
