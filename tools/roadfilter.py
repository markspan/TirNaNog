"""Detect axis-aligned roads on the rectified map with a stripe matched filter.

A road in cross-section is a bright core flanked by two thin dark outlines.
For each pixel we compare the mean of the core with the mean of the two
flanks, then require the response to persist along the road direction.
"""
import cv2
import numpy as np


def stripe_response(gray: np.ndarray, horizontal: bool, half_core=2, flank=(3, 7),
                    run=21, min_core=165) -> np.ndarray:
    """Bright core with a dark line on *both* sides within ``flank`` px.

    The flank value is a minimum over the band, so a 1 px pen outline on a
    light background still counts; the response is the core brightness minus
    the brighter of the two flanks, so both outlines must be present.
    """
    g = gray.astype(np.float32)
    if not horizontal:
        g = g.T
    core = cv2.blur(g, (1, 2 * half_core + 1))
    H = g.shape[0]
    def shifted(d):
        """The image shifted ``d`` rows (padded white)."""
        out = np.full_like(g, 255.0)
        if d > 0:
            out[:-d] = g[d:]
        else:
            out[-d:] = g[:H + d]
        return out
    below = np.min([shifted(d) for d in range(flank[0], flank[1] + 1)], axis=0)
    above = np.min([shifted(-d) for d in range(flank[0], flank[1] + 1)], axis=0)
    resp = core - np.maximum(below, above)
    resp = np.where(core > min_core, resp, 0)
    resp = cv2.blur(resp, (run, 1))                       # persist along road
    return resp if horizontal else resp.T


def segments(binary: np.ndarray, horizontal: bool, min_len: int):
    """Connected blobs of ``binary`` that are long and thin along the
    axis, as (axis, start, end) in pixels."""
    n, _, st, _ = cv2.connectedComponentsWithStats(binary.astype(np.uint8), 8)
    out = []
    for i in range(1, n):
        x, y, w, h, _ = st[i]
        if horizontal and w >= min_len and h <= 14:
            out.append((y + h / 2, x, x + w))
        if not horizontal and h >= min_len and w <= 14:
            out.append((x + w / 2, y, y + h))
    return out


def road_colour(bgr: np.ndarray) -> np.ndarray:
    """Cream road paint: warm (R >> B) and light."""
    b, g, r = [bgr[..., i].astype(int) for i in range(3)]
    return (r >= 215) & (g >= 170) & (r - b >= 80)


def touches(seg, other, horizontal, tol=9):
    """Does horizontal/vertical ``seg`` meet perpendicular ``other``?"""
    c, a0, a1 = seg
    oc, o0, o1 = other
    return (a0 - tol <= oc <= a1 + tol) and (o0 - tol <= c <= o1 + tol)


def prune(H, V, rounds=3, min_iso=60):
    """Drop segments that touch nothing perpendicular, unless they are long."""
    for _ in range(rounds):
        H2 = [h for h in H if (h[2] - h[1]) >= min_iso * 2
              or any(touches(h, v, True) for v in V)]
        V2 = [v for v in V if (v[2] - v[1]) >= min_iso * 2
              or any(touches(v, h, False) for h in H)]
        if len(H2) == len(H) and len(V2) == len(V):
            break
        H, V = H2, V2
    return H, V


def snap(H, V, tol=10):
    """Extend/trim endpoints onto the perpendicular road they nearly meet."""
    def adjust(segs, perp):
        """Snap each segment end in ``segs`` onto a perpendicular segment of
        ``perp`` within ``tol``."""
        out = []
        for c, a0, a1 in segs:
            for end in (0, 1):
                a = (a0, a1)[end]
                best = None
                for oc, o0, o1 in perp:
                    if abs(oc - a) <= tol and o0 - tol <= c <= o1 + tol:
                        if best is None or abs(oc - a) < abs(best - a):
                            best = oc
                if best is not None:
                    if end == 0:
                        a0 = best
                    else:
                        a1 = best
            out.append((c, a0, a1))
        return out
    return adjust(H, V), adjust(V, H)


def merge_collinear(segs, ctol=4, gap=6):
    """Merge segments on (nearly) the same line that overlap or nearly touch."""
    segs = sorted(segs)
    out = []
    for c, a0, a1 in segs:
        for i, (oc, o0, o1) in enumerate(out):
            if abs(oc - c) <= ctol and a0 <= o1 + gap and o0 <= a1 + gap:
                w0, w1 = o1 - o0, a1 - a0
                out[i] = ((oc * w0 + c * w1) / max(w0 + w1, 1), min(o0, a0), max(o1, a1))
                break
        else:
            out.append((c, a0, a1))
    return out
