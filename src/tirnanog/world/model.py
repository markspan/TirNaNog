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
    """A portable object: on the ground (``pos``), held (``holder``), or
    neither, meaning hidden until a rule reveals it or a creature gives it.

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
    # Powers. ``protects`` entries are (creature_tag, region_name or None):
    # carrying the item makes creatures with that tag harmless (optionally
    # only inside one region). ``banishes`` removes creatures with the tag
    # from the hero's region. ``invisible`` hides the hero from all AI.
    protects: tuple[tuple[str, str | None], ...] = ()
    banishes: frozenset[str] = frozenset()
    invisible: bool = False
    description: str = ""


@dataclass
class Prop:
    """Static scenery (trees, stones, huts). Purely visual."""

    kind: str
    pos: Vec2
    scale: float = 1.0


@dataclass(frozen=True)
class Region:
    """Named rectangle; the status panel shows the one the hero is in.

    ``style`` optionally describes the original backdrop: ``bg`` (0 open
    land, 1 interior, 2 cave) and the Spectrum attributes ``sky`` and
    ``ground`` used by the stage renderer.
    """

    name: str
    x0: float
    y0: float
    x1: float
    y1: float
    style: dict | None = field(default=None, compare=False, hash=False)

    def contains(self, p: Vec2) -> bool:
        return self.x0 <= p.x <= self.x1 and self.y0 <= p.y <= self.y1


@dataclass
class Scenery:
    """Original-style scenery beside the roads (drawn by the stage renderer).

    A *row* (``items`` set) is a square block centred on ``pos``, ``half``
    units either way, showing its bitmaps left to right along whichever
    road looks at it; ``doors`` replace item slots seen from one side.
    A single ``bitmap`` is one picture (``flip`` mirrors it).
    """

    area: str
    pos: Vec2
    half: float = 0.0
    items: tuple[int, ...] = ()
    doors: tuple[dict, ...] = ()
    bitmap: int | None = None
    flip: bool = False
    action: bool = False


@dataclass(frozen=True)
class Anchor:
    """Named point; outside every Region the nearest anchor names the area.

    This matches how the printed map labels areas: a name drawn in the
    middle of a district rather than a hard rectangle.
    """

    name: str
    pos: Vec2
    radius: float = float("inf")


@dataclass
class Door:
    """A doorway branching off a path.

    The door is modelled as a short stub path in ``direction``. Rotating the
    camera so the stub runs left/right and walking to its end enters the
    door, which is how the original works. A locked door has no stub until
    the hero arrives carrying ``key``.

    On the other side the hero keeps walking the same way on screen, as in
    the original (0x8B02): ``target_facing`` is the camera for a hero who
    walked in going right (turned round for left). Without it the camera is
    kept and the hero walks on along ``exit_heading`` (default: the door's
    own direction), for example down a cave corridor.
    """

    id: str
    pos: Vec2
    direction: Facing
    target: Vec2
    target_facing: Facing | None = None   # camera on arrival when walking right
    key: str | None = None
    locked: bool = False
    visible: bool = True
    symbol: str = ""            # glyph painted on the door (B, X, *, ...)
    exit_heading: Facing | None = None    # without target_facing: walk on this way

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
    sight: float = 5.0
    speed: float = config.CREATURE_SPEED
    wants: str | None = None
    gives: str | None = None
    says: str = ""
    sprite: str = "sidhe"
    tags: frozenset[str] = frozenset()
    guard: bool = False         # blocks the path for unprotected heroes
    rating: float = 1000.0      # combat rating (see systems.combat)
    daunted_for: float = 0.0
    cooldown: float = 0.0
    anim_t: float = 0.0


@dataclass
class Rule:
    """Data-driven trigger: "when X happens here, given Y, do Z".

    ``on`` is ``"drop"`` or ``"pickup"``. The rule matches when ``item`` is
    the item involved and the event happens within ``radius`` of ``at``
    (a position) or of ``near`` (a creature id). ``requires_items`` must
    lie on the ground within ``radius`` too; ``requires_flags`` must be set.
    Effects run in the order listed on the fields below.
    """

    id: str
    on: str
    item: str
    at: Vec2 | None = None
    near: str | None = None
    radius: float = 1.0
    requires_items: tuple[str, ...] = ()
    requires_flags: tuple[str, ...] = ()
    consume: bool = False        # the triggering item vanishes / is taken
    reveal: tuple[str, ...] = () # hidden items appear at the trigger spot
    set_flags: tuple[str, ...] = ()
    pacify: bool = False         # ``near`` creature stops being hostile
    message: str = ""
    win: bool = False
    once: bool = True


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
    rating: float = 1000.0                 # grows with victories (RPG model)
    victories: int = 0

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
    rules: list["Rule"] = field(default_factory=list)
    anchors: list[Anchor] = field(default_factory=list)
    banished: set[str] = field(default_factory=set)
    scenery: list[Scenery] = field(default_factory=list)

    # Path network is derived; invalidate whenever doors change.
    @cached_property
    def paths(self) -> PathNetwork:
        stubs = [d.stub for d in self.doors.values() if not d.locked]
        return PathNetwork([*self.segments, *stubs],
                           extra_nodes=[d.pos for d in self.doors.values()])

    def invalidate_paths(self) -> None:
        self.__dict__.pop("paths", None)

    def region_at(self, p: Vec2) -> Region | None:
        return next((r for r in self.regions if r.contains(p)), None)

    def region_name(self, p: Vec2) -> str:
        for r in self.regions:
            if r.contains(p):
                return r.name
        best, best_d = None, float("inf")
        for a in self.anchors:
            d = a.pos.distance(p)
            if d <= a.radius and d < best_d:
                best, best_d = a.name, d
        return best or "The Wilds"

    def items_near(self, p: Vec2, radius: float) -> list[Item]:
        return [i for i in self.items.values()
                if i.pos is not None and i.pos.distance(p) <= radius]

    def creatures_near(self, p: Vec2, radius: float) -> list[Creature]:
        return [c for c in self.creatures.values() if c.pos.distance(p) <= radius]

    def carried(self) -> list[Item]:
        return [self.items[i] for i in self.hero.pockets]

    def hero_protected_from(self, creature: Creature) -> bool:
        """True if any carried item neutralises this creature here."""
        region = self.region_name(self.hero.pos)
        for item in self.carried():
            for tag, where in item.protects:
                if tag in creature.tags and (where is None or where == region):
                    return True
        return False

    def hero_invisible(self) -> bool:
        return any(i.invisible for i in self.carried())

    def door_at(self, p: Vec2, eps: float = 1e-3) -> list[Door]:
        return [d for d in self.doors.values() if d.pos.distance(p) < eps]
