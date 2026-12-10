"""World state: plain data objects with simple queries, no behaviour.

Behaviour lives in ``tirnanog.systems``. Keeping the state passive makes
saving, loading and testing simple: the whole game is this object graph.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import cached_property

from ..geometry import STEP, Facing, Vec2
from .paths import PathNetwork, Segment, with_overhang

DOOR_DEPTH = 7 / 8
"""Length of the stub road a door adds: room for the at most 7 steps (half
a stride) the hero walks on once he has found the door
(see :mod:`tirnanog.systems.movement`)."""

FULL_SHADE = 1.0
"""The hero's shade (life) when unharmed."""

#: ``World.wanted`` value meaning "tell me of any drop" (the Altar, the tablet).
WANT_ANY = 1

WARDED, WARD_END = 0x0A, 0x11
"""``Hero.trap`` runs from WARDED to WARD_END when the hero carried the
ward of what caught him: a moment without turning, nothing worse."""

TRAPPED = 0x14
"""``Hero.trap`` from this value up: caught (by a face, the Olc weed or a
cave wight), as the original's $E003."""

TRAP_DROP = 0x18
"""At this ``Hero.trap`` the caught hero drops his object; until then he
may still walk on the way he was going (0x6974)."""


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
    gfx: int | None = None      # the original's bitmap number, which its code matches on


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


@dataclass
class Action:
    """One of the original's actions (see ``systems.actions``): a place
    where something happens, such as the Olc weed, a cave wight in its
    ashes or the Altar of the Seal.

    It is live while the hero is inside ``zone``. The original's action
    code tests the camera and measures distances in its area's own frame;
    ``compass`` names the true direction of each local one (N, E, S, W).
    ``data`` holds what the kind needs (from the map), ``state`` what it
    changes as it runs (saved with the game).
    """

    id: str
    kind: str
    pos: Vec2
    zone: tuple[float, float, float, float]
    compass: tuple[Facing, Facing, Facing, Facing]
    data: dict = field(default_factory=dict)
    state: dict = field(default_factory=dict)

    def contains(self, p: Vec2) -> bool:
        """True if ``p`` lies inside the zone."""
        x0, y0, x1, y1 = self.zone
        return x0 <= p.x <= x1 and y0 <= p.y <= y1

    def local(self, camera: Facing) -> int:
        """``camera`` as a local direction (0-3, N E S W)."""
        return self.compass.index(camera)

    def offset(self, p: Vec2, local_axis: int = 1) -> float:
        """How far ``p`` lies from the action along local direction
        ``local_axis`` (default east), in map units, signed."""
        return (p - self.pos).dot(self.compass[local_axis].vector) / STEP

    def point(self, along: float, local_axis: int = 1) -> Vec2:
        """The point ``along`` map units from the action in local
        direction ``local_axis``."""
        return self.pos + self.compass[local_axis].vector * (along * STEP)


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


@dataclass(frozen=True)
class Lead:
    """What makes a Sidhe lead rather than kill (the Forest of Cern's,
    0x83E9, 0x8414): touching a hero who carries an item tagged ``charm``,
    it walks off to ``to`` and starts again at ``restart``."""

    charm: str
    to: Vec2
    restart: Vec2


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
    leads: Lead | None = None   # the Forest of Cern's Sidhe (see Lead)
    leading: bool = False
    daunted_for: float = 0.0
    cooldown: float = 0.0       # time until it may strike again
    stride: float = 0.0         # map units walked; drives the walking animation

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
    stride: float = 0.0                    # map units walked; drives the walking animation
    thrust_t: float = 0.0                  # >0 while a thrust animates
    rating: float = 1000.0                 # grows with victories (rated combat)
    victories: int = 0
    trap: int = 0                          # the original's $E003: see systems.traps
    dead_for: float = 0.0                  # seconds until a dead hero reforms
    entering: str | None = None            # door he is going through ($E004 set)
    vanished_for: float = 0.0              # seconds he is not drawn before going through

    @property
    def busy(self) -> bool:
        """True while caught in a trap, dead or going through a door: the
        player has no control (except walking on for the first moments of
        a trap)."""
        return self.trap >= TRAPPED or self.dead_for > 0 or self.entering is not None

    @property
    def walking_on(self) -> bool:
        """True in the first loops of a trap, when he may only walk on."""
        return TRAPPED <= self.trap < TRAP_DROP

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
    actions: list[Action] = field(default_factory=list)
    texts: dict[str, str] = field(default_factory=dict)      # the original's messages
    combine: tuple[int, str] | None = None   # two of bitmap [0] make item [1] (0x7E28)
    oracle_area: str = ""                    # where oracle objects speak when dropped
    # The drop the action code waits for (the original's $E007-$E00B):
    # an object bitmap (or WANT_ANY), what dropping it hands over, and
    # what happened since.
    wanted: int = 0
    wanted_gift: str | None = None
    wanted_matched: bool = False
    dropped_other: bool = False
    last_dropped: str | None = None
    # Letters the Altar and the tablet have taken, by bitmap: (letter, offset).
    stamps: dict[int, list[tuple[str, int]]] = field(default_factory=dict)
    clock: float = 0.0                       # seconds played (the original's FRAMES / 50)
    # What the hero has seen, for the map (systems.exploration): road
    # points on the STEP grid as whole steps, doors by id, areas by name.
    seen_roads: set[tuple[int, int]] = field(default_factory=set)
    seen_doors: set[str] = field(default_factory=set)
    seen_areas: set[str] = field(default_factory=set)

    @cached_property
    def roads(self) -> PathNetwork:
        """The roads alone, without the door stubs."""
        return PathNetwork(self.segments)

    @cached_property
    def drawn_roads(self) -> PathNetwork:
        """The roads as the stage draws them: half a unit past every
        junction, as the original stores them (see :func:`with_overhang`).
        Walking and the map use :attr:`roads`."""
        return PathNetwork(with_overhang(self.segments))

    def road_anchor(self) -> Vec2:
        """Where the hero's road is: his position, or, while he walks a
        door's stub off the road's end or side, its doorway (the original
        keeps drawing the road he left until he is through)."""
        hero = self.hero.pos
        if self.roads.contains(hero):
            return hero
        for door in self.doors.values():
            rel = hero - door.pos
            way = door.direction.vector
            along = rel.dot(way)
            if -1e-6 <= along <= DOOR_DEPTH + 1e-6 and (rel - way * along).length() < 1e-6:
                return door.pos
        return hero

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

    def nearest_item(self, p: Vec2, radius: float) -> Item | None:
        """The item lying on the ground nearest ``p``, within ``radius``."""
        lying = [(i.pos.distance(p), i) for i in self.items.values() if i.pos is not None]
        near = [(d, i) for d, i in lying if d <= radius]
        return min(near, key=lambda pair: pair[0])[1] if near else None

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

    def carried_tags(self) -> frozenset[str]:
        """Every tag of everything carried (the original ORs attributes, $DFCE)."""
        return frozenset(t for i in self.carried() for t in i.tags)

    def selected_item(self) -> Item | None:
        """The item in the selected pocket."""
        item_id = self.hero.selected_item()
        return self.items[item_id] if item_id else None

    def hero_cloaked(self) -> bool:
        """True while the selected item cloaks him (the torc) and nothing
        carried is conspicuous (0x809A): the Nathair ignores him and he is
        drawn as an empty outline."""
        sel = self.selected_item()
        return bool(sel and "cloak" in sel.tags and "conspicuous" not in self.carried_tags())

    def hero_sees_hidden(self) -> bool:
        """True if he carries something that shows invisible doors (0x7360)."""
        return "seer" in self.carried_tags()

    def door_at(self, p: Vec2, eps: float = 1e-3) -> list[Door]:
        """Doors whose doorway is at ``p``."""
        return [d for d in self.doors.values() if d.pos.distance(p) < eps]
