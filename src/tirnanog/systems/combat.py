"""Combat with ordinary creatures, banishing, and the hero's death.

From the original manual: creatures cannot be killed, only daunted;
carried objects matter; a beaten hero's shade reforms at the Gateway,
dropping everything. (The original's Sidhe follow their own fixed rules
in :mod:`tirnanog.systems.sidhe`; this module only carries out the death
they cause.)

The odds of a fight come from a pluggable :class:`CombatModel`:

* :class:`ClassicModel` keeps odds fixed by equipment only.
* :class:`RpgModel` (default) adds progression with an Elo-style rating.
  The hero's chance to daunt a foe is

      P = 1 / (1 + 10 ** ((R_foe - R_hero - attack_points * attack) / 400))

  and every victory raises ``R_hero`` by ``k * (1 - P)``. A win therefore
  always raises the odds of the next win, and an upset over a strong foe
  raises them most. Losses cost ``loss_factor * k * P``, 0 by default, so
  experience never decays (classic RPG experience).
"""

from __future__ import annotations

import random
from typing import Protocol

from ..config import DEFAULT, EloRules, Settings
from ..events import EventBus, HeroCaught, HeroDissipated, HeroStruck, Message, Sound
from ..world.model import FULL_SHADE, Creature, World
from .inventory import InventorySystem


def elo_p(r_self: float, r_other: float) -> float:
    """Elo expected score of rating ``r_self`` against ``r_other``."""
    return 1.0 / (1.0 + 10 ** ((r_other - r_self) / 400.0))


class CombatModel(Protocol):
    """Decides the odds of a fight and what winning or losing does."""

    def p_daunt(self, world: World, foe: Creature, attack: int) -> float:
        """Chance that a thrust with ``attack`` daunts ``foe``."""
        ...

    def p_hit(self, world: World, foe: Creature, defence: int) -> float:
        """Chance that ``foe`` lands a blow on a hero with ``defence``."""
        ...

    def on_win(self, world: World, p: float) -> None:
        """The hero daunted a foe he had chance ``p`` against."""
        ...

    def on_loss(self, world: World, p: float) -> None:
        """The hero lost an exchange he had chance ``p`` of winning."""
        ...


class ClassicModel:
    """Fixed odds; only equipment changes them."""

    def __init__(self, rules: EloRules = DEFAULT.elo) -> None:
        """Use the strength scale of ``rules``."""
        self.rules = rules

    def _strength(self, foe: Creature) -> float:
        """``foe``'s rating as a strength on the scale of item attack."""
        return foe.rating / self.rules.classic_strength

    def p_daunt(self, world: World, foe: Creature, attack: int) -> float:
        """Attack against strength."""
        return attack / (attack + self._strength(foe))

    def p_hit(self, world: World, foe: Creature, defence: int) -> float:
        """Strength against one plus defence."""
        s = self._strength(foe)
        return s / (s + 1 + defence)

    def on_win(self, world: World, p: float) -> None:
        """Count the victory; nothing else changes."""
        world.hero.victories += 1

    def on_loss(self, world: World, p: float) -> None:
        """Losing changes nothing."""


class RpgModel:
    """Elo-rated progression: winning raises the odds of winning again."""

    def __init__(self, rules: EloRules = DEFAULT.elo) -> None:
        """Use the rating rules ``rules``."""
        self.rules = rules

    def p_daunt(self, world: World, foe: Creature, attack: int) -> float:
        """The hero's rating, boosted by his weapon, against the foe's."""
        return elo_p(world.hero.rating + self.rules.attack_points * attack, foe.rating)

    def p_hit(self, world: World, foe: Creature, defence: int) -> float:
        """The foe's rating against the hero's, boosted by his defence."""
        return elo_p(foe.rating, world.hero.rating + self.rules.defence_points * defence)

    def on_win(self, world: World, p: float) -> None:
        """Gain ``k * (1 - p)`` rating and count the victory."""
        world.hero.rating += self.rules.k * (1.0 - p)
        world.hero.victories += 1

    def on_loss(self, world: World, p: float) -> None:
        """Lose ``loss_factor * k * p`` rating, never below the minimum."""
        r = self.rules
        world.hero.rating = max(r.min_rating, world.hero.rating - r.loss_factor * r.k * p)


#: Combat models by the name the command line uses.
MODELS: dict[str, type] = {"rpg": RpgModel, "classic": ClassicModel}


class CombatSystem:
    """Thrusts, blows, banishing and the hero's death."""

    def __init__(self, world: World, bus: EventBus, inventory: InventorySystem,
                 rng: random.Random, model: CombatModel | None = None,
                 settings: Settings = DEFAULT) -> None:
        """Fight with ``model`` (default: rated), dropping items through ``inventory``."""
        self.world = world
        self.bus = bus
        self.inventory = inventory
        self.rng = rng
        self.model: CombatModel = model or RpgModel(settings.elo)
        self.hero_rules = settings.hero
        self.creature_rules = settings.creatures
        self.respawn_time = settings.respawn_time
        bus.subscribe(HeroCaught, lambda _: self.dissipate())

    # ---------------------------------------------------------- stats
    def hero_attack(self) -> int:
        """Attack of the selected item (at least 1: bare hands)."""
        item_id = self.world.hero.selected_item()
        return max(1, self.world.items[item_id].attack) if item_id else 1

    def hero_defence(self) -> int:
        """Defence of everything carried."""
        return sum(i.defence for i in self.world.carried())

    # ---------------------------------------------------------- hero acts
    def thrust(self) -> None:
        """Start a thrust; an ordinary hostile creature in front may be daunted.

        (A Sidhe is judged by :mod:`tirnanog.systems.sidhe` for as long as
        the thrust lasts.)
        """
        hero = self.world.hero
        if hero.thrust_t > 0 or hero.busy:
            return
        hero.thrust_t = self.hero_rules.thrust_time
        foe = self._target_in_front()
        if foe is None or not foe.hostile or foe.daunted_for > 0:
            return
        p = self.model.p_daunt(self.world, foe, self.hero_attack())
        if self.rng.random() < p:
            foe.daunted_for = self.creature_rules.daunt_time
            self.model.on_win(self.world, p)
            self.bus.publish(Message(f"THE {foe.name} IS DAUNTED"))
        else:
            self.model.on_loss(self.world, p)
            self.bus.publish(Message(f"THE {foe.name} STANDS FIRM"))

    def _target_in_front(self) -> Creature | None:
        """The nearest ordinary creature within reach straight ahead."""
        hero = self.world.hero
        v = hero.heading.vector
        best, best_d = None, self.hero_rules.reach
        for c in self.world.creatures.values():
            if not c.present or c.hunts:
                continue
            rel = c.pos - hero.pos
            along = rel.dot(v)
            lateral = abs(rel.x * v.y - rel.y * v.x)
            if lateral < 0.3 and 0 <= along <= best_d:
                best, best_d = c, along
        return best

    # ---------------------------------------------------------- per frame
    def update(self, dt: float) -> None:
        """Banish, let ordinary creatures strike, and regain shade."""
        hero = self.world.hero
        if hero.dead_for > 0:
            hero.dead_for -= dt
            if hero.dead_for <= 0:
                self._reform()
            return
        hero.thrust_t = max(0.0, hero.thrust_t - dt)
        self._banish()
        for c in self.world.creatures.values():
            c.cooldown = max(0.0, c.cooldown - dt)
            if self._can_strike(c):
                self._strike(c)
        if hero.shade <= 0:
            self.dissipate()
        else:
            hero.shade = min(FULL_SHADE, hero.shade + self.hero_rules.shade_regen * dt)

    def _can_strike(self, c: Creature) -> bool:
        """True if ordinary creature ``c`` may strike the hero now."""
        return (not c.hunts and c.hostile and c.daunted_for <= 0 and c.cooldown <= 0
                and c.pos.distance(self.world.hero.pos) <= self.hero_rules.reach
                and not self.world.hero_protected_from(c))

    def _strike(self, c: Creature) -> None:
        """``c`` swings at the hero; the model decides whether it lands."""
        hero = self.world.hero
        c.cooldown = self.creature_rules.attack_cooldown
        p = self.model.p_hit(self.world, c, self.hero_defence())
        if self.rng.random() < p:
            hero.shade -= self.creature_rules.hit_damage
            self.model.on_loss(self.world, 1.0 - p)
            self.bus.publish(HeroStruck(c.id, hero.shade))
            self.bus.publish(Message(f"THE {c.name} STRIKES YOU"))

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

    def dissipate(self) -> None:
        """The hero dies: he drops everything where he falls, lies there
        for ``respawn_time`` (the original's 60 loops, 0x690E) and then
        reforms at the gateway."""
        hero = self.world.hero
        if hero.dead_for > 0:
            return
        self.inventory.drop_all()
        hero.dead_for = self.respawn_time
        hero.trap, hero.autorun, hero.walking, hero.thrust_t = 0, False, False, 0.0
        self.bus.publish(Sound("death"))
        self.bus.publish(HeroDissipated())
        self.bus.publish(Message("YOUR SHADE FADES... AND REFORMS AT THE GATEWAY"))
        if self.respawn_time <= 0:
            self._reform()

    def _reform(self) -> None:
        """Back at the gateway, whole again (HeroInit, 0x60AC)."""
        hero = self.world.hero
        hero.dead_for = 0.0
        hero.pos = self.world.gateway
        hero.camera = self.world.gateway_facing
        hero.heading = hero.camera.right
        hero.shade = FULL_SHADE
