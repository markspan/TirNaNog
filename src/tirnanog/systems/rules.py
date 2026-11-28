"""Generic puzzle engine driven by :class:`~tirnanog.world.model.Rule` data.

Every documented puzzle in Tir Na Nog reduces to "drop (or pick up) an
object at a place or in front of someone, possibly with other objects
present, and something happens". Examples, all expressed as map data:

* drop the Feather before the Badhba -> an Oak Leaf appears;
* drop the Spade nine paces north of the Stormbase cross -> Calum's Hammer;
* drop an ore before the Oracle -> she speaks a clue;
* drop Calum's Hammer on the four Seal parts -> victory.

Creature trades (``Creature.wants`` / ``gives``) are handled here too, as a
built-in rule, so simple exchanges need no explicit rule entry.
"""

from __future__ import annotations

from ..config import DEFAULT, Settings
from ..events import EventBus, ItemDropped, ItemPicked, Message, QuestCompleted
from ..geometry import Vec2
from ..world.model import Rule, World

MAIN_QUEST = "seal_of_calum"
"""Quest id whose completion wins the game."""


class RuleSystem:
    """Runs the world's rules whenever an item is dropped or picked up."""

    def __init__(self, world: World, bus: EventBus, settings: Settings = DEFAULT) -> None:
        """Subscribe to item drops and pick-ups on ``bus``."""
        self.world = world
        self.bus = bus
        self.trade_reach = settings.creatures.trade_reach
        bus.subscribe(ItemDropped, self._on_drop)
        bus.subscribe(ItemPicked, self._on_pickup)

    # ------------------------------------------------------------ dispatch
    def _on_drop(self, ev: ItemDropped) -> None:
        """A drop is first offered as a trade, then to the rules."""
        if self._trade(ev.item_id, ev.pos):
            return
        self._run("drop", ev.item_id, ev.pos)

    def _on_pickup(self, ev: ItemPicked) -> None:
        """Run the pick-up rules at the hero's position."""
        self._run("pickup", ev.item_id, self.world.hero.pos)

    def _run(self, on: str, item_id: str, pos: Vec2) -> None:
        """Apply the first matching ``on`` rule for ``item_id`` at ``pos``."""
        for rule in self.world.rules:
            if rule.on == on and rule.item == item_id and self._matches(rule, pos):
                self._apply(rule, pos)
                return

    # ------------------------------------------------------------ matching
    def _anchor(self, rule: Rule) -> Vec2 | None:
        """Where ``rule`` happens: its creature's position or its spot."""
        if rule.near is not None:
            c = self.world.creatures.get(rule.near)
            return c.pos if c else None
        return rule.at

    def _matches(self, rule: Rule, pos: Vec2) -> bool:
        """True if ``rule`` applies to an event at ``pos`` right now."""
        w = self.world
        if rule.once and f"rule:{rule.id}" in w.flags:
            return False
        if not all(f in w.flags for f in rule.requires_flags):
            return False
        anchor = self._anchor(rule)
        if anchor is not None and anchor.distance(pos) > rule.radius:
            return False
        for req in rule.requires_items:
            item = w.items[req]
            if item.pos is None or item.pos.distance(pos) > rule.radius:
                return False
        return True

    # ------------------------------------------------------------ effects
    def _apply(self, rule: Rule, pos: Vec2) -> None:
        """Carry out ``rule``'s effects, in their documented order."""
        w = self.world
        w.flags.add(f"rule:{rule.id}")
        if rule.consume:
            self._remove(rule.item)
        for rid in rule.reveal:
            item = w.items[rid]
            item.pos, item.holder = pos, None
        w.flags.update(rule.set_flags)
        if rule.pacify and rule.near in w.creatures:
            w.creatures[rule.near].hostile = False
        if rule.message:
            self.bus.publish(Message(rule.message))
        if rule.win:
            w.flags.add(MAIN_QUEST)
            self.bus.publish(QuestCompleted(MAIN_QUEST))

    def _remove(self, item_id: str) -> None:
        """Take an item out of play wherever it is."""
        item = self.world.items[item_id]
        if item_id in self.world.hero.pockets:
            self.world.hero.pockets.remove(item_id)
        item.pos, item.holder = None, None

    # ------------------------------------------------------------ trades
    def _trade(self, item_id: str, pos: Vec2) -> bool:
        """Creature.wants/gives exchange; returns True if one happened."""
        w = self.world
        for c in w.creatures_near(pos, self.trade_reach):
            if c.wants != item_id:
                continue
            item = w.items[item_id]
            item.pos, item.holder = None, c.id
            c.hostile, c.wants = False, None
            if c.says:
                self.bus.publish(Message(f"{c.name}: {c.says}"))
            if c.gives:
                gift = w.items[c.gives]
                gift.holder, gift.pos = None, c.pos
                c.gives = None
                self.bus.publish(Message(f"{c.name} GIVES THE {gift.name}"))
            return True
        return False
