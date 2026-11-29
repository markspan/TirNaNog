"""Pockets: pick up, drop and select (four of them, as in the original).

Besides moving items, this is where the original's object code has its
side effects:

* picking up a second half of the torc makes the whole torc (0x7E28);
* picking up an object with a message shows the message (0x7D10; oracle
  objects keep theirs for the oracle);
* dropping an oracle object in the oracle's area makes it speak its
  message and vanish (0x7EC0);
* while an action waits for a drop (``World.wanted``, the original's
  $E007): dropping the wanted object hands over the action's gift in its
  place (the object is used up), and any other drop is noted for the
  action to judge (0x7ECD).
"""

from __future__ import annotations

from ..config import DEFAULT, Settings
from ..events import EventBus, ItemDropped, ItemPicked, Message
from ..world.model import WANT_ANY, Item, World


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

    # ------------------------------------------------------------ picking up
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
        item = self._combine(item)
        item.holder = "hero"
        hero.pockets.append(item.id)
        hero.selected = len(hero.pockets) - 1
        self.bus.publish(ItemPicked(item.id))
        self.bus.publish(Message(f"YOU TAKE THE {item.name}"))
        if item.description and "oracle" not in item.tags:
            self.bus.publish(Message(item.description))

    def _combine(self, item: Item) -> Item:
        """A second half of the torc: both halves become the torc."""
        combine = self.world.combine
        if combine is None or item.gfx != combine[0]:
            return item
        hero = self.world.hero
        other = next((self.world.items[i] for i in hero.pockets
                      if self.world.items[i].gfx == combine[0]), None)
        if other is None:
            return item
        hero.pockets.remove(other.id)
        other.holder = item.holder = None
        return self.world.items[combine[1]]

    # ------------------------------------------------------------ dropping
    def drop(self) -> None:
        """Drop the selected item where the hero stands."""
        item_id = self.world.hero.selected_item()
        if item_id is not None:
            self.drop_item(item_id)

    def drop_item(self, item_id: str) -> None:
        """Drop ``item_id`` from the pockets where the hero stands."""
        w, hero = self.world, self.world.hero
        item = w.items[item_id]
        hero.pockets.remove(item_id)
        hero.selected = max(0, min(hero.selected, len(hero.pockets) - 1))
        item.holder = None
        w.last_dropped = item_id
        if "oracle" in item.tags and w.region_name(hero.pos) == w.oracle_area:
            if item.description:                    # the oracle takes it and speaks
                self.bus.publish(Message(item.description))
            self.bus.publish(ItemDropped(item_id, hero.pos))
            return
        placed = self._exchange(item)
        placed.pos = hero.pos
        self.bus.publish(ItemDropped(item_id, hero.pos))

    def _exchange(self, item: Item) -> Item:
        """What lands on the ground: the action's gift instead of the
        object it waited for (which is used up), else the item itself."""
        w = self.world
        if not w.wanted:
            return item
        if w.wanted != WANT_ANY and item.gfx == w.wanted:
            w.wanted, w.wanted_matched = 0, True
            gift = w.items.get(w.wanted_gift or "")
            if gift is not None:
                return gift
            return item
        w.dropped_other = True
        return item

    def drop_all(self) -> None:
        """Empty every pocket where the hero stands."""
        for item_id in list(self.world.hero.pockets):
            self.drop_item(item_id)
