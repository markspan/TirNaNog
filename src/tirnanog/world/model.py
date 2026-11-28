"""World state: plain data objects with simple queries, no behaviour.

Behaviour lives in ``tirnanog.systems``. Keeping the state passive makes
saving, loading and testing simple: the whole game is this object graph.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import cached_property

from ..geometry import Facing, Vec2
from .paths import PathNetwork, Segment

DOOR_DEPTH = 0.6
"""Length of the stub road a door adds; walking to its end goes through."""

FULL_SHADE = 1.0
"""The hero's shade (life) when unharmed."""


@dataclass
class Item:
    """A portable object.

    It lies on the ground (``pos``), is held (``holder``: ``"hero"`` or a
    creature id), or neither: hidden until a rule reveals it or a creature
    gives it.

    ``attack`` and ``defence`` feed the rated combat with ordinary
    creatures: the selected item's attack drives a thrust, and everything
    carried adds defence ("combat depends on all carried objects", as the
    manual says). ``power`` is the original's weapon power (attribute bits
    0-1), summed over everything carried, which decides whether a thrust
    makes a Sidhe vanish.
    """

    id: str
    name: str
    pos: Vec2 | None = None
    holder: str | None = None
    attack: int = 0
    defence: int = 0
    power: int = 0
    tags: frozenset[str] = frozenset()
    sprite: str = "item"
    # Powers. ``protects`` entries are (creature tag, region name or None):
    # carrying the item makes creatures with that tag harmless, optionally
    # only inside one region. ``banishes`` removes creatures with the tag
    # from the hero's region. ``invisible`` hides the hero from creatures.
    protects: tuple[tuple[str, str | None], ...] = ()
    banishes: frozenset[str] = frozenset()
    invisible: bool = False
    description: str = ""


@dataclass
class Prop:
    """Static scenery for the perspective renderer (trees, stones, huts)."""

    kind: str
    pos: Vec2
    scale: float = 1.0


@dataclass(frozen=True)
class Region:
    """A named rectangle; the status panel shows the one the hero is in.

    ``style`` optionally describes the original backdrop: ``bg`` (0 open
    land, 1 interior, 2 cave) and the Spectrum attributes ``sky`` and
    ``ground`` that the stage renderer colours it with.
    """

    name: str
    x0: float
    y0: float
    x1: float
    y1: float
    style: dict | None = field(default=None, compare=False, hash=False)

    def contains(self, p: Vec2) -> bool:
        """True if ``p`` lies inside (edges included)."""
        return self.x0 <= p.x <= self.x1 and self.y0 <= p.y <= self.y1


@dataclass(frozen=True)
class SceneryDoor:
    """A door drawn in a scenery row (see :class:`Scenery`).

    Seen from ``facing`` it replaces row item ``item`` with ``bitmap``,
    stamped with the letter of the key object ``lock`` (a bitmap number,
    0 for none). From the side it shows at the row's end, but only when
    the hero's road passes ``at``. A ``hidden`` door is drawn only while
    the door ``door`` is visible.
    """

    item: int
    facing: Facing
    bitmap: int
    door: str = ""
    lock: int = 0
    hidden: bool = False
    at: Vec2 | None = None


@dataclass
class Scenery:
    """Original-style scenery beside the roads, drawn by the stage renderer.

    A *row* (``items`` set) is a square block centred on ``pos``, ``half``
    units either way, showing its bitmaps left to right along whichever
    road looks at it; ``doors`` replace items seen from one side. A
    *single* (``bitmap`` set) is one picture; ``flip`` mirrors it and
    ``action`` marks one the original draws through its action code
    (those are not drawn here).
    """

    area: str
    pos: Vec2
    half: float = 0.0
    items: tuple[int, ...] = ()
    doors: tuple[SceneryDoor, ...] = ()
    bitmap: int | None = None
    flip: bool = False
    action: bool = False


@dataclass(frozen=True)
class Anchor:
    """A named point; outside every region the nearest anchor names the area.

    This matches how the printed map labels areas: a name in the middle of
    a district rather than a hard rectangle.
    """

    name: str
    pos: Vec2
    radius: float = float("inf")


@dataclass
class Door:
    """A doorway branching off a road.

    The door is a short stub road in ``direction``. Rotating the camera so
    the stub runs left-right and walking to its end goes through, which is
    how the original works. A locked door has no stub until the hero
    arrives carrying ``key``.

    On the other side the hero keeps walking the same way on screen, as in
    the original (0x8B02): ``target_facing`` is the camera for a hero who
    walked in going right (turned round for left). Without it the camera
    is kept and the hero walks on along ``exit_heading`` (by default the
    door's own direction), for example down a cave corridor.
    """

    id: str
    pos: Vec2
    direction: Facing
    target: Vec2
    target_facing: Facing | None = None
    key: str | None = None
    locked: bool = False
    visible: bool = True
    symbol: str = ""            # glyph painted on the door (perspective renderer)
    exit_heading: Facing | None = None

    @property
    def end(self) -> Vec2:
        """The far end of the stub: arriving here goes through the door."""
        return self.pos + self.direction.vector * DOOR_DEPTH

    @property
    def stub(self) -> Segment:
        """The stub road from the doorway to :attr:`end`."""
        return Segment(self.pos, self.end)


@dataclass
class Creature:
    """An inhabitant. It cannot be killed, only daunted.

    ``wants`` and ``gives`` implement persuasion: drop the wanted item next
    to the creature and it hands over its gift and stops being hostile. A
    ``guard`` bars the road to heroes it is not neutralised against.

    A ``hunts`` creature is one of the original's Sidhe (see
    ``systems.sidhe``): it stays in its ``home`` region and, while the
    hero is there, walks the roads towards him. Its ``daunted_for`` then
    counts the time it stays vanished.

    ``speed`` and ``sight`` default to the game settings (Sidhe and
    ordinary creatures have their own).
    """

    id: str
    name: str
    pos: Vec2
    heading: Facing = Facing.EAST
    hostile: bool = True
    sight: float | None = None
    speed: float | None = None
    wants: str | None = None
    gives: str | None = None
    says: str = ""
    sprite: str = "sidhe"
    tags: frozenset[str] = frozenset()
    guard: bool = False
    rating: float = 1000.0      # strength in the rated combat (systems.combat)
    hunts: bool = False
    home: str = ""
    warned: bool = False        # the hero was warned of this approach
    daunted_for: float = 0.0
    cooldown: float = 0.0       # time until it may strike again
    anim_t: float = 0.0         # walking animation clock

    @property
    def present(self) -> bool:
        """False while a Sidhe has vanished after a thrust."""
        return not (self.hunts and self.daunted_for > 0)


@dataclass
class Rule:
    """A data-driven trigger: "when X happens here, given Y, do Z".

    ``on`` is ``"drop"`` or ``"pickup"``. The rule matches when ``item`` is
    the item involved and the event happens within ``radius`` of ``at``
    (a position) or of ``near`` (a creature id). ``requires_items`` must
    lie on the ground within ``radius`` too; ``requires_flags`` must be set.
    The effects run in the order of the fields below.
    """

    id: str
    on: str
    item: str
    at: Vec2 | None = None
    near: str | None = None
    radius: float = 1.0
    requires_items: tuple[str, ...] = ()
    requires_flags: tuple[str, ...] = ()
    consume: bool = False        # the triggering item is taken out of play
    reveal: tuple[str, ...] = () # hidden items appear at the trigger spot
    set_flags: tuple[str, ...] = ()
    pacify: bool = False         # the ``near`` creature stops being hostile
    message: str = ""
    win: bool = False            # completes the main quest
    once: bool = True


@dataclass
class Hero:
    """Cuchulainn's shade, the player."""

    pos: Vec2
    camera: Facing = Facing.NORTH          # the way the view looks
    heading: Facing = Facing.EAST          # the way he walks (camera.left or .right)
    pockets: list[str] = field(default_factory=list)
    selected: int = 0
    shade: float = FULL_SHADE
    autorun: bool = False
    walking: bool = False
    anim_t: float = 0.0                    # walking animation clock
    thrust_t: float = 0.0                  # >0 while a thrust animates
    rating: float = 1000.0                 # grows with victories (rated combat)
    victories: int = 0

    @property
    def screen_dir(self) -> int:
        """+1 if he faces screen-right under the current camera, else -1."""
        return 1 if self.heading == self.camera.right else -1

    def selected_item(self) -> str | None:
        """The id of the item in the selected pocket, if any."""
        if 0 <= self.selected < len(self.pockets):
            return self.pockets[self.selected]
        return None


@dataclass
class World:
    """The aggregate root: everything that exists in a game."""

    hero: Hero
    segments: list[Segment]
    regions: list[Region]
    props: list[Prop]
    items: dict[str, Item]
    creatures: dict[str, Creature]
    doors: dict[str, Door]
    gateway: Vec2               # where the hero starts and reforms
    gateway_facing: Facing
    altar: Vec2
    seal_tag: str = "seal"
    flags: set[str] = field(default_factory=set)
    rules: list[Rule] = field(default_factory=list)
    anchors: list[Anchor] = field(default_factory=list)
    banished: set[str] = field(default_factory=set)
    scenery: list[Scenery] = field(default_factory=list)

    @cached_property
    def paths(self) -> PathNetwork:
        """Roads plus the stubs of unlocked doors. Derived, so call
        :meth:`invalidate_paths` whenever a door's lock changes."""
        stubs = [d.stub for d in self.doors.values() if not d.locked]
        return PathNetwork([*self.segments, *stubs],
                           extra_nodes=[d.pos for d in self.doors.values()])

    def invalidate_paths(self) -> None:
        """Forget :attr:`paths`, so it is rebuilt on next use."""
        self.__dict__.pop("paths", None)

    def region_at(self, p: Vec2) -> Region | None:
        """The first region containing ``p``."""
        return next((r for r in self.regions if r.contains(p)), None)

    def region_name(self, p: Vec2) -> str:
        """The name of the area at ``p``: its region, else the nearest
        anchor within reach, else "The Wilds"."""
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
        """Items lying on the ground within ``radius`` of ``p``."""
        return [i for i in self.items.values()
                if i.pos is not None and i.pos.distance(p) <= radius]

    def creatures_near(self, p: Vec2, radius: float) -> list[Creature]:
        """Present creatures within ``radius`` of ``p``."""
        return [c for c in self.creatures.values()
                if c.present and c.pos.distance(p) <= radius]

    def carried(self) -> list[Item]:
        """The items in the hero's pockets, in pocket order."""
        return [self.items[i] for i in self.hero.pockets]

    def carried_power(self) -> int:
        """The original's weapon power of everything carried ($DFCF)."""
        return sum(i.power for i in self.carried())

    def hero_protected_from(self, creature: Creature) -> bool:
        """True if any carried item neutralises ``creature`` here."""
        region = self.region_name(self.hero.pos)
        for item in self.carried():
            for tag, where in item.protects:
                if tag in creature.tags and (where is None or where == region):
                    return True
        return False

    def hero_invisible(self) -> bool:
        """True if the hero carries something that makes him invisible."""
        return any(i.invisible for i in self.carried())

    def door_at(self, p: Vec2, eps: float = 1e-3) -> list[Door]:
        """Doors whose doorway is at ``p``."""
        return [d for d in self.doors.values() if d.pos.distance(p) < eps]
