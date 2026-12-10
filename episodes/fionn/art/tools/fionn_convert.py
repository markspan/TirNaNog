"""Convert Mark's Fionn walk-cycle drawing into game frames (line split, masks).

Target conventions (measured from the original hero): 48 x 56 frame, figure
about 52 px tall standing on the bottom rows, 1-pixel ink lines over opaque
paper, 14 walk frames.

Per frame:
1. ink = dark pixels (all channels low; the green ground line is excluded),
2. silhouette = everything not reachable from the border without crossing
   ink (flood fill after closing small gaps),
3. both are reduced to the target size with area averaging, so a line's
   darkness becomes coverage; the silhouette is thresholded at 50 %, lines
   at a lower coverage so thin strokes survive, then thinned to 1 px,
4. sprite = silhouette edge + interior lines as ink, silhouette as paper.
"""
from __future__ import annotations

import sys

import cv2
import numpy as np
from skimage.morphology import skeletonize

FRAME_W, FRAME_H = 192, 224    # native 1024 x 768 episode: 1 x 1 pixels
FIGURE_H = 208
TOP, FEET = 29, 532            # figure extent in the 560 px source frames
LINE_COVERAGE = 0.16           # fraction of a target pixel that must be line


def masks(rgb: np.ndarray):
    ink = (rgb.max(axis=2) < 110).astype(np.uint8)
    closed = cv2.dilate(ink, np.ones((5, 5), np.uint8))
    h, w = closed.shape
    flood = closed.copy()
    ff = np.zeros((h + 2, w + 2), np.uint8)
    for seed in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)):
        if flood[seed[1], seed[0]] == 0:
            cv2.floodFill(flood, ff, seed, 2)
    outside = flood == 2
    silhouette = (~outside).astype(np.uint8)
    silhouette = cv2.erode(silhouette, np.ones((3, 3), np.uint8))  # undo closing growth
    return ink, silhouette


def to_sprite(rgb: np.ndarray, x_centre: float) -> np.ndarray:
    """Return a FRAME_H x FRAME_W array: 0 transparent, 1 paper, 2 ink."""
    ink, sil = masks(rgb)
    s = FIGURE_H / (FEET - TOP)
    # crop a box of the target aspect around the figure, centred on x_centre
    box_h = FEET - TOP
    box_w = FRAME_W / s
    x0 = int(round(x_centre - box_w / 2))
    crop = lambda m: np.pad(m, ((0, 0), (200, 200)))[TOP:FEET, x0 + 200:x0 + 200 + int(round(box_w))]
    ink_c, sil_c = crop(ink).astype(np.float32), crop(sil).astype(np.float32)
    size = (FRAME_W, FIGURE_H)
    ink_s = cv2.resize(ink_c, size, interpolation=cv2.INTER_AREA)
    sil_s = cv2.resize(sil_c, size, interpolation=cv2.INTER_AREA) > 0.5
    lines = skeletonize(ink_s > LINE_COVERAGE)
    edge = sil_s & ~cv2.erode(sil_s.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
    out = np.zeros((FRAME_H, FRAME_W), np.uint8)
    body = np.zeros((FIGURE_H, FRAME_W), np.uint8)
    body[sil_s] = 1
    body[(lines | edge) & sil_s] = 2
    out[FRAME_H - FIGURE_H - 1:FRAME_H - 1] = body
    return out
