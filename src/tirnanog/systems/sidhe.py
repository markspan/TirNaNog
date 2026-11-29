"""The original's Sidhe, rule for rule (code at 0x82F6..0x85E0).

Each area has at most one Sidhe (area record +11). It only acts while the
hero is in its area, and it never leaves that area:

* it walks the roads towards the hero at half his speed (0x8456), turning
  at junctions onto the shortest road route (the original walks to the
  next crossing on his side and decides again; the result is the same
  without its dead ends). Where no road leads to him it falls back on
  the original's choice, so it never stands still;
* within 20 map units on both axes it calls "sidhe!", once per approach,
  with a beep (0x8399; :class:`~tirnanog.events.SidheWarning`);
* while the hero thrusts carrying weapon power 2 or more, a Sidhe on his
  road within 3 units of the point 8 units ahead of him vanishes on the
  spot for 60 frames, then carries on from there (0x826E). There are no
  odds, and it cannot be killed;
* closer than 6 units on both axes, it kills the hero (0x83D8): he drops
  everything and starts again at the gateway. This publishes
  :class:`~tirnanog.events.HeroCaught`; the combat system does the rest;
* while the hero is caught it only walks (0x835A); while he lies dead it
  roams its area: on along the road, a random way at each crossing (never
  back unless it must), instead of standing over his remains;
* a Sidhe with ``leads`` (the Forest of Cern's) that touches a hero
  carrying an item tagged ``leads["charm"]`` (the Harp) leaves him be and
  walks off to ``leads["to"]``, then starts again at ``leads["restart"]``
  (0x83E9, 0x8365): following it shows the way to a hidden door.

The distances, times and power are parameters (:class:`~tirnanog.config.SidheRules`).
"""

from __future__ import annotations

import random

from ..config import DEFAULT, Settings
from ..events import EventBus, HeroCaught, Message, SidheWarning, Sound
from ..geometry import STEP, Facing, Vec2
from ..world.model import Creature, World
from ..world.paths import EPS
from ..world.routing import RoadRouter


class SidheSystem:
    """Moves the Sidhe and applies their warning, vanishing and killing."""

    def __init__(self, world: World, bus: EventBus, settings: Settings = DEFAULT,
                 rng: random.Random | None = None) -> None:
        """Apply ``settings.sidhe`` to the Sidhe of ``world``; ``rng``
        picks the ways a roaming Sidhe takes."""
        self.world = world
        self.bus = bus
        self.rng = rng or random.Random(0)
        self.rules = settings.sidhe
        self.speed = settings.sidhe_speed
        self.router = RoadRouter(world.region_name)

    def update(self, dt: float) -> None:
        """Advance every Sidhe by ``dt`` seconds, then apply the thrust and
        touch rules. Run it before combat, while a thrust is still live."""
        hero_area = self.world.region_name(self.world.hero.pos)
        for c in self.world.creatures.values():
            if not c.hunts:
                continue
            c.daunted_for = max(0.0, c.daunted_for - dt)
            if not c.present or c.home != hero_area:
                c.warned = False        # the warning is reset on entering an area
                continue
            if self.world.hero.dead_for > 0 and not c.leading:
                self._roam(c, dt)
                continue
            target = Vec2.from_seq(c.leads["to"]) if c.leading else self.world.hero.pos
            self._walk(c, dt, target)
            if c.leading:
                self._lead(c, target)
                continue
            if self.world.hero.trap or self.world.hero.dead_for > 0:
                continue
            self._warn(c)
            if self._struck(c):
                c.daunted_for = self.rules.vanish_time
                self.world.hero.victories += 1
            elif self._touching(c):
                if self._charmed(c):
                    c.leading = True
                    self.bus.publish(Sound("warning"))
                    continue
                self.bus.publish(HeroCaught(c.id))
                return

    # ------------------------------------------------------------ rules
    def _speed(self, c: Creature) -> float:
        """The map may set a Sidhe's speed; otherwise half the hero's."""
        return self.speed if c.speed is None else c.speed

    def _warn(self, c: Creature) -> None:
        """Call out once when ``c`` comes within the warning distance."""
        rel = self.world.hero.pos - c.pos
        near = max(abs(rel.x), abs(rel.y)) < self.rules.warn_distance
        if near and not c.warned:
            self.bus.publish(Message(f"{c.name}!"))
            self.bus.publish(SidheWarning(c.id))
        c.warned = near

    def _struck(self, c: Creature) -> bool:
        """True if the hero's thrust lands on ``c`` this frame."""
        hero = self.world.hero
        if hero.thrust_t <= 0 or self.world.carried_power() < self.rules.thrust_power:
            return False
        v = hero.heading.vector
        rel = c.pos - hero.pos
        if abs(rel.x * v.y - rel.y * v.x) >= EPS:
            return False                        # not on the road he faces along
        ahead = hero.pos + v * self.rules.thrust_reach
        return c.pos.distance(ahead) < self.rules.thrust_window

    def _charmed(self, c: Creature) -> bool:
        """True if the hero carries what makes ``c`` lead instead of kill."""
        return bool(c.leads) and c.leads["charm"] in self.world.carried_tags()

    def _lead(self, c: Creature, target: Vec2) -> None:
        """Once it reaches the end of its walk it starts again (0x837F)."""
        if c.pos.distance(target) < EPS:
            c.leading = False
            c.pos = Vec2.from_seq(c.leads["restart"]).snapped()

    def _touching(self, c: Creature) -> bool:
        """True if ``c`` is close enough to kill the hero."""
        rel = c.pos - self.world.hero.pos
        return max(abs(rel.x), abs(rel.y)) < self.rules.touch_distance

    # ------------------------------------------------------------ walking
    def _walk(self, c: Creature, dt: float, target: Vec2) -> None:
        """Walk for ``dt`` seconds towards ``target`` (the hero, or the end
        of a lead), deciding at every node; stop on reaching it."""
        net = self.world.paths
        towards = self._straight(c, target)
        if towards is not None:
            c.heading = towards                 # on this road: straight at it
        elif c.pos in net.nodes or net.travel_limit(c.pos, c.heading) <= EPS:
            self._choose_way(c, target)
        distance = self._speed(c) * dt
        if c.leading:
            distance = min(distance, c.pos.distance(target))
        while distance > EPS:
            c.pos, moved = net.step(c.pos, c.heading, distance, stop_at_nodes=True)
            distance -= moved
            c.stride += moved / STEP
            if c.pos in net.nodes or moved <= EPS:
                self._choose_way(c, target)
                if moved <= EPS and net.travel_limit(c.pos, c.heading) <= EPS:
                    break

    def _roam(self, c: Creature, dt: float) -> None:
        """Walk on for ``dt`` seconds, taking a random way at each node."""
        net = self.world.paths
        if net.travel_limit(c.pos, c.heading) <= EPS:
            self._roam_way(c)
        distance = self._speed(c) * dt
        while distance > EPS:
            c.pos, moved = net.step(c.pos, c.heading, distance, stop_at_nodes=True)
            distance -= moved
            c.stride += moved / STEP
            if c.pos in net.nodes or moved <= EPS:
                self._roam_way(c)
                if moved <= EPS and net.travel_limit(c.pos, c.heading) <= EPS:
                    break

    def _roam_way(self, c: Creature) -> None:
        """A random way on from here within the Sidhe's area, not into a
        doorway and not back unless there is no other."""
        doors = {d.direction for d in self.world.door_at(c.pos)}
        ways = [d for d, m, _ in self.world.paths.exits_with_next_nodes(c.pos)
                if d not in doors and self.world.region_name(m) == c.home]
        onward = [d for d in ways if d != c.heading.opposite] or ways
        if onward:
            c.heading = self.rng.choice(sorted(onward))

    def _straight(self, c: Creature, target: Vec2) -> Facing | None:
        """The way to ``target`` if it lies on ``c``'s road with nothing
        but road between."""
        rel = target - c.pos
        dist = rel.length()
        if dist < EPS:
            return None
        if abs(rel.y) < EPS:
            d = Facing.EAST if rel.x > 0 else Facing.WEST
        elif abs(rel.x) < EPS:
            d = Facing.NORTH if rel.y > 0 else Facing.SOUTH
        else:
            return None
        return d if self.world.paths.travel_limit(c.pos, d) >= dist - EPS else None

    def _choose_way(self, c: Creature, target: Vec2) -> None:
        """Straight at ``target`` if it is on this road, else onto the
        shortest road route to it (never through a doorway). With no
        route (it is on a road piece it cannot reach), the original's own
        choice keeps it walking."""
        towards = self._straight(c, target)
        doors = {d.direction for d in self.world.door_at(c.pos)}
        if towards is None:
            towards = self.router.best_exit(self.world.paths, c.pos, target, c.home, avoid=doors)
        if towards is None:
            towards = self._target_side(c, target, doors)
        if towards is not None:
            c.heading = towards

    def _target_side(self, c: Creature, target: Vec2, doors: set[Facing]) -> Facing | None:
        """The original's choice (0x8456): a way towards the target's side
        if there is one, else on, else back; never into a doorway or out of
        the Sidhe's area."""
        net = self.world.paths
        rel = target - c.pos
        exits = [d for d, m, _ in net.exits_with_next_nodes(c.pos)
                 if d not in doors and self.world.region_name(m) == c.home]
        if not exits:
            return None
        return max(exits, key=lambda d: (d.vector.dot(rel) > EPS, d != c.heading.opposite,
                                         d.vector.dot(rel)))
