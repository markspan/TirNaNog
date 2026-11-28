"""Self-checks of the decoded map.

The decoding conventions (frames, rotations, the grid) are only right if
the roads of neighbouring areas meet at their shared borders. This counts
how many do.
"""

from __future__ import annotations

from typing import Mapping

from .frames import AREA_RAW, Frame
from .records import Area

MEET_DISTANCE = 2.5         # half values: road ends this close meet
BORDER = (0, 255)           # a road end on the area border


def border_check(areas: Mapping[int, Area], grid: Mapping[int, tuple[int, int]]) -> dict:
    """Roads reaching an inner area border must meet a road end in the
    neighbouring area. Returns the matched and unmatched counts."""
    ends = []
    for n, (gx, gy) in grid.items():
        f = Frame((gx * AREA_RAW, gy * AREA_RAW), areas[n].rot)
        for axis, e1, e2 in areas[n].ew:
            ends += [(n, f.raw(e, axis)) for e in (e1, e2) if e in BORDER]
        for axis, e1, e2 in areas[n].ns:
            ends += [(n, f.raw(axis, e)) for e in (e1, e2) if e in BORDER]
    lo = min(min(g) for g in grid.values()) * AREA_RAW
    hi = (max(max(g) for g in grid.values()) + 1) * AREA_RAW - 1
    matched = unmatched = 0
    for n, (x, y) in ends:
        if not (lo < x < hi and lo < y < hi):
            continue                    # the outer edge of the world
        if any(o != n and abs(x - px) + abs(y - py) <= MEET_DISTANCE for o, (px, py) in ends):
            matched += 1
        else:
            unmatched += 1
    return {"border_road_ends_matched": matched, "unmatched": unmatched}
