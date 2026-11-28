"""Combat: thrusts, creature attacks, protections and shade dissipation.

Fixed constraints from the original manual: creatures cannot be killed,
only daunted; carried objects matter; a beaten hero's shade reforms at the
Gateway, dropping everything.

The odds come from a pluggable :class:`CombatModel`:

* :class:`ClassicModel` keeps odds fixed by equipment only. This is the
  closest reading of the original.
* :class:`RpgModel` (default) adds progression with an Elo-style rating.
  The hero's chance to daunt a foe is

      P = 1 / (1 + 10 ** ((R_foe - R_hero - 50 * attack) / 400))

  and every victory raises ``R_hero`` by ``K * (1 - P)``. A win therefore
  always raises the odds of the next win, and an upset over a strong foe
  raises them most. That is the Elo convention, chosen because it is
  well understood and self-balancing. Losses cost ``LOSS_FACTOR * K * P``,
  which is 0 by default so experience never decays (classic RPG XP).
"""

from __future__ import annotations

import random
from typing import Protocol

from .. import config
from ..events import EventBus, HeroDissipated, HeroStruck, Message
from ..world.model import Creature, World
from .inventory import InventorySystem

HIT_DAMAGE = 0.25
THRUST_TIME = 0.3
ATTACK_PTS = 50.0      # rating points per point of weapon attack
DEFENCE_PTS = 40.0     # rating points per point of carried defence


def elo_p(r_self: float, r_other: float) -> float:
    """Elo expected score of ``r_self`` against ``r_other``."""
    return 1.0 / (1.0 + 10 ** ((r_other - r_self) / 400.0))


class CombatModel(Protocol):
    def p_daunt(self, world: World, foe: Creature, attack: int) -> float: ...
    def p_hit(self, world: World, foe: Creature, defence: int) -> float: ...
    def on_win(self, world: World, p: float) -> None: ...
    def on_loss(self, world: World, p: float) -> None: ...


class ClassicModel:
    """Fixed odds; only equipment changes them."""

    def p_daunt(self, world: World, foe: Creature, attack: int) -> float:
        strength = foe.rating / 250.0
        return attack / (attack + strength)

    def p_hit(self, world: World, foe: Creature, defence: int) -> float:
        strength = foe.rating / 250.0
        return strength / (strength + 1 + defence)

    def on_win(self, world: World, p: float) -> None:
        world.hero.victories += 1

    def on_loss(self, world: World, p: float) -> None:
        pass


class RpgModel:
    """Elo-rated progression: winning raises the odds of winning again."""

    K = 32.0
    LOSS_FACTOR = 0.0
    MIN_RATING = 600.0

    def p_daunt(self, world: World, foe: Creature, attack: int) -> float:
        return elo_p(world.hero.rating + ATTACK_PTS * attack, foe.rating)

    def p_hit(self, world: World, foe: Creature, defence: int) -> float:
        return elo_p(foe.rating, world.hero.rating + DEFENCE_PTS * defence)

    def on_win(self, world: World, p: float) -> None:
        world.hero.rating += self.K * (1.0 - p)
        world.hero.victories += 1

    def on_loss(self, world: World, p: float) -> None:
        world.hero.rating = max(self.MIN_RATING,
                                world.hero.rating - self.LOSS_FACTOR * self.K * p)


class CombatSystem:
    def __init__(self, world: World, bus: EventBus, inventory: InventorySystem,
                 rng: random.Random, model: CombatModel | None = None) -> None:
        self.world = world
        self.bus = bus
        self.inventory = inventory
        self.rng = rng
        self.model: CombatModel = model or RpgModel()

    # ---------------------------------------------------------- stats
    def hero_attack(self) -> int:
        item_id = self.world.hero.selected_item()
        return max(1, self.world.items[item_id].attack) if item_id else 1

    def hero_defence(self) -> int:
        return sum(i.defence for i in self.world.carried())

    # ---------------------------------------------------------- hero acts
    def thrust(self) -> None:
        hero = self.world.hero
        if hero.thrust_t > 0:
            return
        hero.thrust_t = THRUST_TIME
        foe = self._target_in_front()
        if foe is None or not foe.hostile or foe.daunted_for > 0:
            return
        p = self.model.p_daunt(self.world, foe, self.hero_attack())
        if self.rng.random() < p:
            foe.daunted_for = config.DAUNT_TIME
            self.model.on_win(self.world, p)
            self.bus.publish(Message(f"THE {foe.name} IS DAUNTED"))
        else:
            self.model.on_loss(self.world, p)
            self.bus.publish(Message(f"THE {foe.name} STANDS FIRM"))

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
        self._banish()

        defence = self.hero_defence()
        for c in self.world.creatures.values():
            c.cooldown = max(0.0, c.cooldown - dt)
            if (not c.hostile or c.daunted_for > 0 or c.cooldown > 0
                    or c.pos.distance(hero.pos) > config.REACH
                    or self.world.hero_protected_from(c)):
                continue
            c.cooldown = config.ATTACK_COOLDOWN
            p = self.model.p_hit(self.world, c, defence)
            if self.rng.random() < p:
                hero.shade -= HIT_DAMAGE
                self.model.on_loss(self.world, 1.0 - p)
                self.bus.publish(HeroStruck(c.id, hero.shade))
                self.bus.publish(Message(f"THE {c.name} STRIKES YOU"))

        if hero.shade <= 0:
            self._dissipate()
        else:
            hero.shade = min(config.SHADE_MAX, hero.shade + config.SHADE_REGEN * dt)

    def _banish(self) -> None:
        """Carried banishing stones clear matching creatures from the region."""
        tags = {t for i in self.world.carried() for t in i.banishes}
        if not tags:
            return
        region = self.world.region_name(self.world.hero.pos)
        for cid, c in list(self.world.creatures.items()):
            if c.tags & tags and self.world.region_name(c.pos) == region:
                del self.world.creatures[cid]
                self.world.banished.add(cid)
                self.bus.publish(Message(f"THE {c.name} IS BANISHED"))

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
