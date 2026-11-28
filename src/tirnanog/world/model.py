"""World state: plain data objects, no behaviour beyond simple queries.

Behaviour lives in ``tirnanog.systems``. Keeping state passive makes saving,
loading and testing trivial: the whole game is this object graph.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import cached_property

from .. import config
from ..geometry import Facing, Vec2
from .paths import PathNetwork, Segment


@dataclass
class Item:
    """A portable object. Exactly one of ``pos`` / ``holder`` is set.

    ``attack`` and ``defence`` feed the combat model: the selected item's
    attack drives a thrust, and every carried item contributes defence,
    mirroring "combat depends on all carried objects" from the manual.
    """

    id: str
    name: str
    pos: Vec2 | None = None
    holder: str | None = None
    attack: int = 0
    defence: int = 0
    tags: frozenset[str] = frozenset()
    sprite: str = "item"


@dataclass
class Prop:
    """Static scenery (trees, stones, huts). Purely visual."""

    kind: str
    pos: Vec2
    scale: float = 1.0


@dataclass(frozen=True)
class Region:
    """Named rectangle; the status panel shows the one the hero is in."""

    name: str
    x0: float
    y0: float
    x1: float
    y1: float

    def contains(self, p: Vec2) -> bool:
        return self.x0 <= p.x <= self.x1 and self.y0 <= p.y <= self.y1


@dataclass
class Door:
    """A doorway branching off a path.

    The door is modelled as a short stub path in ``direction``. Rotating the
    camera so the stub runs left/right and walking to its end enters the
    door, which is how the original works. A locked door has no stub until
    the hero arrives carrying ``key``.
    """

    id: str
    pos: Vec2
    direction: Facing
    target: Vec2
    target_facing: Facing
    key: str | None = None
    locked: bool = False
    visible: bool = True

    @property
    def end(self) -> Vec2:
        return self.pos + self.direction.vector * config.DOOR_DEPTH

    @property
    def stub(self) -> Segment:
        return Segment(self.pos, self.end)


@dataclass
class Creature:
    """A wandering inhabitant. Cannot be killed, only daunted.

    ``wants``/``gives`` implement persuasion: drop the wanted item next to
    the creature and it hands over its gift and stops being hostile.
    """

    id: str
    name: str
    pos: Vec2
    heading: Facing = Facing.EAST
    hostile: bool = True
    strength: int = 2
    sight: float = 5.0
    speed: float = config.CREATURE_SPEED
    wants: str | None = None
    gives: str | None = None
    says: str = ""
    sprite: str = "sidhe"
    daunted_for: float = 0.0
    cooldown: float = 0.0
    anim_t: float = 0.0


@dataclass
class Hero:
    """Cuchulainn's shade."""

    pos: Vec2
    camera: Facing = Facing.NORTH
    heading: Facing = Facing.EAST          # world direction he is walking
    pockets: list[str] = field(default_factory=list)
    selected: int = 0
    shade: float = config.SHADE_MAX
    autorun: bool = False
    walking: bool = False
    anim_t: float = 0.0
    thrust_t: float = 0.0                  # >0 while a thrust animates

    @property
    def screen_dir(self) -> int:
        """+1 if he faces screen-right under the current camera, else -1."""
        return 1 if self.heading == self.camera.right else -1

    def selected_item(self) -> str | None:
        if 0 <= self.selected < len(self.pockets):
            return self.pockets[self.selected]
        return None


@dataclass
class World:
    """Aggregate root holding everything that changes during play."""

    hero: Hero
    segments: list[Segment]
    regions: list[Region]
    props: list[Prop]
    items: dict[str, Item]
    creatures: dict[str, Creature]
    doors: dict[str, Door]
    gateway: Vec2
    gateway_facing: Facing
    altar: Vec2
    seal_tag: str = "seal"
    flags: set[str] = field(default_factory=set)

    # Path network is derived; invalidate whenever doors change.
    @cached_property
    def paths(self) -> PathNetwork:
        stubs = [d.stub for d in self.doors.values() if not d.locked]
        return PathNetwork([*self.segments, *stubs])

    def invalidate_paths(self) -> None:
        self.__dict__.pop("paths", None)

    def region_name(self, p: Vec2) -> str:
        for r in self.regions:
            if r.contains(p):
                return r.name
        return "The Wilds"

    def items_near(self, p: Vec2, radius: float) -> list[Item]:
        return [i for i in self.items.values()
                if i.pos is not None and i.pos.distance(p) <= radius]

    def creatures_near(self, p: Vec2, radius: float) -> list[Creature]:
        return [c for c in self.creatures.values() if c.pos.distance(p) <= radius]

    def carried(self) -> list[Item]:
        return [self.items[i] for i in self.hero.pockets]

    def door_at(self, p: Vec2, eps: float = 1e-3) -> list[Door]:
        return [d for d in self.doors.values() if d.pos.distance(p) < eps]
