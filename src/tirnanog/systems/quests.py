"""Event-driven quest logic: persuasion and the Seal of Calum.

Both rules react to :class:`ItemDropped`, so they need no hooks in the
movement or inventory code. Secondary quests can be added as further
subscribers in the same style.
"""

from __future__ import annotations

from .. import config
from ..events import EventBus, ItemDropped, Message, QuestCompleted
from ..world.model import World

SEAL_QUEST = "seal_of_calum"


class PersuasionSystem:
    """Give a creature what it wants (by dropping it nearby) for its gift."""

    def __init__(self, world: World, bus: EventBus) -> None:
        self.world = world
        self.bus = bus
        bus.subscribe(ItemDropped, self._on_drop)

    def _on_drop(self, ev: ItemDropped) -> None:
        for c in self.world.creatures_near(ev.pos, config.REACH * 1.5):
            if c.wants != ev.item_id:
                continue
            wanted = self.world.items[ev.item_id]
            wanted.pos, wanted.holder = None, c.id
            c.hostile = False
            c.wants = None
            if c.says:
                self.bus.publish(Message(f"{c.name}: {c.says}"))
            if c.gives:
                gift = self.world.items[c.gives]
                gift.holder, gift.pos = None, c.pos
                c.gives = None
                self.bus.publish(Message(f"THE {c.name} LEAVES THE {gift.name}"))
            return


class SealQuest:
    """All seal fragments placed on the altar completes the main quest."""

    def __init__(self, world: World, bus: EventBus) -> None:
        self.world = world
        self.bus = bus
        bus.subscribe(ItemDropped, self._on_drop)

    def fragments(self):
        return [i for i in self.world.items.values() if self.world.seal_tag in i.tags]

    def on_altar(self) -> int:
        altar = self.world.altar
        return sum(1 for i in self.fragments()
                   if i.pos is not None and i.pos.distance(altar) <= config.REACH)

    def _on_drop(self, ev: ItemDropped) -> None:
        if self.world.seal_tag not in self.world.items[ev.item_id].tags:
            return
        if ev.pos.distance(self.world.altar) > config.REACH:
            return
        placed, total = self.on_altar(), len(self.fragments())
        if placed == total and SEAL_QUEST not in self.world.flags:
            self.world.flags.add(SEAL_QUEST)
            self.bus.publish(QuestCompleted(SEAL_QUEST))
            self.bus.publish(Message("THE SEAL OF CALUM IS WHOLE AGAIN"))
        else:
            self.bus.publish(Message(f"THE ALTAR HOLDS {placed} OF {total} PIECES"))
