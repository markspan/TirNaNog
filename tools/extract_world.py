"""Decode the original road network, objects and doors from the user's TAP.

Reads the player's own copy of the game at runtime (nothing extracted here
is committed) and writes a world JSON for ``python -m tirnanog --map``.
Formats are documented in docs/reverse-engineering.md; the area/path/exit
layouts follow the community SkoolKit disassembly (mrcook/zx-spectrum-games,
luny.co.uk "tirdis") and were checked against the data (see ``check``).

Geometry in brief:

* 23 area records of 26 bytes from 0xE010 (index n at 0xE010 + 26*(n-1)).
* Every area is a 512 x 512 square in its own frame: ``u`` east, ``v``
  south, stored as half values (0..255). Rotating the frame clockwise by
  the area's compass offset gives true north, so one road table serves
  several areas (the four edge areas share one, the four corners another).
* Path records are ``[area filter, axis, start, end]``, 0xFF axis ends the
  list, filter 0 means "every area using this table". The table at +4
  holds east-west roads (axis = v), the one at +6 north-south (axis = u).
* Exits at +16 name the neighbour on each local side; side k leads to true
  direction (k + rot) & 3. The overworld is a 3 x 3 grid around Central
  Plain; areas without exits are interiors reached through doors.
* Objects: linked lists ``[v][u][gfx][attr][next]name^``.
* Doors live in scenery strings ``[v][u][cols][area][n][items*n][exits]``,
  each exit 12 bytes ``[v][u][gfx][side<<4|str][flags|type][lock][list]
  [area|colour][v'][u'][facing|ptr lo][ptr hi]``. Type 0 = door to area,
  1 = one-room cave, 2..4 = passage (lengths 196/140/222) to the exit
  record the pointer names. ``lock`` is the gfx id of the key object;
  a non-zero ``list`` byte limits the exit to that area (its cave contents
  then come from the shared lists at 0xEF55); flag 0x80 = invisible door.

Usage::

    python tools/extract_world.py .tnn_cache/TIRNANOG.TAP [--out ...] [--png ...]
"""
from __future__ import annotations

import argparse
import json
import re
import struct
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from extract_tnn import load_memory  # noqa: E402

AREA_TABLE = 0xE010
AREA_SIZE = 26
AREA_COUNT = 23
CAVE_LISTS = 0xEF55          # ($DFFF): object-list base for "shared" caves
START_AREA = 5               # HeroInit: area 5 at ($DFC3, $DFC5) = (100, 140)
START_V, START_U = 50, 70    # the same, as half values
UNIT = 4.0                   # half values per engine unit (one step = 8 map units)
AREA_RAW = 256               # half values per area side
PASSAGE_END = {2: 0x62, 3: 0x46, 4: 0x6F}   # 0xC4/0x8C/0xDE halved
# Scenery bitmaps whose action (0xDF88, table at 0x7663) hands the hero an
# object. Until that code is decoded they become plain objects in place.
ACTION_OBJECTS = {0x6F: "half torc", 0x7E: "scroll", 0x7F: "thing", 0x92: "stone of fal"}
CAVE_ROAD = (50, 50, 98)     # cave template: axis, start, end (half values)
ROOM_ROCK = (0x48, 0x47, 0xC8)   # template rows 0x8976/0x898B: rock with a door in slot 1
COMPASS = "NESW"
DIRS = [(0, 1), (1, 0), (0, -1), (-1, 0)]   # N E S W as (dx, dy), y north


class Memory:
    def __init__(self, mem: bytes) -> None:
        self.m = mem

    def b(self, a: int) -> int:
        return self.m[a]

    def w(self, a: int) -> int:
        return struct.unpack_from("<H", self.m, a)[0]

    def text(self, a: int, limit: int = 200) -> str:
        out = bytearray()
        while self.m[a] != ord("^") and len(out) < limit:
            out.append(self.m[a])
            a += 1
        return out.decode("latin-1")


# ------------------------------------------------------------ decoding
def decode_areas(mem: Memory) -> dict[int, dict]:
    areas = {}
    for n in range(1, AREA_COUNT + 1):
        a = AREA_TABLE + AREA_SIZE * (n - 1)
        name_ptr = mem.w(a + 20)
        areas[n] = {
            "index": n,
            "name": mem.text(name_ptr).replace("+", " ") if name_ptr else f"area {n}",
            "items_ptr": mem.w(a), "strings_ptr": mem.w(a + 2),
            "ew_ptr": mem.w(a + 4), "ns_ptr": mem.w(a + 6),
            "objects_slot": mem.w(a + 8), "rot": mem.b(a + 10) & 3,
            "creatures_ptr": mem.w(a + 11),
            "exits": [mem.b(a + 16 + k) for k in range(4)],
        }
        areas[n]["ew"] = paths(mem, areas[n]["ew_ptr"], n)
        areas[n]["ns"] = paths(mem, areas[n]["ns_ptr"], n)
    return areas


def paths(mem: Memory, a: int, area: int) -> list[tuple[int, int, int]]:
    out = []
    while mem.b(a + 1) != 0xFF:
        flt, axis, e1, e2 = (mem.b(a + i) for i in range(4))
        if flt in (0, area):
            out.append((axis, e1, e2))
        a += 4
    return out


OBJ_SLOTS = (0xEF0D, 0xEF0D + 2 * 66)   # list heads
OBJ_RECORDS = (0xEF91, 0xF400)          # object records


def objects(mem: Memory, slot: int) -> list[dict]:
    if not OBJ_SLOTS[0] <= slot < OBJ_SLOTS[1]:
        return []                        # not a list head: no objects here
    out, a, seen = [], mem.w(slot), set()
    while OBJ_RECORDS[0] <= a < OBJ_RECORDS[1] and a not in seen and len(out) < 64:
        seen.add(a)
        v, u, gfx, attr = (mem.b(a + i) for i in range(4))
        text = mem.text(a + 6)
        name, _, message = text.partition("+")
        out.append({"addr": a, "v": v, "u": u, "gfx": gfx, "attr": attr,
                    "name": name.strip(), "message": message.replace("+", " ").strip()})
        a = mem.w(a + 4)
    return out


def exits(mem: Memory, area: dict) -> list[dict]:
    """Exit records in the area's scenery strings (filtered by area)."""
    out, a = [], area["strings_ptr"]
    for _ in range(200):
        v, u, cols, flt, count = (mem.b(a + i) for i in range(5))
        if v == 0:
            break
        a += 5 + count
        n = mem.b(a)
        a += 1
        for _ in range(n):
            r = [mem.b(a + i) for i in range(12)]
            if flt in (0, area["index"]) and r[6] in (0, area["index"]):
                out.append({"addr": a, "v": r[0], "u": r[1], "gfx": r[2],
                            "side": (r[3] >> 4) & 3, "flags": r[4] & 0xF0, "type": r[4] & 0x0F,
                            "lock": r[5], "only_area": r[6], "target": r[7],
                            "to_v": r[8], "to_u": r[9], "facing": r[10],
                            "link": r[10] | r[11] << 8, "raw": r})
            a += 12
    return out


def strings(mem: Memory, area: dict) -> list[dict]:
    """Scenery strings: rows of bitmaps centred on (v, u), ``cols`` map
    units either way, seen from any road within 8 units of their edge."""
    out, a = [], area["strings_ptr"]
    for _ in range(200):
        v, u, cols, flt, count = (mem.b(a + i) for i in range(5))
        if v == 0:
            break
        items = [mem.b(a + 5 + i) for i in range(count)]
        a += 5 + count
        n = mem.b(a)
        exit_addrs = [a + 1 + 12 * k for k in range(n)]
        a += 1 + 12 * n
        if flt & 0x3F in (0, area["index"]):
            out.append({"v": v, "u": u, "cols": cols, "items": items, "exits": exit_addrs})
    return out


def scenery_items(mem: Memory, area: dict) -> list[dict]:
    """Single scenery bitmaps ``[v][u][bitmap][flags]``; flags: area in the
    low bits, 0x20 mirrored, 0x40 an action object (drawn by its action)."""
    out, a = [], area["items_ptr"]
    for _ in range(200):
        v, u, bmp, flags = (mem.b(a + i) for i in range(4))
        if v == 0 and u == 0:
            break
        if flags & 0x1F in (0, area["index"]):
            out.append({"v": v, "u": u, "bitmap": bmp, "flags": flags})
        a += 4
    return out


def bitmap_width(mem: Memory, index: int) -> int:
    return mem.b(0x9037 + 4 * (index & 0x7F)) & 0x7F


# ------------------------------------------------------------ layout
def grid_layout(areas: dict[int, dict]) -> dict[int, tuple[int, int]]:
    pos, todo = {1: (0, 0)}, [1]
    while todo:
        n = todo.pop()
        for k, t in enumerate(areas[n]["exits"]):
            if t and t not in pos:
                dx, dy = DIRS[(k + areas[n]["rot"]) & 3]
                pos[t] = (pos[n][0] + dx, pos[n][1] + dy)
                todo.append(t)
    return pos


class Frame:
    """Maps an area's local (u, v) half values to engine coordinates."""

    def __init__(self, origin: tuple[float, float], rot: int) -> None:
        self.ox, self.oy, self.rot = origin[0], origin[1], rot

    def raw(self, u: float, v: float) -> tuple[float, float]:
        x, y = u - 127.5, 127.5 - v
        for _ in range(self.rot):
            x, y = y, -x                     # clockwise quarter turn
        return self.ox + x + 127.5, self.oy + y + 127.5

    def __call__(self, u: float, v: float) -> list[float]:
        x, y = self.raw(u, v)
        return [round(x / UNIT, 3), round(y / UNIT, 3)]

    def facing(self, local: int) -> str:
        return COMPASS[(local + self.rot) & 3]


def snap(area: dict, u: float, v: float) -> tuple[float, float, float]:
    """Nearest road point in the area's local frame, and its distance.

    Door records give the scenery position beside the road; the game only
    tests the along-road coordinate, and arrivals are pulled onto the road
    by PathIntersect, so the nearest road point is where the door is.
    """
    best = (u, v, float("inf"))
    for axis, e1, e2 in area["ew"]:
        cu = min(max(u, e1), e2)
        d = abs(cu - u) + abs(axis - v)
        if d < best[2]:
            best = (cu, axis, d)
    for axis, e1, e2 in area["ns"]:
        cv = min(max(v, e1), e2)
        d = abs(axis - u) + abs(cv - v)
        if d < best[2]:
            best = (axis, cv, d)
    return best


def edge(e: int) -> float:
    """Stretch roads that touch the area border onto the border itself."""
    return -0.5 if e == 0 else 255.5 if e == 255 else e


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "object"


# ------------------------------------------------------------ build
def build(mem: Memory) -> tuple[dict, dict]:
    areas = decode_areas(mem)
    grid = grid_layout(areas)
    frames: dict[int, Frame] = {}
    for n, (gx, gy) in grid.items():
        frames[n] = Frame((gx * AREA_RAW, gy * AREA_RAW), areas[n]["rot"])
    # Interiors: a row of boxes south of the overworld, one area apart.
    interiors = [n for n in areas if n not in grid]
    for i, n in enumerate(interiors):
        frames[n] = Frame(((i - 1) * AREA_RAW * 1.25, -3 * AREA_RAW), areas[n]["rot"])

    world = {"comment": "Generated by tools/extract_world.py from the player's own TAP. "
                        "Do not commit.",
             "paths": [], "regions": [], "items": [], "doors": [], "props": [],
             "scatter": [], "rules": [], "creatures": []}
    report = {"areas": [], "unresolved_locks": [], "notes": []}

    def add_roads(f: Frame, ew, ns) -> None:
        for axis, e1, e2 in ew:
            world["paths"].append([f(edge(e1), axis), f(edge(e2), axis)])
        for axis, e1, e2 in ns:
            world["paths"].append([f(axis, edge(e1)), f(axis, edge(e2))])

    def add_region(name: str, f: Frame, u0=0, v0=0, u1=255, v1=255, style=None) -> None:
        (x0, y0), (x1, y1) = f(u0 - 0.5, v0 - 0.5), f(u1 + 0.5, v1 + 0.5)
        r = {"name": name.upper(), "rect": [min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)]}
        if style:
            r["style"] = style
        world["regions"].append(r)

    # Items first, so door keys can be resolved by graphic id.
    ids: Counter[str] = Counter()
    by_gfx: dict[int, list[str]] = {}

    placed_objects: set[int] = set()

    def add_items(lst: list[dict], f: Frame, snap_area: int | None = None,
                  tags: list[str] | None = None) -> None:
        for o in lst:
            if o["addr"] in placed_objects:
                continue                      # a list shared by two rooms
            placed_objects.add(o["addr"])
            base = slug(o["name"])
            ids[base] += 1
            iid = base if ids[base] == 1 else f"{base}_{ids[base]}"
            flags = [t for bit, t in ((0x01, "weapon"), (0x40, "oracle"), (0x10, "tool"),
                                      (0x02, "spear"), (0x04, "book")) if o["attr"] & bit]
            pos = at(snap_area, o["u"], o["v"]) if snap_area else f(o["u"], o["v"])
            item = {"id": iid, "name": o["name"].upper(), "pos": pos,
                    "tags": flags + (tags or []) + [f"gfx_{o['gfx']:02x}"], "sprite": f"gfx_{o['gfx']:02x}|{sprite_for(o['name'])}"}
            if o["attr"] & 0x01:
                item["attack"] = 3
            if o["message"]:
                item["description"] = o["message"].upper()
            world["items"].append(item)
            by_gfx.setdefault(o["gfx"], []).append(iid)

    for n, a in areas.items():
        f = frames[n]
        add_roads(f, a["ew"], a["ns"])
        add_items(objects(mem, a["objects_slot"]), f)

    world["scenery"] = []

    def room_rock(room: Frame, name: str, u: float, door_id: str, side_local: int,
                  door_u: float) -> None:
        """The rock with a door that closes a cave or passage (template rows
        at 0x8976 and 0x898B: 48 47 C8, door 0x40 in slot 1)."""
        world["scenery"].append({"area": name.upper(), "pos": room(u, CAVE_ROAD[0]), "half": 1.0,
                                 "items": list(ROOM_ROCK),
                                 "doors": [{"item": 1, "facing": room.facing(side_local),
                                            "bitmap": 0x40, "door": door_id, "lock": 0,
                                            "at": room(door_u, CAVE_ROAD[0])}]})

    # Doors. Caves and passages get generated rooms in a strip further south.
    room_row = [0]

    def new_room(length_end: int, name: str, style: dict, along: str) -> Frame:
        """A corridor (local +u) running ``along`` that compass direction, so
        the camera can stay as it was when the hero walks in (0x8BDA)."""
        f = Frame((room_row[0] * 80.0, -5 * AREA_RAW), (COMPASS.index(along) - 1) & 3)
        room_row[0] += 1
        world["paths"].append([f(CAVE_ROAD[1], CAVE_ROAD[0]), f(length_end, CAVE_ROAD[0])])
        add_region(name, f, CAVE_ROAD[1] - 2, CAVE_ROAD[0] - 2, length_end + 2, CAVE_ROAD[0] + 2,
                   style)
        return f

    all_exits = {n: exits(mem, a) for n, a in areas.items()}
    # Scenery tables are shared, so one exit record serves every area using
    # it. A passage ends in the area named by the far record's byte 6, or
    # (when that is 0) in the area it was entered from (0x8C87..0x8C9F).
    by_addr = {(n, e["addr"]): e for n, lst in all_exits.items() for e in lst}

    snaps: list[float] = []

    def at(n: int, u: float, v: float) -> list[float]:
        su, sv, dist = snap(areas[n], u, v)
        snaps.append(dist)
        return frames[n](su, sv)

    def door(did, f, e, target, target_facing=None, extra=None) -> None:
        d = {"id": did, "pos": at(e["n"], e["u"], e["v"]), "direction": f.facing(e["side"]),
             "target": target}
        if target_facing:
            d["target_facing"] = target_facing
        if e["lock"]:
            d["locked"], d["lock_gfx"] = True, e["lock"]   # resolved below
        if e["flags"] & 0x80:
            d["visible"] = False     # drawn only while $DFCE bit 7 is set
        d.update(extra or {})
        world["doors"].append(d)

    for n, lst in all_exits.items():
        for e in lst:
            e["n"] = n
    order = [START_AREA] + [k for k in all_exits if k != START_AREA]
    for n in order:
        f, lst = frames[n], all_exits[n]
        for e in lst:
            did = f"{slug(areas[n]['name'])}_{e['addr']:04x}"
            if e["type"] == 0 and e["target"] in frames:
                tf = frames[e["target"]]
                door(did, f, e, at(e["target"], e["to_u"], e["to_v"]),
                     tf.facing((e["facing"] - 1) & 3))
            elif e["type"] == 1:
                # Cave rooms take their colours from the exit (0x8C7B).
                room = new_room(CAVE_ROAD[2], f"cave in {areas[n]['name']}",
                                {"bg": 2 if e["facing"] >= 2 else 1,
                                 "sky": e["target"], "ground": e["to_v"]}, f.facing(e["side"]))
                door(did, f, e, room(CAVE_ROAD[1] + 1, CAVE_ROAD[0]))
                world["doors"].append({"id": did + "_out", "pos": room(CAVE_ROAD[1], CAVE_ROAD[0]),
                                       "direction": room.facing(3), "target": at(n, e["u"], e["v"])})
                room_rock(room, f"cave in {areas[n]['name']}", CAVE_ROAD[1] - 5, did + "_out", 3,
                          CAVE_ROAD[1] - 2)
                base = CAVE_LISTS if e["only_area"] else areas[n]["objects_slot"]
                add_items(objects(mem, base + 2 * (e["to_u"] & 0x7F)), room)   # bit 7 dropped (0x8B90)
            elif e["type"] in PASSAGE_END:
                # The game builds the passage afresh from the end you enter
                # (0x8BFC): you start at a rock whose door leads back, walk
                # straight on in the same direction, and leave by the far
                # rock. Its objects come from the record you entered by.
                on = mem.b(e["link"] + 6) or n
                other = by_addr.get((on, e["link"]))
                if other is None:
                    report["notes"].append(f"passage {did} links to unknown record {e['link']:04x}")
                    continue
                end = PASSAGE_END[e["type"]]
                room = new_room(end, "passage", {"bg": 2, "sky": e["target"], "ground": e["to_v"]},
                                f.facing(e["side"]))
                door(did, f, e, room(CAVE_ROAD[1] + 1, CAVE_ROAD[0]))
                world["doors"].append({"id": did + "_back", "pos": room(CAVE_ROAD[1], CAVE_ROAD[0]),
                                       "direction": room.facing(3), "target": at(n, e["u"], e["v"])})
                room_rock(room, "passage", CAVE_ROAD[1] - 5, did + "_back", 3, CAVE_ROAD[1] - 2)
                of = frames[on]
                world["doors"].append({"id": did + "_through", "pos": room(end, CAVE_ROAD[0]),
                                       "direction": room.facing(1),
                                       "target": at(on, other["u"], other["v"]),
                                       "exit_heading": of.facing(other["side"] + 2)})
                room_rock(room, "passage", end + 5, did + "_through", 1, end + 2)
                # Both ends may name the same list (bit 7 is dropped, 0x8C50); the
                # start area is processed first, so shared objects lie on its side.
                base = CAVE_LISTS if e["only_area"] else areas[n]["objects_slot"]
                add_items(objects(mem, base + 2 * (e["to_u"] & 0x7F)), room)
            elif e["type"] not in PASSAGE_END:
                report["notes"].append(f"exit {did} type {e['type']} target {e['target']} skipped")

    def add_scenery(n: int) -> None:
        """Scenery strings with their door slots, and single bitmaps."""
        f, name = frames[n], areas[n]["name"].upper()
        for st in strings(mem, areas[n]):
            odd = (st["cols"] & 1) / 2
            doors = []
            for addr in st["exits"]:
                e = by_addr.get((n, addr))
                if e is None:
                    continue
                doors.append({"item": e["raw"][3] & 0x0F, "facing": f.facing(e["side"]),
                              "at": f(e["u"], e["v"]),
                              "bitmap": e["gfx"], "door": f"{slug(areas[n]['name'])}_{addr:04x}",
                              "lock": e["lock"], "hidden": bool(e["flags"] & 0x80)})
            world["scenery"].append({"area": name, "pos": f(st["u"] + odd, st["v"] + odd),
                                     "half": st["cols"] / (2 * UNIT),
                                     "items": st["items"], "doors": doors})
        for it in scenery_items(mem, areas[n]):
            odd = (bitmap_width(mem, it["bitmap"]) & 1) / 2
            if it["flags"] & 0x40 and it["bitmap"] in ACTION_OBJECTS:
                add_items([{"addr": -it["v"] << 8 | it["u"], "v": it["v"], "u": it["u"],
                            "gfx": it["bitmap"], "attr": 0, "message": "",
                            "name": ACTION_OBJECTS[it["bitmap"]]}],
                          f, snap_area=n, tags=["from_action"])
            world["scenery"].append({"area": name, "pos": f(it["u"] + odd, it["v"] + odd),
                                     "bitmap": it["bitmap"], "flip": bool(it["flags"] & 0x20),
                                     "action": bool(it["flags"] & 0x40)})

    for n, a in areas.items():
        add_region(a["name"], frames[n], style={"bg": mem.b(AREA_TABLE + AREA_SIZE * (n - 1) + 13),
                                                "sky": mem.b(AREA_TABLE + AREA_SIZE * (n - 1) + 14),
                                                "ground": mem.b(AREA_TABLE + AREA_SIZE * (n - 1) + 15)})
        add_scenery(n)
        report["areas"].append({"index": n, "name": a["name"], "rot": a["rot"],
                                "grid": grid.get(n), "exits": a["exits"],
                                "roads": len(a["ew"]) + len(a["ns"]),
                                "doors": len(all_exits[n])})

    # Keys: the lock byte is the gfx id of the object that opens the door.
    placed = {i["id"] for i in world["items"]}
    for d in world["doors"]:
        g = d.pop("lock_gfx", None)
        if g is None:
            continue
        keys = [k for k in by_gfx.get(g, []) if k in placed]
        if keys:
            d["key"] = keys[0]
        else:
            report["unresolved_locks"].append({"door": d["id"], "lock_gfx": g})

    start = frames[START_AREA](START_U, START_V)
    world["gateway"] = {"pos": start, "facing": "N"}
    world["altar"] = start
    world["seal_tag"] = "seal"
    world["anchors"] = []
    report["check"] = check(areas, grid)
    report["check"]["door_snap_max_half_units"] = max(snaps, default=0)
    report["check"]["door_snaps_over_8"] = sum(d > 8 for d in snaps)
    return world, report


def sprite_for(name: str) -> str:
    n = name.lower()
    for key, sprite in (("sword", "sword"), ("spear", "spear"), ("halberd", "spear"),
                        ("key", "key"), ("honeycomb", "food"), ("seal", "seal")):
        if key in n:
            return sprite
    return "item"


def check(areas: dict[int, dict], grid: dict[int, tuple[int, int]]) -> dict:
    """Self-check of the convention: roads that reach an inner area border
    must meet a road end in the neighbouring area."""
    ends = []
    for n, (gx, gy) in grid.items():
        f = Frame((gx * AREA_RAW, gy * AREA_RAW), areas[n]["rot"])
        for axis, e1, e2 in areas[n]["ew"]:
            ends += [(n, f.raw(e, axis)) for e in (e1, e2) if e in (0, 255)]
        for axis, e1, e2 in areas[n]["ns"]:
            ends += [(n, f.raw(axis, e)) for e in (e1, e2) if e in (0, 255)]
    lo, hi = min(min(g) for g in grid.values()), max(max(g) for g in grid.values())
    matched = unmatched = 0
    for n, (x, y) in ends:
        if not (lo * AREA_RAW < x < (hi + 1) * AREA_RAW - 1 and lo * AREA_RAW < y < (hi + 1) * AREA_RAW - 1):
            continue
        if any(o != n and abs(x - px) + abs(y - py) <= 2.5 for o, (px, py) in ends):
            matched += 1
        else:
            unmatched += 1
    return {"border_road_ends_matched": matched, "unmatched": unmatched}


def render_png(world: dict, path: Path) -> None:
    import cv2
    import numpy as np
    pts = [p for seg in world["paths"] for p in seg]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    s, pad = 8, 20
    x0, y1 = min(xs), max(ys)
    W, H = int((max(xs) - x0) * s) + 2 * pad, int((y1 - min(ys)) * s) + 2 * pad
    img = np.full((H, W, 3), 236, np.uint8)
    P = lambda p: (int((p[0] - x0) * s) + pad, int((y1 - p[1]) * s) + pad)  # noqa: E731
    for r in world["regions"]:
        a, b = P((r["rect"][0], r["rect"][3])), P((r["rect"][2], r["rect"][1]))
        cv2.rectangle(img, a, b, (200, 200, 200), 1)
        cv2.putText(img, r["name"].lower(), (a[0] + 4, a[1] + 16), 0, 0.5, (0, 0, 150), 1)
    for a, b in world["paths"]:
        cv2.line(img, P(a), P(b), (0, 0, 0), 3)
    for d in world["doors"]:
        col = (0, 0, 200) if d.get("locked") else (0, 150, 0)
        cv2.circle(img, P(d["pos"]), 6, col, 2)
    for i in world["items"]:
        cv2.circle(img, P(i["pos"]), 4, (200, 0, 200), -1)
        cv2.putText(img, i["name"].lower(), (P(i["pos"])[0] + 5, P(i["pos"])[1] - 4), 0, 0.35,
                    (150, 0, 150), 1)
    cv2.imwrite(str(path), img)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("tap", type=Path)
    ap.add_argument("--out", type=Path, default=Path(".tnn_cache/original_world.json"))
    ap.add_argument("--report", type=Path, default=Path(".tnn_cache/original_world_report.json"))
    ap.add_argument("--png", type=Path, help="also draw the decoded map (needs opencv)")
    args = ap.parse_args()
    world, report = build(Memory(load_memory(args.tap)))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(world, indent=1), "utf-8")
    args.report.write_text(json.dumps(report, indent=1), "utf-8")
    if args.png:
        render_png(world, args.png)
    c = report["check"]
    print(f"{len(world['paths'])} roads, {len(world['items'])} objects, {len(world['doors'])} doors; "
          f"border check {c['border_road_ends_matched']} matched / {c['unmatched']} unmatched "
          f"-> {args.out}")
    for note in report["notes"] + [f"unresolved lock {u}" for u in report["unresolved_locks"]]:
        print(" ", note)


if __name__ == "__main__":
    main()
