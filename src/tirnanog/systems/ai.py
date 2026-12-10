"""Ordinary creatures: wander, chase and flee.

Creatures follow the same road rules as the hero. They walk node to node
and at each node pick a new way, preferring not to turn back unless at a
dead end, and never wandering through doors. A hostile creature that sees
the hero along a straight, unbroken stretch of road gives chase; a
daunted one runs away. Guards and oracles (speed 0) stay put.

The original's Sidhe are handled by :mod:`tirnanog.systems.sidhe`.
"""

from __future__ import annotations

import random

from ..config import DEFAULT, Settings
from ..geometry import Facing
from ..world.model import Creature, World
from ..world.paths import EPS


class CreatureAI:
    """Moves every ordinary (non-Sidhe) creature each frame."""

    def __init__(self, world: World, rng: random.Random, settings: Settings = DEFAULT) -> None:
        """Move ``world``'s ordinary creatures, choosing at random with ``rng``."""
        self.world = world
        self.rng = rng
        self.rules = settings.creatures

    def update(self, dt: float) -> None:
        """Advance every ordinary creature by ``dt`` seconds."""
        for c in self.world.creatures.values():
            if c.hunts:
                continue
            c.daunted_for = max(0.0, c.daunted_for - dt)
            self._think(c)
            speed = self.rules.speed if c.speed is None else c.speed
            if c.daunted_for > 0:
                speed *= self.rules.flee_factor
            self._advance(c, speed * dt)

    def _sees_hero(self, c: Creature) -> Facing | None:
        """The way to the hero if ``c`` can see him. An invisible hero, or
        one protected against ``c``, goes unseen."""
        if self.world.hero_invisible() or self.world.hero_protected_from(c):
            return None
        sight = self.rules.sight if c.sight is None else c.sight
        return self.world.paths.straight_way(c.pos, self.world.hero.pos, sight)

    def _think(self, c: Creature) -> None:
        """Chase the hero if hostile, flee if daunted, else keep going."""
        towards = self._sees_hero(c)
        if towards is None:
            return
        if c.daunted_for > 0:
            c.heading = towards.opposite
        elif c.hostile:
            c.heading = towards

    def _advance(self, c: Creature, distance: float) -> None:
        """Walk ``distance`` along the roads, choosing a way at every node."""
        if distance <= EPS:
            return
        net = self.world.paths
        # Stop short of the hero, so a fight happens instead of an overlap.
        if c.hostile and c.daunted_for <= 0 and self._sees_hero(c) == c.heading:
            gap = c.pos.distance(self.world.hero.pos)
            if gap < self.rules.stop_gap:
                return
            distance = min(distance, max(0.0, gap - self.rules.stop_gap))
        net.walk(c, distance, lambda: self._choose_exit(c))

    def _choose_exit(self, c: Creature) -> None:
        """At a node: pick a way at random, not back and not through a door
        if there is any other choice; seeing the hero overrides it."""
        exits = self.world.paths.exits(c.pos)
        door_dirs = {d.direction for d in self.world.door_at(c.pos)}
        exits = [e for e in exits if e not in door_dirs] or exits
        forward = [e for e in exits if e != c.heading.opposite]
        choices = forward or exits
        if choices:
            c.heading = self.rng.choice(choices)
        self._think(c)
