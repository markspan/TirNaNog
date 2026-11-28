"""Combat: thrusts, creature attacks and shade dissipation.

The manual leaves the exact rules for the player to discover; it only
states that effectiveness depends on all carried objects and the selected
weapon, that creatures cannot be killed (only daunted), and that a beaten
hero's shade reforms at the Gateway having dropped everything. This module
implements a simple contest that honours those constraints:

    P(hero daunts creature) = attack / (attack + creature.strength)
    P(creature hits hero)   = strength / (strength + defence)

where ``attack`` is the selected item's attack (bare hands count as 1) and
``defence`` is 1 + the sum of defence over all carried items.
"""

from __future__ import annotations

import random

from .. import config
from ..events import EventBus, HeroDissipated, HeroStruck, Message
from ..world.model import Creature, World
from .inventory import InventorySystem

HIT_DAMAGE = 0.25
THRUST_TIME = 0.3


class CombatSystem:
    def __init__(self, world: World, bus: EventBus, inventory: InventorySystem,
                 rng: random.Random) -> None:
        self.world = world
        self.bus = bus
        self.inventory = inventory
        self.rng = rng

    # ---------------------------------------------------------- stats
    def hero_attack(self) -> int:
        item_id = self.world.hero.selected_item()
        return max(1, self.world.items[item_id].attack) if item_id else 1

    def hero_defence(self) -> int:
        return 1 + sum(i.defence for i in self.world.carried())

    # ---------------------------------------------------------- hero acts
    def thrust(self) -> None:
        hero = self.world.hero
        if hero.thrust_t > 0:
            return
        hero.thrust_t = THRUST_TIME
        target = self._target_in_front()
        if target is None or not target.hostile:
            return
        attack = self.hero_attack()
        if self.rng.random() < attack / (attack + target.strength):
            target.daunted_for = config.DAUNT_TIME
            self.bus.publish(Message(f"THE {target.name} IS DAUNTED"))
        else:
            self.bus.publish(Message(f"THE {target.name} STANDS FIRM"))

    def _target_in_front(self) -> Creature | None:
        hero = self.world.hero
        v = hero.heading.vector
        best, best_d = None, config.REACH
        for c in self.world.creatures.values():
            rel = c.pos - hero.pos
            along = rel.dot(v)
            lateral = abs(rel.x * v.y - rel.y * v.x)
            if lateral < 0.3 and 0 <= along <= best_d:
                best, best_d = c, along
        return best

    # ---------------------------------------------------------- per frame
    def update(self, dt: float) -> None:
        hero = self.world.hero
        hero.thrust_t = max(0.0, hero.thrust_t - dt)

        defence = self.hero_defence()
        for c in self.world.creatures.values():
            c.cooldown = max(0.0, c.cooldown - dt)
            if (not c.hostile or c.daunted_for > 0 or c.cooldown > 0
                    or c.pos.distance(hero.pos) > config.REACH):
                continue
            c.cooldown = config.ATTACK_COOLDOWN
            if self.rng.random() < c.strength / (c.strength + defence):
                hero.shade -= HIT_DAMAGE
                self.bus.publish(HeroStruck(c.id, hero.shade))
                self.bus.publish(Message(f"THE {c.name} STRIKES YOU"))

        if hero.shade <= 0:
            self._dissipate()
        else:
            hero.shade = min(config.SHADE_MAX, hero.shade + config.SHADE_REGEN * dt)

    def _dissipate(self) -> None:
        hero = self.world.hero
        self.inventory.drop_all()
        hero.pos = self.world.gateway
        hero.camera = self.world.gateway_facing
        hero.heading = hero.camera.right
        hero.shade = config.SHADE_MAX
        hero.autorun = False
        self.bus.publish(HeroDissipated())
        self.bus.publish(Message("YOUR SHADE FADES... AND REFORMS AT THE GATEWAY"))
