"""Minimal synchronous event bus and the events the game publishes.

Systems never call each other directly; they publish events and whoever
cares subscribes. Movement, combat, the Sidhe, puzzles and the status
panel stay decoupled, so a new system (sound, achievements, scripting)
can be added without touching the others. Handlers run immediately, in
the order they subscribed.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from typing import TypeVar

from .geometry import Vec2

E = TypeVar("E")
Handler = Callable[[E], None]


class EventBus:
    """Type-keyed publish/subscribe dispatcher."""

    def __init__(self) -> None:
        """Start with no subscribers."""
        self._handlers: dict[type, list[Callable]] = defaultdict(list)

    def subscribe(self, event_type: type[E], handler: Handler[E]) -> None:
        """Call ``handler(event)`` for every published ``event_type``."""
        self._handlers[event_type].append(handler)

    def publish(self, event: object) -> None:
        """Deliver ``event`` to its subscribers, synchronously."""
        for handler in list(self._handlers[type(event)]):
            handler(event)


# Event types: plain frozen dataclasses, cheap to create and easy to log.

@dataclass(frozen=True, slots=True)
class Message:
    """Text for the status panel ("information volunteered by creatures")."""

    text: str


@dataclass(frozen=True, slots=True)
class ItemPicked:
    """The hero put an item in his pockets."""

    item_id: str


@dataclass(frozen=True, slots=True)
class ItemDropped:
    """An item left the hero's pockets and now lies at ``pos``."""

    item_id: str
    pos: Vec2


@dataclass(frozen=True, slots=True)
class HeroStruck:
    """A creature landed a blow; ``shade_left`` is the hero's remaining shade."""

    by_creature: str
    shade_left: float


@dataclass(frozen=True, slots=True)
class SidheWarning:
    """A Sidhe came close: the original prints "sidhe!" and beeps."""

    by_creature: str


@dataclass(frozen=True, slots=True)
class HeroTrapped:
    """Something caught the hero (a face, the Olc weed, a cave wight).
    ``warded``: he carried its ward, so it only holds him a moment."""

    warded: bool = False


@dataclass(frozen=True, slots=True)
class Sound:
    """Play one of the original's beeps by name (see ``audio``)."""

    name: str


@dataclass(frozen=True, slots=True)
class AreaEntered:
    """The hero walked into another area (the location name is printed)."""

    name: str


@dataclass(frozen=True, slots=True)
class HeroCaught:
    """A creature reached the hero and kills him outright (the Sidhe's touch)."""

    by_creature: str


@dataclass(frozen=True, slots=True)
class HeroDissipated:
    """The hero's shade broke up; he reforms at the Gateway."""


@dataclass(frozen=True, slots=True)
class DoorEntered:
    """The hero went through a door."""

    door_id: str


@dataclass(frozen=True, slots=True)
class QuestCompleted:
    """A quest flag was won; ``rules.MAIN_QUEST`` ends the game."""

    quest_id: str
