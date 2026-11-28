"""Save and restore the mutable parts of the world as JSON.

Static data (paths, props, regions) comes from the map file, so a save only
stores what can change: hero, item locations, creature state, door locks
and quest flags. Like the original, saves are numbered "versions".
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .geometry import Facing, Vec2
from .world.model import World

FORMAT = 2
"""Save file format version; older files are refused."""


def _pos(v: Vec2 | None) -> list[float] | None:
    """A position for JSON (None stays None)."""
    return v.to_list() if v is not None else None


def snapshot(world: World) -> dict[str, Any]:
    """Everything in ``world`` that can change, as JSON-ready data."""
    h = world.hero
    return {
        "format": FORMAT,
        "hero": {"pos": _pos(h.pos), "camera": h.camera.name, "heading": h.heading.name,
                 "pockets": list(h.pockets), "selected": h.selected, "shade": h.shade,
                 "rating": h.rating, "victories": h.victories},
        "items": {i.id: {"pos": _pos(i.pos), "holder": i.holder} for i in world.items.values()},
        "creatures": {c.id: {"pos": _pos(c.pos), "heading": c.heading.name,
                             "hostile": c.hostile, "wants": c.wants, "gives": c.gives,
                             "daunted_for": c.daunted_for}
                      for c in world.creatures.values()},
        "doors": {d.id: {"locked": d.locked} for d in world.doors.values()},
        "flags": sorted(world.flags),
        "banished": sorted(world.banished),
    }


def restore(world: World, data: dict[str, Any]) -> None:
    """Put a :func:`snapshot` back into ``world`` (loaded from the same map)."""
    if data.get("format") != FORMAT:
        raise ValueError(f"Unsupported save format {data.get('format')!r}")
    h, hd = world.hero, data["hero"]
    h.pos = Vec2.from_seq(hd["pos"])
    h.camera, h.heading = Facing[hd["camera"]], Facing[hd["heading"]]
    h.pockets, h.selected, h.shade = list(hd["pockets"]), hd["selected"], hd["shade"]
    h.rating, h.victories = hd["rating"], hd["victories"]
    for iid, d in data["items"].items():
        item = world.items[iid]
        item.pos = Vec2.from_seq(d["pos"]) if d["pos"] else None
        item.holder = d["holder"]
    for cid in data["banished"]:
        world.creatures.pop(cid, None)
    world.banished = set(data["banished"])
    for cid, d in data["creatures"].items():
        c = world.creatures[cid]
        c.pos, c.heading = Vec2.from_seq(d["pos"]), Facing[d["heading"]]
        c.hostile, c.wants, c.gives = d["hostile"], d["wants"], d["gives"]
        c.daunted_for = d["daunted_for"]
    for did, d in data["doors"].items():
        world.doors[did].locked = d["locked"]
    world.flags = set(data["flags"])
    world.invalidate_paths()


def save_path(directory: Path, version: int) -> Path:
    """The file of saved game number ``version``."""
    return directory / f"tirnanog_{version:02d}.json"


def save_game(world: World, directory: Path, version: int = 1) -> Path:
    """Write ``world`` as saved game ``version``; returns the file."""
    directory.mkdir(parents=True, exist_ok=True)
    path = save_path(directory, version)
    path.write_text(json.dumps(snapshot(world), indent=1), "utf-8")
    return path


def load_game(world: World, directory: Path, version: int = 1) -> None:
    """Restore saved game ``version`` into ``world``."""
    restore(world, json.loads(save_path(directory, version).read_text("utf-8")))
