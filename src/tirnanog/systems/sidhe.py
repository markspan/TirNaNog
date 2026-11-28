"""The original's Sidhe, rule for rule (code at 0x82F6..0x85E0).

Each area has at most one Sidhe (area record +11). It only acts while the
hero is in its area, and it never leaves that area:

* it walks the roads towards the hero at half his speed (0x8456), turning
  at junctions onto the shortest road route (the original walks to the
  next crossing on his side and decides again; the result is the same
  without its dead ends);
* within 20 map units on both axes it calls "sidhe!", once per approach
  (0x8399);
* while the hero thrusts carrying weapon power 2 or more, a Sidhe on his
  road within 3 units of the point 8 units ahead of him vanishes on the
  spot for 60 frames, then carries on from there (0x826E). There are no
  odds, and it cannot be killed;
* closer than 6 units on both axes, it kills the hero (0x83D8): he drops
  everything and starts again at the gateway. This publishes
  :class:`~tirnanog.events.HeroCaught`; the combat system does the rest.

The distances, times and power are parameters (:class:`~tirnanog.config.SidheRules`).
"""

from __future__ import annotations

from ..config import DEFAULT, Settings
from ..events import EventBus, HeroCaught, Message
from ..world.model import Creature, World
from ..world.paths import EPS
from ..world.routing import RoadRouter
from .ai import direction_to


class SidheSystem:
    """Moves the Sidhe and applies their warning, vanishing and killing."""

    def __init__(self, world: World, bus: EventBus, settings: Settings = DEFAULT) -> None:
        """Apply ``settings.sidhe`` to the Sidhe of ``world``."""
        self.world = world
        self.bus = bus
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
            self._warn(c)
            self._walk(c, dt)
            if self._struck(c):
                c.daunted_for = self.rules.vanish_time
                self.world.hero.victories += 1
            elif self._touching(c):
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

    def _touching(self, c: Creature) -> bool:
        """True if ``c`` is close enough to kill the hero."""
        rel = c.pos - self.world.hero.pos
        return max(abs(rel.x), abs(rel.y)) < self.rules.touch_distance

    # ------------------------------------------------------------ walking
    def _walk(self, c: Creature, dt: float) -> None:
        """Walk for ``dt`` seconds towards the hero, deciding at every node."""
        net = self.world.paths
        towards = direction_to(self.world, c, sight=float("inf"))
        if towards is not None:
            c.heading = towards                 # he is on this road: straight at him
        elif c.pos in net.nodes or net.travel_limit(c.pos, c.heading) <= EPS:
            self._choose_way(c)
        distance, before = self._speed(c) * dt, c.pos
        while distance > EPS:
            c.pos, moved = net.step(c.pos, c.heading, distance, stop_at_nodes=True)
            distance -= moved
            if c.pos in net.nodes or moved <= EPS:
                self._choose_way(c)
                if moved <= EPS and net.travel_limit(c.pos, c.heading) <= EPS:
                    break
        if c.pos != before:
            c.anim_t += dt

    def _choose_way(self, c: Creature) -> None:
        """Straight at the hero if he is on this road, else onto the
        shortest road route to him (never through a doorway)."""
        hero = self.world.hero.pos
        towards = direction_to(self.world, c, sight=float("inf"))
        if towards is None:
            doors = {d.direction for d in self.world.door_at(c.pos)}
            towards = self.router.best_exit(self.world.paths, c.pos, hero, c.home, avoid=doors)
        if towards is not None:
            c.heading = towards
