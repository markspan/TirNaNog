"""Creature behaviour: wander, chase, flee.

Creatures follow the same path rules as the hero. They advance node to
node; at each node they pick a new exit, preferring not to turn back
unless at a dead end. Hostile creatures that can see the hero along a
straight stretch of path give chase; daunted ones retreat.
"""

from __future__ import annotations

import random

from ..geometry import Facing
from ..world.model import Creature, World
from ..world.paths import EPS
from .movement import step_along

FLEE_SPEED_FACTOR = 1.3


class CreatureAI:
    def __init__(self, world: World, rng: random.Random) -> None:
        self.world = world
        self.rng = rng

    def update(self, dt: float) -> None:
        for c in self.world.creatures.values():
            c.daunted_for = max(0.0, c.daunted_for - dt)
            c.anim_t += dt
            self._think(c)
            speed = c.speed * (FLEE_SPEED_FACTOR if c.daunted_for > 0 else 1.0)
            self._advance(c, speed * dt)

    def _think(self, c: Creature) -> None:
        towards = self._direction_to_hero(c)
        if towards is None:
            return
        if c.daunted_for > 0:
            c.heading = towards.opposite
        elif c.hostile:
            c.heading = towards

    def _direction_to_hero(self, c: Creature) -> Facing | None:
        """Direction to the hero if he is in plain sight on the same path.

        An invisible hero (torc) or one protected against this creature
        (harp, daisy...) is ignored, so it neither chases nor flees.
        """
        if self.world.hero_invisible() or self.world.hero_protected_from(c):
            return None
        rel = self.world.hero.pos - c.pos
        dist = rel.length()
        if dist > c.sight or dist < EPS:
            return None
        if abs(rel.y) < EPS:
            d = Facing.EAST if rel.x > 0 else Facing.WEST
        elif abs(rel.x) < EPS:
            d = Facing.NORTH if rel.y > 0 else Facing.SOUTH
        else:
            return None
        # Line of sight means an unbroken path between us.
        return d if self.world.paths.travel_limit(c.pos, d) >= dist - EPS else None

    def _advance(self, c: Creature, distance: float) -> None:
        if distance <= EPS:
            return  # stationary creatures (guards, oracles) stay put
        net = self.world.paths
        # Stop short of the hero so hostile creatures fight instead of overlapping.
        if c.hostile and c.daunted_for <= 0 and self._direction_to_hero(c) == c.heading:
            gap = c.pos.distance(self.world.hero.pos)
            if gap < 0.6:
                return
            distance = min(distance, max(0.0, gap - 0.6))
        while distance > EPS:
            c.pos, moved = step_along(net, c.pos, c.heading, distance, stop_at_nodes=True)
            distance -= moved
            if c.pos in net.nodes or moved <= EPS:
                self._choose_exit(c)
                if moved <= EPS and net.travel_limit(c.pos, c.heading) <= EPS:
                    return

    def _choose_exit(self, c: Creature) -> None:
        exits = self.world.paths.exits(c.pos)
        # Creatures do not wander through doors.
        door_dirs = {d.direction for d in self.world.door_at(c.pos)}
        exits = [e for e in exits if e not in door_dirs] or exits
        forward = [e for e in exits if e != c.heading.opposite]
        choices = forward or exits
        if choices:
            c.heading = self.rng.choice(choices)
        self._think(c)  # sight of the hero overrides a random choice
