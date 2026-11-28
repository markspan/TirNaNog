"""Build a :class:`World` from a JSON description.

The map is data, not code, so new areas or a full map transcription can be
added without touching the engine. Schema (all coordinates in world units):

    {
      "gateway": {"pos": [x, y], "facing": "N"},
      "altar":   [x, y],
      "paths":   [[[x, y], [x, y], ...], ...],      # polylines, axis-aligned
      "regions": [{"name": str, "rect": [x0, y0, x1, y1]}],
      "props":   [{"kind": str, "pos": [x, y], "scale": float}],
      "scatter": [{"kind": str, "rect": [...], "count": int, "seed": int,
                   "min_offset": float}],
      "items":   [{"id", "name", "pos" | "holder", "attack", "defence",
                   "tags": [...], "sprite"}],
      "creatures": [{"id", "name", "pos", "heading", "hostile", "strength",
                     "sight", "speed", "wants", "gives", "says", "sprite"}],
      "doors":   [{"id", "pos", "direction", "target", "target_facing",
                   "key", "locked", "visible"}]
    }

Regions are matched in file order, so list small regions before large ones.
"""

from __future__ import annotations

import json
import random
from importlib import resources
from pathlib import Path
from typing import Any

from ..geometry import Facing, Vec2
from .model import Creature, Door, Hero, Item, Prop, Region, World
from .paths import Segment


def _polyline(points: list[list[float]]) -> list[Segment]:
    pts = [Vec2.from_seq(p) for p in points]
    return [Segment(a, b) for a, b in zip(pts, pts[1:])]


def _scatter(spec: dict[str, Any], segments: list[Segment]) -> list[Prop]:
    """Deterministically place ``count`` props in a rectangle, off the paths.

    Uses a seeded Mersenne Twister so a given map always looks the same.
    """
    rng = random.Random(spec.get("seed", 0))
    x0, y0, x1, y1 = spec["rect"]
    min_off = spec.get("min_offset", 0.8)
    props: list[Prop] = []
    attempts = 0
    while len(props) < spec["count"] and attempts < spec["count"] * 20:
        attempts += 1
        p = Vec2(rng.uniform(x0, x1), rng.uniform(y0, y1))
        if all(_dist_to_segment(p, s) >= min_off for s in segments):
            props.append(Prop(spec["kind"], p, rng.uniform(0.8, 1.25)))
    return props


def _dist_to_segment(p: Vec2, s: Segment) -> float:
    lo_x, hi_x = sorted((s.a.x, s.b.x))
    lo_y, hi_y = sorted((s.a.y, s.b.y))
    cx = min(max(p.x, lo_x), hi_x)
    cy = min(max(p.y, lo_y), hi_y)
    return p.distance(Vec2(cx, cy))


def world_from_dict(data: dict[str, Any]) -> World:
    segments = [seg for line in data["paths"] for seg in _polyline(line)]

    props = [Prop(p["kind"], Vec2.from_seq(p["pos"]), p.get("scale", 1.0))
             for p in data.get("props", [])]
    for spec in data.get("scatter", []):
        props.extend(_scatter(spec, segments))

    items = {}
    for d in data.get("items", []):
        items[d["id"]] = Item(
            id=d["id"], name=d["name"],
            pos=Vec2.from_seq(d["pos"]) if "pos" in d else None,
            holder=d.get("holder"),
            attack=d.get("attack", 0), defence=d.get("defence", 0),
            tags=frozenset(d.get("tags", [])), sprite=d.get("sprite", "item"),
        )

    creatures = {}
    for d in data.get("creatures", []):
        kwargs = {k: d[k] for k in ("hostile", "strength", "sight", "speed",
                                    "wants", "gives", "says", "sprite") if k in d}
        creatures[d["id"]] = Creature(
            id=d["id"], name=d["name"], pos=Vec2.from_seq(d["pos"]),
            heading=Facing.parse(d.get("heading", "E")), **kwargs)

    doors = {}
    for d in data.get("doors", []):
        doors[d["id"]] = Door(
            id=d["id"], pos=Vec2.from_seq(d["pos"]),
            direction=Facing.parse(d["direction"]),
            target=Vec2.from_seq(d["target"]),
            target_facing=Facing.parse(d["target_facing"]),
            key=d.get("key"), locked=d.get("locked", False),
            visible=d.get("visible", True))

    gate = data["gateway"]
    gateway = Vec2.from_seq(gate["pos"])
    gateway_facing = Facing.parse(gate.get("facing", "N"))

    world = World(
        hero=Hero(pos=gateway, camera=gateway_facing, heading=gateway_facing.right),
        segments=segments,
        regions=[Region(r["name"], *r["rect"]) for r in data.get("regions", [])],
        props=props, items=items, creatures=creatures, doors=doors,
        gateway=gateway, gateway_facing=gateway_facing,
        altar=Vec2.from_seq(data.get("altar", gate["pos"])),
        seal_tag=data.get("seal_tag", "seal"),
    )
    _validate(world)
    return world


def _validate(world: World) -> None:
    """Fail fast on map authoring errors rather than mid-game."""
    net = world.paths
    problems = []
    if not net.contains(world.gateway):
        problems.append("gateway is not on a path")
    for c in world.creatures.values():
        if not net.contains(c.pos):
            problems.append(f"creature {c.id} is not on a path")
    for d in world.doors.values():
        if not net.contains(d.pos):
            problems.append(f"door {d.id} is not on a path")
        if not net.contains(d.target):
            problems.append(f"door {d.id} target is not on a path")
        if d.key and d.key not in world.items:
            problems.append(f"door {d.id} key {d.key!r} does not exist")
    for i in world.items.values():
        if (i.pos is None) == (i.holder is None):
            problems.append(f"item {i.id} needs exactly one of pos/holder")
        if i.holder and i.holder not in world.creatures:
            problems.append(f"item {i.id} holder {i.holder!r} does not exist")
    for c in world.creatures.values():
        for ref in (c.wants, c.gives):
            if ref and ref not in world.items:
                problems.append(f"creature {c.id} references unknown item {ref!r}")
    if problems:
        raise ValueError("Invalid world:\n  " + "\n  ".join(problems))


def load_world(path: str | Path | None = None) -> World:
    """Load a map file, defaulting to the bundled demo map."""
    if path is None:
        text = resources.files("tirnanog.data").joinpath("world.json").read_text("utf-8")
    else:
        text = Path(path).read_text("utf-8")
    return world_from_dict(json.loads(text))
