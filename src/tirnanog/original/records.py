"""Typed readers for the original game's data records.

Positions inside an area are *half values* (0-255) in the area's own
frame: ``u`` runs east, ``v`` south. The game itself works in map units,
twice the half values. Each reader below names its record layout; the
full story is in docs/reverse-engineering.md.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import NamedTuple

from . import addresses as A
from .memory import Memory

SCAN_LIMIT = 200            # safety cap on records read from one table
TABLE_END = 0xFF            # a road table ends at an axis byte of 0xFF
BORDER_VALUES = (0, 255)    # road ends on the area border

# Exit types ([4] & 0x0F) and flags ([4] & 0xF0).
EXIT_AREA_DOOR = 0          # a door into another area
EXIT_CAVE = 1               # a one-room cave
EXIT_PASSAGES = (2, 3, 4)   # passages of 196, 140 and 222 map units
EXIT_HIDDEN = 0x80          # an invisible door

# Single scenery item flags.
ITEM_AREA_MASK = 0x1F       # the area it belongs to, 0 for every area
ITEM_MIRRORED = 0x20
ITEM_ACTION = 0x40          # drawn by its action code (an action object)


class Road(NamedTuple):
    """A straight road: ``axis`` is its v (east-west roads) or u
    (north-south roads); it runs from ``start`` to ``end`` on the other."""

    axis: int
    start: int
    end: int


@dataclass
class Area:
    """An area record (26 bytes at :data:`~.addresses.AREA_TABLE`)."""

    index: int
    name: str = ""
    scenery_items_ptr: int = 0
    strings_ptr: int = 0
    objects_slot: int = 0
    rot: int = 0                    # local direction + rot = true direction
    sidhe_ptr: int = 0
    background: int = 0
    sky: int = 0
    ground: int = 0
    neighbours: list[int] = field(default_factory=lambda: [0, 0, 0, 0])   # by local side
    ew: list[Road] = field(default_factory=list)
    ns: list[Road] = field(default_factory=list)

    @property
    def style(self) -> dict:
        """Backdrop style for the engine's regions."""
        return {"bg": self.background, "sky": self.sky, "ground": self.ground}


@dataclass(frozen=True)
class ObjectRecord:
    """An object: ``[v][u][gfx][attr][next word]name^``.

    ``gfx`` is its bitmap; ``attr`` bits 0-1 its weapon power, bit 0 a
    weapon, 0x04 the book (wards off faces), 0x08 conspicuous (spoils the
    torc), 0x10 a tool, 0x20 the harp's charm, 0x40 an oracle's ore, 0x80
    shows invisible doors. The text after the name, behind a ``+``, is its
    message.
    """

    addr: int
    v: int
    u: int
    gfx: int
    attr: int
    name: str
    message: str = ""


@dataclass
class Exit:
    """An exit (door) record of 12 bytes, inside a scenery row::

        [v][u][gfx][side<<4 | row item][flags | type][lock][only area]
        [area or colour][v'][u'][facing or link lo][link hi]

    For an area door ``target`` is the area and ``to_v``/``to_u`` the
    arrival; for a cave they are its colours (sky, ground) and object
    list; for a passage ``link`` points at the exit record at the far
    end. ``lock`` is the bitmap of the key object (0: none); a non-zero
    ``only_area`` limits the exit to that area.
    """

    addr: int
    area: int                       # the area it was read for
    v: int
    u: int
    gfx: int
    side: int                       # local side the doorway faces
    slot: int                       # row item it replaces
    flags: int
    type: int
    lock: int
    only_area: int
    target: int
    to_v: int
    to_u: int
    facing: int
    link: int

    @property
    def hidden(self) -> bool:
        """An invisible door (drawn only while $DFCE bit 7 is set)."""
        return bool(self.flags & EXIT_HIDDEN)


@dataclass(frozen=True)
class SceneryString:
    """A scenery row: ``[v][u][cols][area][n][items * n][exit count][exits]``.

    The row is centred on (v, u), ``cols`` map units either way, and is
    seen from any road within 8 units of its edge.
    """

    v: int
    u: int
    cols: int
    items: list[int]
    exit_addrs: list[int]


@dataclass(frozen=True)
class SceneryItem:
    """A single scenery bitmap: ``[v][u][bitmap][flags]``."""

    v: int
    u: int
    bitmap: int
    flags: int

    @property
    def mirrored(self) -> bool:
        """Drawn mirrored."""
        return bool(self.flags & ITEM_MIRRORED)

    @property
    def action(self) -> bool:
        """Drawn by its action (oracle, waterfall, objects handed over...)."""
        return bool(self.flags & ITEM_ACTION)


@dataclass(frozen=True)
class SidheRecord:
    """A Sidhe (20 bytes): +2 direction (local, N E S W = 0..3), +5 N/S and
    +7 E/W position in map units. The rest is run-time state."""

    addr: int
    direction: int
    ns: int
    ew: int


# ------------------------------------------------------------ readers
def read_roads(mem: Memory, a: int, area: int) -> list[Road]:
    """A road table: ``[area filter][axis][start][end]`` records until an
    axis of 0xFF. Filter 0 means every area using the table."""
    out = []
    while mem.b(a + 1) != TABLE_END:
        flt, axis, start, end = mem.bytes(a, 4)
        if flt in (0, area):
            out.append(Road(axis, start, end))
        a += 4
    return out


JUNCTION_MARGIN = 2         # half values a road table extends past a crossing


def meet_at_junctions(roads: list[Road], crossing: list[Road]) -> list[Road]:
    """Trim road ends that overshoot the road they meet.

    The original's road tables store every extent with a margin of
    :data:`JUNCTION_MARGIN` half values: a road joining a crossing road at
    u = 17 runs from 15, one ending at u = 77 runs to 79 (478 of the TAP's
    road ends sit exactly that far past a crossing axis). Taken literally,
    every corner and T-junction grows a stub, the hero walks past the
    junction before he can turn, and the map shows roads poking through.
    An end that lies exactly the margin beyond a road crossing this one is
    moved onto that road's axis. Border ends (0, 255) and dead ends are
    left alone: no crossing road says where they should stop.
    """
    def crossed_at(axis: int, u: int) -> bool:
        """True if a crossing road on ``axis`` spans ``u``."""
        return any(c.axis == axis and min(c.start, c.end) <= u <= max(c.start, c.end)
                   for c in crossing)

    out = []
    for r in roads:
        start, end = r.start, r.end
        lo, hi = (start, end) if start <= end else (end, start)
        if lo not in BORDER_VALUES and crossed_at(lo + JUNCTION_MARGIN, r.axis):
            lo += JUNCTION_MARGIN
        if hi not in BORDER_VALUES and crossed_at(hi - JUNCTION_MARGIN, r.axis):
            hi -= JUNCTION_MARGIN
        out.append(Road(r.axis, lo, hi) if start <= end else Road(r.axis, hi, lo))
    return out


def read_area(mem: Memory, n: int) -> Area:
    """Area record ``n`` (1-based) with its roads."""
    a = A.AREA_TABLE + A.AREA_SIZE * (n - 1)
    name_ptr = mem.w(a + A.AREA_NAME)
    return Area(
        index=n,
        name=mem.text(name_ptr).replace("+", " ") if name_ptr else f"area {n}",
        scenery_items_ptr=mem.w(a + A.AREA_SCENERY_ITEMS),
        strings_ptr=mem.w(a + A.AREA_SCENERY_STRINGS),
        objects_slot=mem.w(a + A.AREA_OBJECTS),
        rot=mem.b(a + A.AREA_ROTATION) & 3,
        sidhe_ptr=mem.w(a + A.AREA_SIDHE),
        background=mem.b(a + A.AREA_BACKGROUND),
        sky=mem.b(a + A.AREA_SKY),
        ground=mem.b(a + A.AREA_GROUND),
        neighbours=mem.bytes(a + A.AREA_NEIGHBOURS, 4),
        **_roads(mem, a, n),
    )


def _roads(mem: Memory, a: int, n: int) -> dict[str, list[Road]]:
    """Area ``n``'s east-west and north-south roads, ends meeting at junctions.

    Both lists are trimmed against the *untrimmed* other list, so the
    result does not depend on which direction is processed first."""
    ew = read_roads(mem, mem.w(a + A.AREA_EW_ROADS), n)
    ns = read_roads(mem, mem.w(a + A.AREA_NS_ROADS), n)
    return {"ew": meet_at_junctions(ew, ns), "ns": meet_at_junctions(ns, ew)}


def read_areas(mem: Memory) -> dict[int, Area]:
    """Every area, by index."""
    return {n: read_area(mem, n) for n in range(1, A.AREA_COUNT + 1)}


def read_objects(mem: Memory, slot: int) -> list[ObjectRecord]:
    """The object list whose head word is at ``slot``. A slot outside the
    head table holds no objects; records outside the record area end the
    list (some areas point at lists the game never reads)."""
    first, last = A.OBJECT_HEADS, A.OBJECT_HEADS + 2 * A.OBJECT_HEAD_COUNT
    if not first <= slot < last:
        return []
    lo, hi = A.OBJECT_RECORDS
    out: list[ObjectRecord] = []
    a, seen = mem.w(slot), set()
    while lo <= a < hi and a not in seen and len(out) < 64:
        seen.add(a)
        v, u, gfx, attr = mem.bytes(a, 4)
        name, _, message = mem.text(a + 6).partition("+")
        out.append(ObjectRecord(a, v, u, gfx, attr, name.strip(),
                                message.replace("+", " ").strip()))
        a = mem.w(a + 4)
    return out


def _strings_with_exits(mem: Memory, area: Area):
    """Walk an area's scenery rows: yields (v, u, cols, filter, items,
    address of the exit count) for every row in the table."""
    a = area.strings_ptr
    for _ in range(SCAN_LIMIT):
        v, u, cols, flt, count = mem.bytes(a, 5)
        if v == 0:
            return
        items = mem.bytes(a + 5, count)
        a += 5 + count
        yield v, u, cols, flt, items, a
        a += 1 + 12 * mem.b(a)


def read_exits(mem: Memory, area: Area) -> list[Exit]:
    """The exit records in ``area``'s scenery rows that apply to it."""
    out = []
    for _, _, _, flt, _, a in _strings_with_exits(mem, area):
        for k in range(mem.b(a)):
            r = mem.bytes(a + 1 + 12 * k, 12)
            if flt in (0, area.index) and r[6] in (0, area.index):
                out.append(Exit(addr=a + 1 + 12 * k, area=area.index, v=r[0], u=r[1],
                                gfx=r[2], side=(r[3] >> 4) & 3, slot=r[3] & 0x0F,
                                flags=r[4] & 0xF0, type=r[4] & 0x0F, lock=r[5],
                                only_area=r[6], target=r[7], to_v=r[8], to_u=r[9],
                                facing=r[10], link=r[10] | r[11] << 8))
    return out


def read_strings(mem: Memory, area: Area) -> list[SceneryString]:
    """``area``'s scenery rows (the filter's low 6 bits name the area)."""
    return [SceneryString(v, u, cols, items, [a + 1 + 12 * k for k in range(mem.b(a))])
            for v, u, cols, flt, items, a in _strings_with_exits(mem, area)
            if flt & 0x3F in (0, area.index)]


def read_scenery_items(mem: Memory, area: Area) -> list[SceneryItem]:
    """``area``'s single scenery bitmaps, up to a (0, 0) record."""
    out, a = [], area.scenery_items_ptr
    for _ in range(SCAN_LIMIT):
        v, u, bmp, flags = mem.bytes(a, 4)
        if v == 0 and u == 0:
            break
        if flags & ITEM_AREA_MASK in (0, area.index):
            out.append(SceneryItem(v, u, bmp, flags))
        a += 4
    return out


def read_treasures(mem: Memory) -> dict[int, ObjectRecord]:
    """The four objects actions hand over (0xF395), by the bitmap of the
    scenery item that gives them: each a bitmap byte, then an object
    record (position 0, 0)."""
    out, a = {}, A.TREASURES
    for _ in range(4):
        rec = a + 1
        name = mem.text(rec + 6)
        out[mem.b(a)] = ObjectRecord(addr=rec, v=0, u=0, gfx=mem.b(rec + 2),
                                     attr=mem.b(rec + 3), name=name.split("+")[0])
        a = rec + 6 + len(name) + 1
    return out


def read_sidhe(mem: Memory, ptr: int) -> SidheRecord:
    """The Sidhe record at ``ptr``."""
    return SidheRecord(ptr, mem.b(ptr + 2) & 3, mem.w(ptr + 5), mem.w(ptr + 7))


def bitmap_width(mem: Memory, index: int) -> int:
    """Width of bitmap ``index`` in characters (bit 7 of the index is the
    row items' "mirrored" flag and is ignored)."""
    return mem.b(A.BITMAP_TABLE + 3 + 4 * (index & 0x7F)) & 0x7F
