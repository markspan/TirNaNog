"""Edits of a :class:`~.document.MapDocument`, one function per edit.

Every function works on the world JSON in the document, inside
:meth:`~.document.MapDocument.edit` so it makes one undo step. They take
and return plain coordinates (``(x, y)`` tuples or :class:`Vec2`) and
:class:`~.document.Ref` handles, and know nothing of the window, which is
how the tests drive them.

Roads are axis-aligned polylines. Edits keep them so: a new point lines up
with the one before, and moving a corner or a piece adds a corner where a
neighbouring piece would otherwise turn diagonal.

Doors work as in the game (:mod:`tirnanog.systems.movement`): the hero
arrives at ``target`` and keeps walking the same way on screen. Door
pairs made here point at each other's doorway, with the arrival set so
the hero walks away from the door he came out of (:func:`arrival`).
Caves and interior areas are separate regions far from the overworld,
reached only through doors, as the extracted original map lays them out
(:func:`free_slot`).
"""

from __future__ import annotations

from typing import Any, Iterable

from tirnanog.config import DEFAULT, EditorSettings
from tirnanog.geometry import Facing, Vec2
from tirnanog.world.paths import EPS, PathNetwork, Segment
from .document import ID_KINDS, POINT_KINDS, MapDocument, Ref, num, point
from .schema import ACTION_TEMPLATES

XY = tuple[float, float]

POS_KINDS = ("doors", "creatures", "items", "props", "scenery", "actions", "anchors")
"""Kinds placed by a ``pos`` point."""

RECT_KEYS = {"regions": "rect", "actions": "zone", "scatter": "rect"}
"""Kinds with a rectangle, and its key."""


# ------------------------------------------------------------ geometry
def snap(v: float, step: float) -> float:
    """``v`` on the nearest multiple of ``step`` (no snapping for step 0)."""
    return num(round(v / step) * step) if step > 0 else num(v)


def snap_point(p: XY | Vec2, step: float) -> XY:
    """``p`` on the grid of ``step``."""
    x, y = (p.x, p.y) if isinstance(p, Vec2) else p
    return snap(x, step), snap(y, step)


def axis_constrain(prev: XY, p: XY) -> XY:
    """``p`` moved onto the horizontal or vertical line through ``prev``,
    whichever is closer, so the piece from ``prev`` is axis-aligned."""
    if abs(p[0] - prev[0]) >= abs(p[1] - prev[1]):
        return p[0], prev[1]
    return prev[0], p[1]


def _same(a: Iterable[float], b: Iterable[float]) -> bool:
    """True if two points coincide."""
    return all(abs(u - v) < EPS for u, v in zip(a, b))


def _aligned(a: list, b: list) -> bool:
    """True if the piece from ``a`` to ``b`` is axis-aligned."""
    return abs(a[0] - b[0]) < EPS or abs(a[1] - b[1]) < EPS


def _horizontal(a: list, b: list) -> bool:
    """True if the piece from ``a`` to ``b`` runs east-west."""
    return abs(a[1] - b[1]) < EPS


def _dedupe(line: list[list]) -> list[list]:
    """``line`` without repeated points and without corners that double
    straight back on themselves."""
    out: list[list] = []
    for p in line:
        if out and _same(out[-1], p):
            continue
        out.append(p)
    return out


def segments(doc: MapDocument) -> list[Segment]:
    """Every road piece of the document (diagonal ones skipped)."""
    segs = []
    for line in doc.data.get("paths", []):
        for a, b in zip(line, line[1:]):
            if _aligned(a, b) and not _same(a, b):
                segs.append(Segment(Vec2.from_seq(a), Vec2.from_seq(b)))
    return segs


def network(doc: MapDocument) -> PathNetwork:
    """The roads of the document as the game sees them (without door stubs)."""
    return PathNetwork(segments(doc))


def nearest_on_road(doc: MapDocument, p: XY | Vec2) -> tuple[Vec2, float] | None:
    """The road point nearest ``p`` and its distance (None without roads)."""
    v = p if isinstance(p, Vec2) else Vec2(*p)
    q = network(doc).nearest_point(v)
    return (q, q.distance(v)) if q is not None else None


def onto_road(doc: MapDocument, p: XY, reach: float) -> XY:
    """``p``, moved onto the nearest road if one is within ``reach``."""
    hit = nearest_on_road(doc, p)
    if hit and hit[1] <= reach:
        return num(hit[0].x), num(hit[0].y)
    return p


def road_axis(net: PathNetwork, p: Vec2) -> set[str]:
    """The axes of the roads through ``p``: ``"h"``, ``"v"``, both or none."""
    axes = set()
    if net.interval_at(p, True) is not None:
        axes.add("h")
    if net.interval_at(p, False) is not None:
        axes.add("v")
    return axes


def bounds(doc: MapDocument, kinds: Iterable[str] = ("paths", "regions")) -> tuple[float, float, float, float] | None:
    """The box around the roads and regions (or other ``kinds``)."""
    xs: list[float] = []
    ys: list[float] = []
    for kind in kinds:
        for rec in doc.data.get(kind, []):
            if kind == "paths":
                xs += [p[0] for p in rec]
                ys += [p[1] for p in rec]
            elif kind in RECT_KEYS and isinstance(rec, dict) and rec.get(RECT_KEYS[kind]):
                x0, y0, x1, y1 = rec[RECT_KEYS[kind]]
                xs += [x0, x1]
                ys += [y0, y1]
            elif isinstance(rec, dict) and rec.get("pos"):
                xs.append(rec["pos"][0])
                ys.append(rec["pos"][1])
    if not xs:
        return None
    return min(xs), min(ys), max(xs), max(ys)


# ------------------------------------------------------------ roads
def add_road(doc: MapDocument, points: Iterable[XY]) -> Ref | None:
    """A new road through ``points``, each lined up with the one before.
    None if fewer than two distinct points remain."""
    line: list[list] = []
    for p in points:
        if line:
            p = axis_constrain((line[-1][0], line[-1][1]), p)
        line.append(point(*p))
    line = _dedupe(line)
    if len(line) < 2:
        return None
    with doc.edit():
        doc.records("paths").append(line)
    return Ref("paths", len(doc.data["paths"]) - 1)


def _corner(fixed: list, new: list, was_horizontal: bool) -> list:
    """The corner joining ``new`` to the unmoved ``fixed`` point so that the
    piece at ``fixed`` keeps its old direction."""
    return point(new[0], fixed[1]) if was_horizontal else point(fixed[0], new[1])


def move_vertex(doc: MapDocument, ref: Ref, to: XY) -> None:
    """Move corner ``ref.vertex`` of a road to ``to``; neighbouring pieces
    that would turn diagonal get a corner instead."""
    with doc.edit():
        line = doc.get(ref.whole)
        j = ref.vertex
        old, new = line[j], point(*to)
        before, after = line[:j], line[j + 1:]
        mid = []
        if before and not _aligned(before[-1], new):
            mid.append(_corner(before[-1], new, _horizontal(before[-1], old)))
        mid.append(new)
        if after and not _aligned(new, after[0]):
            mid.append(_corner(after[0], new, _horizontal(old, after[0])))
        line[:] = _dedupe(before + mid + after)


def move_segment(doc: MapDocument, ref: Ref, delta: XY) -> None:
    """Move piece ``ref.segment`` of a road sideways by ``delta`` (only the
    part across the piece counts). Its neighbours stretch; where a
    neighbour runs the same way, or at a road end, a connecting piece
    is added (road ends simply move)."""
    with doc.edit():
        line = doc.get(ref.whole)
        k = ref.segment
        a, b = line[k], line[k + 1]
        horiz = _horizontal(a, b)
        dx, dy = (0.0, delta[1]) if horiz else (delta[0], 0.0)
        if abs(dx) < EPS and abs(dy) < EPS:
            return
        a2, b2 = point(a[0] + dx, a[1] + dy), point(b[0] + dx, b[1] + dy)
        left, right = line[:k], line[k + 2:]
        mid = [a2] if not left or _horizontal(left[-1], a) != horiz else [a, a2]
        mid += [b2] if not right or _horizontal(b, right[0]) != horiz else [b2, b]
        line[:] = _dedupe(left + mid + right)


def move_road(doc: MapDocument, ref: Ref, delta: XY) -> None:
    """Move a whole road by ``delta``."""
    with doc.edit():
        line = doc.get(ref.whole)
        line[:] = [point(p[0] + delta[0], p[1] + delta[1]) for p in line]


def split_road(doc: MapDocument, ref: Ref, at: XY) -> tuple[Ref, Ref] | None:
    """Cut a road in two at ``at`` (the nearest point on it). None if that
    is one of its ends."""
    line = doc.get(ref.whole)
    p = Vec2(*at)
    best: tuple[float, int, Vec2] | None = None
    for k, (a, b) in enumerate(zip(line, line[1:])):
        q = PathNetwork([Segment(Vec2.from_seq(a), Vec2.from_seq(b))]).nearest_point(p)
        if q is not None and (best is None or q.distance(p) < best[0]):
            best = (q.distance(p), k, q)
    if best is None:
        return None
    _, k, q = best
    cut = point(q.x, q.y)
    if _same(cut, line[0]) or _same(cut, line[-1]):
        return None
    if _same(cut, line[k + 1]):
        first, second = line[:k + 2], line[k + 1:]
    elif _same(cut, line[k]):
        first, second = line[:k + 1], line[k:]
    else:
        first, second = line[:k + 1] + [cut], [cut] + line[k + 1:]
    with doc.edit():
        paths = doc.records("paths")
        paths[ref.index:ref.index + 1] = [first, second]
    return Ref("paths", ref.index), Ref("paths", ref.index + 1)


def delete_vertex(doc: MapDocument, ref: Ref) -> bool:
    """Remove a corner of a road if the road stays axis-aligned and at
    least one piece long. False if it cannot be removed."""
    line = doc.get(ref.whole)
    j = ref.vertex
    if len(line) <= 2:
        return False
    if 0 < j < len(line) - 1 and not _aligned(line[j - 1], line[j + 1]):
        return False
    with doc.edit():
        del doc.get(ref.whole)[j]
    return True


# ------------------------------------------------------------ rectangles
def norm_rect(a: XY, b: XY) -> list:
    """The rectangle spanned by two corners, as ``[x0, y0, x1, y1]``."""
    return [num(min(a[0], b[0])), num(min(a[1], b[1])),
            num(max(a[0], b[0])), num(max(a[1], b[1]))]


def _inside(inner: list, outer: list) -> bool:
    """True if rectangle ``inner`` lies within ``outer``."""
    return (outer[0] <= inner[0] and outer[1] <= inner[1]
            and inner[2] <= outer[2] and inner[3] <= outer[3])


def add_region(doc: MapDocument, a: XY, b: XY, name: str | None = None,
               style: dict | None = None) -> Ref | None:
    """A new region spanning corners ``a`` and ``b``. It goes before the
    first region that contains it, because the first match wins."""
    rect = norm_rect(a, b)
    if rect[0] == rect[2] or rect[1] == rect[3]:
        return None
    regions = doc.records("regions")
    names = {r.get("name") for r in regions}
    if name is None:
        n = len(regions) + 1
        while f"AREA {n}" in names:
            n += 1
        name = f"AREA {n}"
    rec: dict[str, Any] = {"name": name, "rect": rect}
    if style is not None:
        rec["style"] = style
    at = next((i for i, r in enumerate(regions) if _inside(rect, r["rect"])), len(regions))
    with doc.edit():
        doc.records("regions").insert(at, rec)
    return Ref("regions", at)


def move_rect(doc: MapDocument, ref: Ref, delta: XY) -> None:
    """Move a region, an action's zone or a scatter area by ``delta``
    (an action's position moves with its zone)."""
    with doc.edit():
        rec = doc.get(ref)
        key = RECT_KEYS[ref.kind]
        x0, y0, x1, y1 = rec[key]
        dx, dy = delta
        rec[key] = [num(x0 + dx), num(y0 + dy), num(x1 + dx), num(y1 + dy)]
        if ref.kind == "actions" and rec.get("pos"):
            rec["pos"] = point(rec["pos"][0] + dx, rec["pos"][1] + dy)


def resize_rect(doc: MapDocument, ref: Ref, corner: int, to: XY) -> None:
    """Drag corner ``corner`` (0 lower left, 1 lower right, 2 upper right,
    3 upper left) of a rectangle to ``to``."""
    with doc.edit():
        rec = doc.get(ref)
        key = RECT_KEYS[ref.kind]
        x0, y0, x1, y1 = rec[key]
        fixed = {0: (x1, y1), 1: (x0, y1), 2: (x0, y0), 3: (x1, y0)}[corner]
        rect = norm_rect(fixed, to)
        if rect[0] != rect[2] and rect[1] != rect[3]:
            rec[key] = rect


# ------------------------------------------------------------ points
def set_gateway(doc: MapDocument, pos: XY, facing: str | None = None) -> None:
    """Put the gateway (start) at ``pos``, optionally with a new camera."""
    with doc.edit():
        gate = doc.data.setdefault("gateway", {"pos": [0, 0], "facing": "N"})
        gate["pos"] = point(*pos)
        if facing:
            gate["facing"] = facing


def set_altar(doc: MapDocument, pos: XY) -> None:
    """Put the altar (where the seal is mended) at ``pos``."""
    with doc.edit():
        doc.data["altar"] = point(*pos)


def position(doc: MapDocument, ref: Ref) -> XY | None:
    """Where the thing ``ref`` points at is drawn (a road's corner, a piece's
    middle, a rectangle's centre)."""
    rec = doc.get(ref)
    if rec is None:
        return None
    if ref.kind == "gateway":
        return tuple(rec["pos"])
    if ref.kind == "altar":
        return tuple(rec)
    if ref.kind == "paths":
        if ref.vertex is not None:
            return tuple(rec[ref.vertex])
        k = ref.segment or 0
        a, b = rec[k], rec[min(k + 1, len(rec) - 1)]
        return (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
    if ref.kind == "rules":
        return tuple(rec["at"]) if rec.get("at") else None
    if isinstance(rec, dict) and rec.get("pos"):
        return tuple(rec["pos"])
    if ref.kind in RECT_KEYS and rec.get(RECT_KEYS[ref.kind]):
        x0, y0, x1, y1 = rec[RECT_KEYS[ref.kind]]
        return (x0 + x1) / 2, (y0 + y1) / 2
    return None


def move(doc: MapDocument, ref: Ref, delta: XY) -> None:
    """Move whatever ``ref`` points at by ``delta``.

    A moved door takes along the targets of doors that led to it, so a
    door pair stays linked.
    """
    dx, dy = delta
    if ref.kind == "paths":
        if ref.vertex is not None:
            p = doc.get(ref.whole)[ref.vertex]
            move_vertex(doc, ref, (p[0] + dx, p[1] + dy))
        elif ref.segment is not None:
            move_segment(doc, ref, delta)
        else:
            move_road(doc, ref, delta)
        return
    if ref.kind in ("regions", "scatter"):
        move_rect(doc, ref, delta)
        return
    with doc.edit():
        rec = doc.get(ref)
        if ref.kind == "gateway":
            rec["pos"] = point(rec["pos"][0] + dx, rec["pos"][1] + dy)
        elif ref.kind == "altar":
            doc.data["altar"] = point(rec[0] + dx, rec[1] + dy)
        elif ref.kind == "rules":
            if rec.get("at"):
                rec["at"] = point(rec["at"][0] + dx, rec["at"][1] + dy)
        else:
            old = list(rec["pos"])
            rec["pos"] = point(old[0] + dx, old[1] + dy)
            if ref.kind == "doors":
                for other in doc.records("doors"):
                    if other is not rec and _same(other.get("target", ()), old):
                        other["target"] = list(rec["pos"])
            if ref.kind == "actions" and rec.get("zone"):
                x0, y0, x1, y1 = rec["zone"]
                rec["zone"] = [num(x0 + dx), num(y0 + dy), num(x1 + dx), num(y1 + dy)]


def set_field(doc: MapDocument, ref: Ref, key: str, value: Any) -> None:
    """Set ``key`` of a record to ``value`` (None removes the key).

    Renaming an id or a region also renames the references to it.
    """
    with doc.edit():
        rec = doc.get(ref)
        old = rec.get(key) if isinstance(rec, dict) else None
        if value is None:
            rec.pop(key, None)
        else:
            rec[key] = value
        if value is not None and old is not None and old != value:
            if key == "id" and ref.kind in ID_KINDS:
                _rename(doc, ref.kind, old, value)
            elif key == "name" and ref.kind == "regions":
                _rename(doc, "regions", old, value)


_REF_KEYS = {
    "items": (("creatures", ("wants", "gives")), ("doors", ("key",)),
              ("rules", ("item",)), ("actions", ("gives",))),
    "creatures": (("items", ("holder",)), ("rules", ("near",))),
    "regions": (("creatures", ("home",)), ("scenery", ("area",))),
}
_REF_LISTS = {"items": (("rules", ("reveal", "requires_items")),)}


def _rename(doc: MapDocument, kind: str, old: str, new: str) -> None:
    """Point every reference to ``old`` of ``kind`` at ``new``."""
    for other_kind, keys in _REF_KEYS.get(kind, ()):
        for rec in doc.data.get(other_kind, []):
            for k in keys:
                if rec.get(k) == old:
                    rec[k] = new
    for other_kind, keys in _REF_LISTS.get(kind, ()):
        for rec in doc.data.get(other_kind, []):
            for k in keys:
                if isinstance(rec.get(k), list):
                    rec[k] = [new if x == old else x for x in rec[k]]
    if kind == "regions" and doc.data.get("oracle_area") == old:
        doc.data["oracle_area"] = new


def delete(doc: MapDocument, ref: Ref) -> bool:
    """Remove the thing ``ref`` points at (a road corner if one is picked).
    The gateway cannot be removed. False if nothing was removed."""
    if ref.kind == "gateway" or not doc.exists(ref):
        return False
    if ref.kind == "paths" and ref.vertex is not None:
        return delete_vertex(doc, ref)
    with doc.edit():
        if ref.kind in POINT_KINDS:
            doc.data.pop(ref.kind, None)
        else:
            del doc.records(ref.kind)[ref.index]
    return True


# ------------------------------------------------------------ doors
def arrival(net: PathNetwork, at: XY, door_direction: str | None) -> dict[str, str]:
    """How a hero arriving at ``at``, where a door pointing
    ``door_direction`` stands, should come out: the ``target_facing`` or
    ``exit_heading`` that has him walk away from that door, along a road.

    At a door on a road's end he walks on along the road, away from the
    doorway (``exit_heading``). Beside a road he walks along it, with the
    camera looking the door's way if the road runs on that way
    (``target_facing``: the game then always sends him to the camera's
    right, whichever way he was walking).
    """
    p = Vec2(*at)
    d = Facing.parse(door_direction) if door_direction else None
    if d is not None and net.travel_limit(p, d.opposite) > EPS and             net.travel_limit(p, d) <= EPS and road_axis(net, p) == {"h" if d.is_horizontal else "v"}:
        return {"exit_heading": d.opposite.letter}
    candidates = [d.right, d.left] if d is not None else [Facing.EAST, Facing.WEST,
                                                         Facing.NORTH, Facing.SOUTH]
    for heading in candidates:
        if net.travel_limit(p, heading) > EPS:
            return {"target_facing": heading.left.letter}
    if d is not None and net.travel_limit(p, d.opposite) > EPS:
        return {"exit_heading": d.opposite.letter}
    return {"target_facing": (d or Facing.NORTH).letter}


def _set_arrival(rec: dict, how: dict[str, str]) -> None:
    """Replace a door's arrival fields with ``how``."""
    rec.pop("target_facing", None)
    rec.pop("exit_heading", None)
    rec.update(how)


def default_direction(doc: MapDocument, at: XY) -> str:
    """A sensible way for a door at ``at`` to lead: off the side of the
    road there, or on past its end."""
    net = network(doc)
    p = Vec2(*at)
    axes = road_axis(net, p)
    if axes == {"h"}:
        for f in (Facing.EAST, Facing.WEST):
            if net.travel_limit(p, f) <= EPS:
                return f.letter                 # at a road end: carry on
        return "N"
    if axes == {"v"}:
        for f in (Facing.NORTH, Facing.SOUTH):
            if net.travel_limit(p, f) <= EPS:
                return f.letter
        return "E"
    return "N"


def add_door(doc: MapDocument, pos: XY, direction: str | None = None,
             target: XY | None = None, settings: EditorSettings = DEFAULT.editor,
             **extra: Any) -> Ref:
    """A one-way door at ``pos`` (moved onto the nearest road) leading to
    ``target`` (default: back where it is, to be set later)."""
    pos = onto_road(doc, pos, settings.road_snap)
    rec: dict[str, Any] = {"id": doc.unique_id("doors", "door"), "pos": point(*pos),
                           "direction": direction or default_direction(doc, pos),
                           "target": point(*(target or pos))}
    rec.update(arrival(network(doc), target or pos, None))
    rec.update(extra)
    with doc.edit():
        doc.records("doors").append(rec)
    return Ref("doors", len(doc.data["doors"]) - 1)


def link(doc: MapDocument, a: Ref, b: Ref) -> None:
    """Make doors ``a`` and ``b`` a pair: each leads to the other's doorway,
    and the hero walks out away from it."""
    net = network(doc)
    with doc.edit():
        da, db = doc.get(a), doc.get(b)
        da["target"] = list(db["pos"])
        _set_arrival(da, arrival(net, tuple(db["pos"]), db["direction"]))
        db["target"] = list(da["pos"])
        _set_arrival(db, arrival(net, tuple(da["pos"]), da["direction"]))


TURN_KEYS = {"doors": "direction", "creatures": "heading", "gateway": "facing"}
"""The direction :func:`turn` turns, per kind."""


def turn(doc: MapDocument, ref: Ref, quarter_turns: int) -> bool:
    """Turn a door, a creature or the gateway clockwise by ``quarter_turns``.
    A door in a pair keeps the pair walkable. False if it has no direction."""
    key = TURN_KEYS.get(ref.kind)
    rec = doc.get(ref)
    if key is None or rec is None:
        return False
    with doc.edit():
        current = Facing.parse(rec.get(key) or "N")
        rec[key] = current.rotated(quarter_turns).letter
        if ref.kind == "doors":
            other = partner(doc, ref)
            if other is not None and partner(doc, other) == ref:
                link(doc, ref, other)
    return True


def partner(doc: MapDocument, ref: Ref) -> Ref | None:
    """The door this door leads to (whose doorway is its target), if any."""
    rec = doc.get(ref)
    for i, other in enumerate(doc.data.get("doors", [])):
        if i != ref.index and _same(other.get("pos", ()), rec.get("target", ())):
            return Ref("doors", i)
    return None


def add_portal(doc: MapDocument, a: XY, b: XY, dir_a: str | None = None,
               dir_b: str | None = None,
               settings: EditorSettings = DEFAULT.editor) -> tuple[Ref, Ref]:
    """A two-way way between road points ``a`` and ``b`` (for example two
    areas): a door at each end, leading to the other."""
    with doc.edit():
        ra = add_door(doc, a, dir_a, settings=settings)
        rb = add_door(doc, b, dir_b, settings=settings)
        link(doc, ra, rb)
    return ra, rb


def _components(doc: MapDocument) -> list[set[int]]:
    """Roads grouped by what is joined up without doors (indexes into paths)."""
    paths = doc.data.get("paths", [])
    nets = [PathNetwork([Segment(Vec2.from_seq(a), Vec2.from_seq(b))
                         for a, b in zip(line, line[1:]) if _aligned(a, b) and not _same(a, b)])
            for line in paths]
    parent = list(range(len(paths)))

    def root(i: int) -> int:
        """Union-find root of road ``i``."""
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i, line in enumerate(paths):
        for j in range(i + 1, len(paths)):
            if root(i) == root(j):
                continue
            if any(nets[j].contains(Vec2.from_seq(p)) for p in line) or \
                    any(nets[i].contains(Vec2.from_seq(p)) for p in paths[j]):
                parent[root(i)] = root(j)
    groups: dict[int, set[int]] = {}
    for i in range(len(paths)):
        groups.setdefault(root(i), set()).add(i)
    return list(groups.values())


def overworld_bounds(doc: MapDocument) -> tuple[float, float, float, float] | None:
    """The box around the roads joined to the gateway without doors, and the
    regions they run through: the map proper, not its caves."""
    paths = doc.data.get("paths", [])
    gate = doc.data.get("gateway", {}).get("pos")
    group: set[int] = set()
    if gate is not None:
        g = Vec2.from_seq(gate)
        for comp in _components(doc):
            if any(network_of(paths[i]).contains(g) for i in comp):
                group = comp
                break
    if not group:
        return bounds(doc)
    xs = [p[0] for i in group for p in paths[i]]
    ys = [p[1] for i in group for p in paths[i]]
    for r in doc.data.get("regions", []):
        x0, y0, x1, y1 = r["rect"]
        if any(x0 <= p[0] <= x1 and y0 <= p[1] <= y1 for i in group for p in paths[i]):
            xs += [x0, x1]
            ys += [y0, y1]
    return min(xs), min(ys), max(xs), max(ys)


def network_of(line: list) -> PathNetwork:
    """One road as a network of its own."""
    return PathNetwork([Segment(Vec2.from_seq(a), Vec2.from_seq(b))
                        for a, b in zip(line, line[1:]) if _aligned(a, b) and not _same(a, b)])


def free_slot(doc: MapDocument, w: float, h: float,
              settings: EditorSettings = DEFAULT.editor) -> XY:
    """The lower-left corner of a free ``w`` x ``h`` box for a new room.

    Rooms go in a row below the map proper, ``strip_gap`` under it, side by
    side from its west edge eastwards, as the original's caves and
    passages are laid out when extracted.
    """
    box = overworld_bounds(doc) or (0.0, 0.0, 0.0, 0.0)
    top = snap(box[1] - settings.strip_gap, 1.0)
    y0 = top - h
    gap = settings.room_gap
    taken = [r["rect"] for r in doc.data.get("regions", [])]
    taken += [[min(p[0] for p in line), min(p[1] for p in line),
               max(p[0] for p in line), max(p[1] for p in line)]
              for line in doc.data.get("paths", [])]
    x = snap(box[0], 1.0)
    while True:
        cand = [x - gap, y0 - gap, x + w + gap, top + gap]
        clash = [t for t in taken
                 if t[0] < cand[2] and cand[0] < t[2] and t[1] < cand[3] and cand[1] < t[3]]
        if not clash:
            return num(x), num(y0)
        x = snap(max(t[2] for t in clash) + gap, 1.0)


def add_cave(doc: MapDocument, entry: XY, direction: str | None = None,
             name: str | None = None, length: float | None = None, bg: int = 2,
             settings: EditorSettings = DEFAULT.editor) -> dict[str, Ref]:
    """A one-room cave behind a door at road point ``entry``.

    The room is a region of its own in the strip of rooms
    (:func:`free_slot`) with an east-west road; the door back out stands at
    its west end. Returns the new ``region``, ``road``, ``door`` (in) and
    ``back`` (out).
    """
    length = length or settings.cave_length
    m = settings.room_margin
    with doc.edit():
        x0, y0 = free_slot(doc, length + 2 * m, 2 * m, settings)
        y = y0 + m
        start, end = (x0 + m, y), (x0 + m + length, y)
        n = sum(1 for r in doc.data.get("regions", []) if str(r.get("name", "")).startswith("CAVE"))
        region = add_region(doc, (x0, y0), (x0 + length + 2 * m, y0 + 2 * m),
                            name or f"CAVE {n + 1}", {"bg": bg, "sky": 0, "ground": 8})
        road = add_road(doc, [start, end])
        door = add_door(doc, entry, direction, settings=settings)
        back = add_door(doc, start, "W", settings=settings)
        link(doc, door, back)
    return {"region": region, "road": road, "door": door, "back": back}


def add_interior(doc: MapDocument, name: str | None = None,
                 size: XY | None = None,
                 settings: EditorSettings = DEFAULT.editor) -> Ref:
    """An empty interior area (a region of its own, bg 1) in the strip of
    rooms, ready for roads and a portal to it."""
    w, h = size or settings.interior_size
    with doc.edit():
        x0, y0 = free_slot(doc, w, h, settings)
        ref = add_region(doc, (x0, y0), (x0 + w, y0 + h), name,
                         {"bg": 1, "sky": 0, "ground": 8})
    return ref


# ------------------------------------------------------------ things
def _append(doc: MapDocument, kind: str, rec: dict) -> Ref:
    """Add ``rec`` to ``kind``; its ref."""
    with doc.edit():
        doc.records(kind).append(rec)
    return Ref(kind, len(doc.data[kind]) - 1)


def add_creature(doc: MapDocument, pos: XY, sidhe: bool = False,
                 settings: EditorSettings = DEFAULT.editor) -> Ref:
    """A creature on the road nearest ``pos``; a Sidhe hunts the hero in
    the area it stands in."""
    pos = onto_road(doc, pos, settings.road_snap)
    if sidhe:
        rec = {"id": doc.unique_id("creatures", "sidhe"), "name": "SIDHE",
               "pos": point(*pos), "heading": "E", "hunts": True, "sprite": "sidhe",
               "tags": ["sidhe"]}
    else:
        rec = {"id": doc.unique_id("creatures", "creature"), "name": "CREATURE",
               "pos": point(*pos), "heading": "E", "hostile": False}
    return _append(doc, "creatures", rec)


def add_item(doc: MapDocument, pos: XY, settings: EditorSettings = DEFAULT.editor) -> Ref:
    """An item lying on the road nearest ``pos``."""
    pos = onto_road(doc, pos, settings.road_snap)
    ident = doc.unique_id("items", "item")
    return _append(doc, "items", {"id": ident, "name": ident.upper().replace("_", " "),
                                  "pos": point(*pos), "sprite": "item"})


def add_prop(doc: MapDocument, pos: XY, kind: str = "tree") -> Ref:
    """A prop (a tree, a stone, a hut, ...) for the perspective view."""
    return _append(doc, "props", {"kind": kind, "pos": point(*pos)})


def add_scenery(doc: MapDocument, pos: XY, bitmap: int = 0) -> Ref:
    """A single original-style scenery picture (drawn with the original's art)."""
    area = region_name_at(doc, pos)
    return _append(doc, "scenery", {"area": area, "pos": point(*pos), "bitmap": bitmap})


def add_anchor(doc: MapDocument, pos: XY, name: str = "PLACE") -> Ref:
    """A named point that names the area around it outside every region."""
    return _append(doc, "anchors", {"name": name, "pos": point(*pos)})


def add_action(doc: MapDocument, kind: str, a: XY, b: XY,
               pos: XY | None = None) -> Ref:
    """An action of ``kind`` live in the zone spanned by ``a`` and ``b``,
    happening at ``pos`` (default: the zone's centre), with the data its
    kind needs from :data:`~.schema.ACTION_TEMPLATES`."""
    zone = norm_rect(a, b)
    at = pos or ((zone[0] + zone[2]) / 2, (zone[1] + zone[3]) / 2)
    rec: dict[str, Any] = {"id": doc.unique_id("actions", kind), "kind": kind,
                           "pos": point(*at), "zone": zone, "compass": ["N", "E", "S", "W"]}
    for k, v in ACTION_TEMPLATES[kind].items():
        rec[k] = point(*at) if v is None else _copy(v)
    return _append(doc, "actions", rec)


def add_rule(doc: MapDocument, pos: XY, item: str | None = None) -> Ref:
    """A drop rule at ``pos`` for ``item`` (default: the first item)."""
    items = [i["id"] for i in doc.data.get("items", [])]
    rec = {"id": doc.unique_id("rules", "rule"), "on": "drop",
           "item": item or (items[0] if items else ""), "at": point(*pos), "radius": 1}
    return _append(doc, "rules", rec)


def _copy(v: Any) -> Any:
    """A deep copy of plain JSON data."""
    if isinstance(v, dict):
        return {k: _copy(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_copy(x) for x in v]
    return v


def region_name_at(doc: MapDocument, pos: XY) -> str:
    """The name of the first region containing ``pos`` ("" if none)."""
    for r in doc.data.get("regions", []):
        x0, y0, x1, y1 = r["rect"]
        if x0 <= pos[0] <= x1 and y0 <= pos[1] <= y1:
            return r.get("name", "")
    return ""


# ------------------------------------------------------------ picking
def _seg_dist(p: XY, a: list, b: list) -> float:
    """Distance from ``p`` to the piece from ``a`` to ``b``."""
    lo_x, hi_x = sorted((a[0], b[0]))
    lo_y, hi_y = sorted((a[1], b[1]))
    q = (min(max(p[0], lo_x), hi_x), min(max(p[1], lo_y), hi_y))
    return ((p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2) ** 0.5


def _dist(p: XY, q: Iterable[float]) -> float:
    """Distance between two points."""
    qx, qy = q
    return ((p[0] - qx) ** 2 + (p[1] - qy) ** 2) ** 0.5


PICK_ORDER = ("gateway", "doors", "creatures", "items", "rules", "actions", "anchors",
              "scenery", "props", "altar")
"""What a click picks first when things overlap."""


def pick(doc: MapDocument, p: XY, tol: float) -> Ref | None:
    """The thing under ``p`` (within ``tol`` world units): points first,
    then road corners and pieces, then rectangle corners, then the
    smallest region or zone around ``p``."""
    for kind in PICK_ORDER:
        if kind in POINT_KINDS:
            ref = Ref(kind)
            at = position(doc, ref) if doc.get(ref) is not None else None
            if at is not None and _dist(p, at) <= tol:
                return ref
            continue
        best = None
        for i, rec in enumerate(doc.data.get(kind, [])):
            at = position(doc, Ref(kind, i))
            if at is not None and _dist(p, at) <= tol:
                d = _dist(p, at)
                if best is None or d < best[0]:
                    best = (d, Ref(kind, i))
        if best:
            return best[1]
    for i, line in enumerate(doc.data.get("paths", [])):
        for j, q in enumerate(line):
            if _dist(p, q) <= tol:
                return Ref("paths", i, vertex=j)
    best = None
    for i, line in enumerate(doc.data.get("paths", [])):
        for k, (a, b) in enumerate(zip(line, line[1:])):
            d = _seg_dist(p, a, b)
            if d <= tol and (best is None or d < best[0]):
                best = (d, Ref("paths", i, segment=k))
    if best:
        return best[1]
    corner = pick_corner(doc, p, tol)
    if corner:
        return corner[0]
    inside = []
    for kind in ("actions", "regions", "scatter"):
        for i, rec in enumerate(doc.data.get(kind, [])):
            r = rec.get(RECT_KEYS[kind])
            if r and r[0] <= p[0] <= r[2] and r[1] <= p[1] <= r[3]:
                inside.append(((r[2] - r[0]) * (r[3] - r[1]), Ref(kind, i)))
    return min(inside, key=lambda t: t[0])[1] if inside else None


def corners(rect: list) -> list[XY]:
    """A rectangle's corners in :func:`resize_rect` order."""
    x0, y0, x1, y1 = rect
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def pick_corner(doc: MapDocument, p: XY, tol: float,
                only: Ref | None = None) -> tuple[Ref, int] | None:
    """A rectangle corner under ``p``: the rectangle and the corner number."""
    refs = [only] if only else [Ref(k, i) for k in RECT_KEYS
                                for i in range(len(doc.data.get(k, [])))]
    for ref in refs:
        if ref is None or ref.kind not in RECT_KEYS or not doc.exists(ref):
            continue
        rect = doc.get(ref).get(RECT_KEYS[ref.kind])
        if not rect:
            continue
        for c, q in enumerate(corners(rect)):
            if _dist(p, q) <= tol:
                return ref.whole, c
    return None
