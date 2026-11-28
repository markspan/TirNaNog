"""Minimal synchronous event bus.

Systems never call each other directly; they publish events and whoever
cares subscribes. This keeps movement, combat, quests, HUD and audio
decoupled, so a new system (sound, achievements, scripting) can be bolted
on without touching existing code.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Callable, TypeVar

from .geometry import Vec2

E = TypeVar("E")
Handler = Callable[[E], None]


class EventBus:
    """Type-keyed publish/subscribe dispatcher."""

    def __init__(self) -> None:
        self._handlers: dict[type, list[Callable]] = defaultdict(list)

    def subscribe(self, event_type: type[E], handler: Handler[E]) -> None:
        self._handlers[event_type].append(handler)

    def publish(self, event: object) -> None:
        for handler in list(self._handlers[type(event)]):
            handler(event)


# Event types. Plain frozen dataclasses so they are cheap and loggable.

@dataclass(frozen=True, slots=True)
class Message:
    """Text for the status panel ("information volunteered by creatures")."""
    text: str


@dataclass(frozen=True, slots=True)
class ItemPicked:
    item_id: str


@dataclass(frozen=True, slots=True)
class ItemDropped:
    item_id: str
    pos: Vec2


@dataclass(frozen=True, slots=True)
class HeroStruck:
    by_creature: str
    shade_left: float


@dataclass(frozen=True, slots=True)
class HeroDissipated:
    """The hero's shade broke up; he reforms at the Gateway."""


@dataclass(frozen=True, slots=True)
class DoorEntered:
    door_id: str


@dataclass(frozen=True, slots=True)
class QuestCompleted:
    quest_id: str
