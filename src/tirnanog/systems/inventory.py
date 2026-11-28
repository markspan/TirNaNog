"""Pockets: pick up, drop and select (four of them, as in the original)."""

from __future__ import annotations

from ..config import DEFAULT, Settings
from ..events import EventBus, ItemDropped, ItemPicked, Message
from ..world.model import World


class InventorySystem:
    """Moves items between the ground and the hero's pockets."""

    def __init__(self, world: World, bus: EventBus, settings: Settings = DEFAULT) -> None:
        """Use the hero's reach and pocket count from ``settings``."""
        self.world = world
        self.bus = bus
        self.rules = settings.hero

    def select(self, slot: int) -> None:
        """Make pocket ``slot`` (0-based) the selected one, if it holds something."""
        hero = self.world.hero
        if slot < len(hero.pockets):
            hero.selected = slot

    def pick_up(self) -> None:
        """Take the nearest item within reach, if there is room."""
        hero = self.world.hero
        if len(hero.pockets) >= self.rules.pockets:
            self.bus.publish(Message("YOUR POCKETS ARE FULL"))
            return
        nearby = self.world.items_near(hero.pos, self.rules.reach)
        if not nearby:
            self.bus.publish(Message("THERE IS NOTHING HERE"))
            return
        item = min(nearby, key=lambda i: i.pos.distance(hero.pos))
        item.pos = None
        item.holder = "hero"
        hero.pockets.append(item.id)
        hero.selected = len(hero.pockets) - 1
        self.bus.publish(ItemPicked(item.id))
        self.bus.publish(Message(f"YOU TAKE THE {item.name}"))

    def drop(self) -> None:
        """Drop the selected item where the hero stands."""
        hero = self.world.hero
        item_id = hero.selected_item()
        if item_id is None:
            return
        self.drop_item(item_id)

    def drop_item(self, item_id: str) -> None:
        """Drop ``item_id`` from the pockets where the hero stands."""
        hero = self.world.hero
        item = self.world.items[item_id]
        hero.pockets.remove(item_id)
        hero.selected = max(0, min(hero.selected, len(hero.pockets) - 1))
        item.holder = None
        item.pos = hero.pos
        self.bus.publish(ItemDropped(item_id, hero.pos))

    def drop_all(self) -> None:
        """Empty every pocket where the hero stands."""
        for item_id in list(self.world.hero.pockets):
            self.drop_item(item_id)
