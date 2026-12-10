"""Frame geometry and masks shared by the Fionn sprite converters.

Mark's walk-cycle drawing (23 frames of 420 x 560) becomes 192 x 224
frames for the native 1024 x 768 episode, the figure 208 px tall standing
on the bottom rows. :func:`masks` splits a drawing frame into its ink
lines and its silhouette; :mod:`fionn_tones` does the rest.
"""

from __future__ import annotations

import cv2
import numpy as np

FRAME_W, FRAME_H = 192, 224    # native 1024 x 768 episode: 1 x 1 pixels
FIGURE_H = 208
TOP, FEET = 29, 532            # figure extent in the 560 px source frames


def masks(rgb: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Ink (dark pixels) and silhouette (all not reachable from the frame's
    corners without crossing ink, after closing small gaps) as 0/1 arrays."""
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
