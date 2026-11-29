"""Consistency checks for a freshly loaded world.

Map mistakes (a door off the road, a rule naming a missing item) are
reported all at once when the map loads, rather than surfacing mid-game.
"""

from __future__ import annotations

from .model import World
from .paths import PathNetwork


def problems(world: World) -> list[str]:
    """Every inconsistency found in ``world``, as readable sentences."""
    net = world.paths
    roads = PathNetwork(world.segments)     # without door stubs: a door is on one of its own
    found: list[str] = []
    if not net.contains(world.gateway):
        found.append("gateway is not on a path")
    for c in world.creatures.values():
        if not net.contains(c.pos):
            found.append(f"creature {c.id} is not on a path")
        for ref in (c.wants, c.gives):
            if ref and ref not in world.items:
                found.append(f"creature {c.id} references unknown item {ref!r}")
    for d in world.doors.values():
        if not roads.contains(d.pos):
            found.append(f"door {d.id} is not on a path")
        if not net.contains(d.target):
            found.append(f"door {d.id} target is not on a path")
        if d.key and d.key not in world.items:
            found.append(f"door {d.id} key {d.key!r} does not exist")
    revealed = {r for rule in world.rules for r in rule.reveal}
    given = {c.gives for c in world.creatures.values() if c.gives}
    given |= {a.data["gives"] for a in world.actions if a.data.get("gives")}
    if world.combine:
        given.add(world.combine[1])
    for a in world.actions:
        if a.data.get("gives") and a.data["gives"] not in world.items:
            found.append(f"action {a.id} gives unknown item {a.data['gives']!r}")
    for i in world.items.values():
        if i.pos is not None and i.holder is not None:
            found.append(f"item {i.id} has both pos and holder")
        if i.pos is None and i.holder is None and i.id not in revealed | given:
            found.append(f"item {i.id} is hidden but nothing reveals it")
        if i.holder and i.holder not in world.creatures:
            found.append(f"item {i.id} holder {i.holder!r} does not exist")
    for r in world.rules:
        found += [f"rule {r.id} references unknown item {x!r}"
                  for x in (r.item, *r.reveal, *r.requires_items) if x not in world.items]
        if r.near and r.near not in world.creatures:
            found.append(f"rule {r.id} references unknown creature {r.near!r}")
    return found


def validate(world: World) -> None:
    """Raise ``ValueError`` listing every problem, if there are any."""
    found = problems(world)
    if found:
        raise ValueError("Invalid world:\n  " + "\n  ".join(found))
