"""Self-checks of the decoded map.

The decoding conventions (frames, rotations, the grid) are only right if
the roads of neighbouring areas meet at their shared borders. This counts
how many do: a road end on an inner border must meet another area's road
end at exactly the same point.
"""

from __future__ import annotations

from collections.abc import Mapping

from .frames import AREA_RAW, BORDER, UNIT, Frame
from .records import Area

MEET_DISTANCE = 1e-6        # world units: road ends must meet exactly


def border_check(areas: Mapping[int, Area], grid: Mapping[int, tuple[int, int]]) -> dict:
    """Roads reaching an inner area border must meet a road end in the
    neighbouring area. Returns the matched and unmatched counts."""
    ends = []
    for n, (gx, gy) in grid.items():
        f = Frame((gx * AREA_RAW, gy * AREA_RAW), areas[n].rot)
        for roads, east_west in ((areas[n].ew, True), (areas[n].ns, False)):
            for axis, e1, e2 in roads:
                line = f.road(axis, e1, e2, east_west)
                ends += [(n, tuple(p)) for e, p in zip((e1, e2), line, strict=True) if e in BORDER]
    lo = (min(min(g) for g in grid.values()) * AREA_RAW + 1) / UNIT
    hi = ((max(max(g) for g in grid.values()) + 1) * AREA_RAW - 2) / UNIT
    matched = unmatched = 0
    for n, (x, y) in ends:
        if not (lo < x < hi and lo < y < hi):
            continue                    # the outer edge of the world
        if any(o != n and abs(x - px) + abs(y - py) <= MEET_DISTANCE for o, (px, py) in ends):
            matched += 1
        else:
            unmatched += 1
    return {"border_road_ends_matched": matched, "unmatched": unmatched}
