"""Build a :class:`~tirnanog.world.model.World` from a JSON map.

The map is data, not code, so new areas or a whole decoded map can be
added without touching the engine. Schema (coordinates in world units,
directions as ``"N"``, ``"E"``, ``"S"``, ``"W"``; ``?`` marks optional keys)::

    {
      "gateway":   {"pos": [x, y], "facing": "N"},
      "altar":     [x, y],
      "paths":     [[[x, y], [x, y], ...], ...],      # polylines, axis-aligned
      "regions":   [{"name", "rect": [x0, y0, x1, y1], "style"?: {"bg", "sky", "ground"}}],
      "anchors":   [{"name", "pos", "radius"?}],      # nearest wins
      "props":     [{"kind", "pos", "scale"?}],
      "scatter":   [{"kind", "rect", "count", "seed"?, "min_offset"?}],
      "items":     [{"id", "name", "pos" | "holder" | neither (hidden),
                     "attack"?, "defence"?, "power"?, "tags"?, "sprite"?,
                     "protects"?: [{"tag", "region"?}], "banishes"?,
                     "invisible"?, "description"?}],
      "creatures": [{"id", "name", "pos", "heading"?, "hostile"?, "rating"?,
                     "sight"?, "speed"?, "wants"?, "gives"?, "says"?, "sprite"?,
                     "tags"?, "guard"?, "hunts"?, "home"?, "leads"?}],
      "doors":     [{"id", "pos", "direction", "target", "target_facing"?,
                     "exit_heading"?, "key"?, "locked"?, "visible"?, "symbol"?}],
      "scenery":   [{"area", "pos", "half", "items", "doors"?}       # a row
                    | {"area", "pos", "bitmap", "flip"?, "action"?}], # a single
      "rules":     [{"id", "on"?, "item", "at" | "near", "radius"?,
                     "requires_items"?, "requires_flags"?, "consume"?, "reveal"?,
                     "set_flags"?, "pacify"?, "message"?, "win"?, "once"?}],
      "actions":   [{"id", "kind", "pos", "zone": [x0, y0, x1, y1],
                     "compass": [N, E, S, W], ...kind data}],   # see systems.actions
      "texts":     {name: text},                  # the original's messages
      "combine":   {"gfx", "into"},               # two half torcs make the torc
      "oracle_area": name                         # where oracle objects speak
    }

Items may carry ``"gfx"``, the original's bitmap number; Sidhe may carry
``"leads": {"charm", "to", "restart"}`` (see ``systems.sidhe``).

Scenery row doors are ``{"item", "facing", "bitmap", "door"?, "lock"?,
"hidden"?, "at"?}`` (see :class:`~tirnanog.world.model.SceneryDoor`).
Regions are matched in file order, so list small regions before large ones.
"""

from __future__ import annotations

import itertools
import json
import random
from importlib import resources
from pathlib import Path
from typing import Any, overload

from ..geometry import Facing, Vec2
from .model import (
    Action,
    Anchor,
    Creature,
    Door,
    Hero,
    Item,
    Lead,
    Prop,
    Region,
    Rule,
    Scenery,
    SceneryDoor,
    World,
)
from .paths import Segment
from .validate import validate

Data = dict[str, Any]


def _vec(d: Data, key: str) -> Vec2 | None:
    """``d[key]`` as a vector, or None if absent."""
    return Vec2.from_seq(d[key]) if d.get(key) is not None else None


@overload
def _facing(d: Data, key: str, default: str) -> Facing: ...
@overload
def _facing(d: Data, key: str, default: None = None) -> Facing | None: ...
def _facing(d: Data, key: str, default: str | None = None) -> Facing | None:
    """``d[key]`` as a direction, or ``default`` (None if not given)."""
    text = d.get(key) or default
    return Facing.parse(text) if text else None


def _compass(letters: list[str]) -> tuple[Facing, Facing, Facing, Facing]:
    """An action's local north, east, south and west as world directions."""
    north, east, south, west = (Facing.parse(c) for c in letters)
    return north, east, south, west


def _polyline(points: list[list[float]]) -> list[Segment]:
    """Consecutive points of a polyline as segments."""
    pts = [Vec2.from_seq(p) for p in points]
    return [Segment(a, b) for a, b in itertools.pairwise(pts)]


def _scatter(spec: Data, segments: list[Segment]) -> list[Prop]:
    """Place ``count`` props at random in a rectangle, off the roads.

    Seeded, so a given map always looks the same.
    """
    rng = random.Random(spec.get("seed", 0))
    x0, y0, x1, y1 = spec["rect"]
    min_off = spec.get("min_offset", 0.8)
    props: list[Prop] = []
    attempts = 0
    while len(props) < spec["count"] and attempts < spec["count"] * 20:
        attempts += 1
        p = Vec2(rng.uniform(x0, x1), rng.uniform(y0, y1))
        if all(s.distance(p) >= min_off for s in segments):
            props.append(Prop(spec["kind"], p, rng.uniform(0.8, 1.25)))
    return props


# ------------------------------------------------------------ one per kind
def parse_item(d: Data) -> Item:
    """An item record."""
    return Item(
        id=d["id"], name=d["name"], pos=_vec(d, "pos"), holder=d.get("holder"),
        attack=d.get("attack", 0), defence=d.get("defence", 0), power=d.get("power", 0),
        tags=frozenset(d.get("tags", [])), sprite=d.get("sprite", "item"),
        protects=tuple((p["tag"], p.get("region")) for p in d.get("protects", [])),
        banishes=frozenset(d.get("banishes", [])),
        invisible=d.get("invisible", False), description=d.get("description", ""),
        gfx=d.get("gfx"))


_CREATURE_FIELDS = ("hostile", "sight", "speed", "wants", "gives", "says", "sprite",
                    "guard", "rating", "hunts")


def _lead(d: Data) -> Lead:
    """A Sidhe's ``leads`` record."""
    return Lead(d["charm"], Vec2.from_seq(d["to"]), Vec2.from_seq(d["restart"]))


def parse_creature(d: Data) -> Creature:
    """A creature record."""
    return Creature(id=d["id"], name=d["name"], pos=Vec2.from_seq(d["pos"]),
                    heading=_facing(d, "heading", "E"), tags=frozenset(d.get("tags", [])),
                    leads=_lead(d["leads"]) if d.get("leads") else None,
                    **{k: d[k] for k in _CREATURE_FIELDS if k in d})


def parse_door(d: Data) -> Door:
    """A door record."""
    return Door(id=d["id"], pos=Vec2.from_seq(d["pos"]), direction=Facing.parse(d["direction"]),
                target=Vec2.from_seq(d["target"]),
                target_facing=_facing(d, "target_facing"),
                exit_heading=_facing(d, "exit_heading"),
                key=d.get("key"), locked=d.get("locked", False),
                visible=d.get("visible", True), symbol=d.get("symbol", ""))


def parse_rule(d: Data) -> Rule:
    """A puzzle rule record."""
    return Rule(id=d["id"], on=d.get("on", "drop"), item=d["item"], at=_vec(d, "at"),
                near=d.get("near"), radius=d.get("radius", 1.0),
                requires_items=tuple(d.get("requires_items", [])),
                requires_flags=tuple(d.get("requires_flags", [])),
                consume=d.get("consume", False), reveal=tuple(d.get("reveal", [])),
                set_flags=tuple(d.get("set_flags", [])), pacify=d.get("pacify", False),
                message=d.get("message", ""), win=d.get("win", False),
                once=d.get("once", True))


def parse_scenery_door(d: Data) -> SceneryDoor:
    """A door in a scenery row."""
    return SceneryDoor(item=d["item"], facing=Facing.parse(d["facing"]), bitmap=d["bitmap"],
                       door=d.get("door", ""), lock=d.get("lock", 0),
                       hidden=d.get("hidden", False), at=_vec(d, "at"))


def parse_scenery(d: Data) -> Scenery:
    """A scenery row or single bitmap."""
    return Scenery(area=d["area"], pos=Vec2.from_seq(d["pos"]), half=d.get("half", 0.0),
                   items=tuple(d.get("items", ())),
                   doors=tuple(parse_scenery_door(x) for x in d.get("doors", ())),
                   bitmap=d.get("bitmap"), flip=d.get("flip", False),
                   action=d.get("action", False))


def parse_region(d: Data) -> Region:
    """A region record."""
    x0, y0, x1, y1 = d["rect"]
    return Region(d["name"], x0, y0, x1, y1, style=d.get("style"))


_ACTION_KEYS = ("id", "kind", "pos", "zone", "compass")


def parse_action(d: Data) -> Action:
    """An action record; keys beyond the common ones are its data."""
    return Action(id=d["id"], kind=d["kind"], pos=Vec2.from_seq(d["pos"]),
                  zone=tuple(d["zone"]), compass=_compass(d["compass"]),
                  data={k: v for k, v in d.items() if k not in _ACTION_KEYS})


def parse_anchor(d: Data) -> Anchor:
    """An anchor record."""
    return Anchor(d["name"], Vec2.from_seq(d["pos"]), d.get("radius", float("inf")))


# ------------------------------------------------------------ the world
def build_world(data: Data) -> World:
    """Build a world from a parsed map (see the module doc), unchecked.

    The level editor uses this to show :func:`~.validate.problems` live
    instead of refusing a half-made map.
    """
    segments = [seg for line in data["paths"] for seg in _polyline(line)]
    props = [Prop(p["kind"], Vec2.from_seq(p["pos"]), p.get("scale", 1.0))
             for p in data.get("props", [])]
    for spec in data.get("scatter", []):
        props.extend(_scatter(spec, segments))

    gate = data["gateway"]
    gateway = Vec2.from_seq(gate["pos"])
    gateway_facing = _facing(gate, "facing", "N")
    world = World(
        hero=Hero(pos=gateway, camera=gateway_facing, heading=gateway_facing.right),
        segments=segments,
        regions=[parse_region(r) for r in data.get("regions", [])],
        props=props,
        items={d["id"]: parse_item(d) for d in data.get("items", [])},
        creatures={d["id"]: parse_creature(d) for d in data.get("creatures", [])},
        doors={d["id"]: parse_door(d) for d in data.get("doors", [])},
        gateway=gateway, gateway_facing=gateway_facing,
        altar=Vec2.from_seq(data.get("altar", gate["pos"])),
        seal_tag=data.get("seal_tag", "seal"),
        rules=[parse_rule(d) for d in data.get("rules", [])],
        anchors=[parse_anchor(a) for a in data.get("anchors", [])],
        scenery=[parse_scenery(s) for s in data.get("scenery", [])],
        actions=[parse_action(a) for a in data.get("actions", [])],
        texts=dict(data.get("texts", {})),
        combine=(data["combine"]["gfx"], data["combine"]["into"]) if "combine" in data else None,
        oracle_area=data.get("oracle_area", ""),
    )
    for d in data.get("creatures", []):
        c = world.creatures[d["id"]]
        if c.hunts:                                 # a Sidhe never leaves its area
            c.home = d.get("home") or world.region_name(c.pos)
    return world


def world_from_dict(data: Data) -> World:
    """Build and validate a world from a parsed map (see the module doc)."""
    world = build_world(data)
    validate(world)
    return world


def load_world(path: str | Path | None = None) -> World:
    """Load a map file, defaulting to the bundled demo map."""
    if path is None:
        text = resources.files("tirnanog.data").joinpath("world.json").read_text("utf-8")
    else:
        text = Path(path).read_text("utf-8")
    return world_from_dict(json.loads(text))
