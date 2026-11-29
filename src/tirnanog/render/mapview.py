"""A live top-down map of the world, for the map window (key M).

The map shows the *place* the hero is in: his area and every area that
borders it, and the ones bordering those, as one map with all their
roads. Outside that is the whole overworld; a cave, a passage or a
building borders nothing, so inside one the map is that interior alone
(doors are the only way between them). Roads outside every area (maps
without areas) make places of their own, by the roads they join. North
is up.

Only what the hero has seen is drawn (``systems.exploration`` keeps
track), so the map fills in as he explores. For testing, ``reveal_all``
(the comma key, or ``MapWindow.reveal_all``) shows everything: every road,
area and door, hidden doors in their own colour, objects and creatures,
each Sidhe as a red arrow the way it walks.
Drawn, in order:

* the areas of the place he has been in, tinted by their backdrop (open
  land green, interiors and caves in their own ground colour) and named;
* the stretches of road that have been on screen;
* the doors and portals that have been on screen (as a short tick the way
  the door leads); hidden ones only once he has seen them with the
  Crystal;
* optionally items lying about and creatures (``MapWindow`` settings,
  both off: the map should not give the game away);
* the hero: a triangle pointing the way he walks, with a thin line the
  way the view looks.

The hero is drawn every frame, so the map is live; the rest is kept as a
picture. Road that comes into view is added to that picture piece by
piece; it is redrawn whole only when the place, the window size, the
doors or the areas seen change (a whole redraw of the overworld takes
tens of milliseconds, too long to do while walking).
"""

from __future__ import annotations

from dataclasses import dataclass

import pygame

from ..config import DEFAULT, MapWindow
from ..geometry import STEP, Facing, Vec2
from ..world.model import DOOR_DEPTH, Region, World
from ..world.paths import Segment
from .fonts import Font
from .palette import SPECTRUM, attr_colours

LAND = 0            # Region.style["bg"] of open land
LAND_COLOUR = SPECTRUM["green"]
ROAD_COLOUR = SPECTRUM["bright_white"]
EDGE_COLOUR = SPECTRUM["black"]
DOOR_COLOUR = SPECTRUM["bright_cyan"]
LOCKED_COLOUR = SPECTRUM["bright_red"]
HIDDEN_COLOUR = SPECTRUM["bright_magenta"]
ITEM_COLOUR = SPECTRUM["bright_yellow"]
CREATURE_COLOUR = SPECTRUM["bright_blue"]
SIDHE_COLOUR = SPECTRUM["bright_red"]
OUTLINE = SPECTRUM["bright_white"]
HERO_COLOUR = SPECTRUM["bright_yellow"]
LABEL_COLOUR = SPECTRUM["bright_white"]
BACKGROUND = SPECTRUM["black"]
DIM = 0.55          # areas are drawn at this fraction of their colour


@dataclass(frozen=True)
class Place:
    """Areas that border each other, their roads and the box around all."""

    regions: tuple[Region, ...]
    segments: tuple[Segment, ...]
    x0: float
    y0: float
    x1: float
    y1: float

    def around(self, p: Vec2, reach: float = 1.0) -> bool:
        """True if ``p`` lies within ``reach`` of the box (a quick test for
        things that move)."""
        return (self.x0 - reach <= p.x <= self.x1 + reach
                and self.y0 - reach <= p.y <= self.y1 + reach)

    def contains(self, p: Vec2) -> bool:
        """True if ``p`` is in one of the areas."""
        return any(r.contains(p) for r in self.regions)

    def distance(self, p: Vec2) -> float:
        """How far ``p`` is from the nearest of these roads."""
        return min((_segment_distance(s, p) for s in self.segments), default=float("inf"))


def _segment_distance(s: Segment, p: Vec2) -> float:
    """Distance from ``p`` to the axis-aligned segment ``s``."""
    x = min(max(p.x, min(s.a.x, s.b.x)), max(s.a.x, s.b.x))
    y = min(max(p.y, min(s.a.y, s.b.y)), max(s.a.y, s.b.y))
    return Vec2(x, y).distance(p)


class _Groups:
    """Union-find over ``n`` items."""

    def __init__(self, n: int) -> None:
        self.parent = list(range(n))

    def root(self, i: int) -> int:
        """The representative of ``i``'s group."""
        while self.parent[i] != i:
            self.parent[i] = self.parent[self.parent[i]]
            i = self.parent[i]
        return i

    def join(self, i: int, j: int) -> None:
        """Put ``i`` and ``j`` in one group."""
        self.parent[self.root(i)] = self.root(j)


def places(world: World) -> list[Place]:
    """Split the map into places: areas that border each other (sharing
    a stretch of edge, not just a corner) with the roads in them; roads
    in no area are grouped by the roads they join."""
    regions = list(world.regions)
    groups = _Groups(len(regions))
    for i, a in enumerate(regions):
        for j in range(i + 1, len(regions)):
            if _border(a, regions[j]):
                groups.join(i, j)
    by_root: dict[int, tuple[list[Region], list[Segment]]] = {}
    for i, r in enumerate(regions):
        by_root.setdefault(groups.root(i), ([], []))[0].append(r)
    loose: list[Segment] = []
    for seg in world.segments:
        mid = (seg.a + seg.b) * 0.5
        i = next((i for i, r in enumerate(regions) if r.contains(mid)), None)
        if i is None:
            loose.append(seg)
        else:
            by_root[groups.root(i)][1].append(seg)
    found = [_place(rs, segs) for rs, segs in by_root.values()]
    roads = _Groups(len(loose))
    for i, a in enumerate(loose):
        for j in range(i + 1, len(loose)):
            if _touch(a, loose[j]):
                roads.join(i, j)
    by_road: dict[int, list[Segment]] = {}
    for i, seg in enumerate(loose):
        by_road.setdefault(roads.root(i), []).append(seg)
    return found + [_place([], segs) for segs in by_road.values()]


def _place(regions: list[Region], segments: list[Segment]) -> Place:
    """A place from its areas and roads, with the box around both."""
    xs = [c for s in segments for c in (s.a.x, s.b.x)] + [c for r in regions for c in (r.x0, r.x1)]
    ys = [c for s in segments for c in (s.a.y, s.b.y)] + [c for r in regions for c in (r.y0, r.y1)]
    return Place(tuple(regions), tuple(segments), min(xs), min(ys), max(xs), max(ys))


def _border(a: Region, b: Region, eps: float = 1e-3) -> bool:
    """True if two areas share a stretch of edge."""
    overlap_x = min(a.x1, b.x1) - max(a.x0, b.x0)
    overlap_y = min(a.y1, b.y1) - max(a.y0, b.y0)
    return (overlap_x > eps and overlap_y >= -eps) or (overlap_y > eps and overlap_x >= -eps)


def _touch(a: Segment, b: Segment, eps: float = 1e-6) -> bool:
    """True if two axis-aligned segments share a point."""
    return (min(a.a.x, a.b.x) <= max(b.a.x, b.b.x) + eps
            and min(b.a.x, b.b.x) <= max(a.a.x, a.b.x) + eps
            and min(a.a.y, a.b.y) <= max(b.a.y, b.b.y) + eps
            and min(b.a.y, b.b.y) <= max(a.a.y, a.b.y) + eps)


class MapView:
    """Draws the hero's place, fitted to the surface it is given."""

    def __init__(self, font: Font, settings: MapWindow = DEFAULT.map_window) -> None:
        """Label areas with ``font``; sizes and what to show come from ``settings``."""
        self.font = font
        self.settings = settings
        self.reveal_all = settings.reveal_all   # show everything, seen or not
        self._places: tuple[int, list[Place]] | None = None
        self._cache: tuple[tuple, pygame.Surface, _Fit, set] | None = None

    def place_of(self, world: World) -> Place | None:
        """The place whose area the hero is in, else the one whose roads
        are nearest him."""
        key = (id(world.segments), id(world.regions))
        if self._places is None or self._places[0] != key:
            self._places = (key, places(world))
        found = self._places[1]
        hero = world.road_anchor()
        inside = next((p for p in found if p.contains(hero)), None)
        if inside is not None or not found:
            return inside
        return min(found, key=lambda p: p.distance(hero))

    def draw(self, surface: pygame.Surface, world: World) -> None:
        """Draw the hero's place onto the whole of ``surface``."""
        place = self.place_of(world)
        if place is None:
            surface.fill(BACKGROUND)
            return
        key = (id(place), surface.get_size(), self.reveal_all,
               len(world.seen_doors), len(world.seen_areas), world.hero_sees_hidden(),
               tuple(d.locked for d in world.doors.values()))
        if self._cache is None or self._cache[0] != key:
            picture = pygame.Surface(surface.get_size())
            view = self._draw_place(picture, world, place)
            self._cache = (key, picture, view, set(world.seen_roads))
        _, picture, view, drawn = self._cache
        if not self.reveal_all and len(drawn) != len(world.seen_roads):
            self._add_seen_roads(picture, view, world, drawn)
        surface.blit(picture, (0, 0))
        self._things(surface, view, world, place)
        self._hero(surface, view, world)

    def _draw_place(self, surface: pygame.Surface, world: World, place: Place) -> _Fit:
        """Everything but the hero; returns the fit used."""
        surface.fill(BACKGROUND)
        box = [place.x0, place.y0, place.x1, place.y1]
        view = _Fit(box, surface.get_size(), self.settings.margin, self.settings.max_scale)
        everything = self.reveal_all
        for r in place.regions:
            if everything or r.name in world.seen_areas:
                self._region(surface, view, r)
        width = max(1, round(view.scale * self.settings.road_width))
        for s in place.segments:
            for a, b in ([(s.a, s.b)] if everything else _seen_runs(s, world.seen_roads)):
                pygame.draw.line(surface, ROAD_COLOUR, view.px(a), view.px(b), width)
        self._doors(surface, view, world, place)
        return view

    def _add_seen_roads(self, picture: pygame.Surface, view: _Fit, world: World,
                        drawn: set[tuple[int, int]]) -> None:
        """Draw the road points seen since the picture was made, joined to
        the seen points next to them along a road."""
        width = max(1, round(view.scale * self.settings.road_width))
        new = world.seen_roads - drawn
        drawn |= new
        for i, j in new:
            here = Vec2(i * STEP, j * STEP)
            for di, dj in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                if (i + di, j + dj) not in drawn:
                    continue
                there = Vec2((i + di) * STEP, (j + dj) * STEP)
                if world.roads.contains((here + there) * 0.5):
                    pygame.draw.line(picture, ROAD_COLOUR, view.px(here), view.px(there), width)

    def _things(self, surface: pygame.Surface, view: _Fit, world: World, place: Place) -> None:
        """Objects lying about and creatures, if shown (they move, so
        they are drawn every frame)."""
        if self.reveal_all or self.settings.show_items:
            for item in world.items.values():
                if item.pos is not None and self._at(place, item.pos):
                    pygame.draw.circle(surface, ITEM_COLOUR, view.px(item.pos), 3)
        if self.reveal_all or self.settings.show_creatures:
            for c in world.creatures.values():
                if not (c.present and self._at(place, c.pos)):
                    continue
                x, y = view.px(c.pos)
                if c.hunts:                     # a Sidhe: where it is and where it goes
                    arrow = _arrow(x, y, c.heading, self.settings.hero_size)
                    pygame.draw.polygon(surface, SIDHE_COLOUR, arrow)
                    pygame.draw.polygon(surface, OUTLINE, arrow, 1)
                else:
                    pygame.draw.circle(surface, CREATURE_COLOUR, (x, y), 4)

    # ------------------------------------------------------------ parts
    def _region(self, surface: pygame.Surface, view: _Fit, r) -> None:
        """An area, tinted by its backdrop, with its name."""
        style = r.style or {}
        if style.get("bg", LAND) == LAND:
            colour = LAND_COLOUR
        else:
            colour = attr_colours(style.get("ground", 0x28))[1]
        rect = view.rect(r.x0, r.y0, r.x1, r.y1)
        pygame.draw.rect(surface, tuple(round(c * DIM) for c in colour), rect)
        pygame.draw.rect(surface, EDGE_COLOUR, rect, 1)
        label = self.font.render(r.name, LABEL_COLOUR)
        scale = self.settings.label_scale
        label = pygame.transform.scale(label, (label.get_width() * scale, label.get_height() * scale))
        if label.get_width() + 8 <= rect.width:
            surface.blit(label, (rect.x + 4, rect.y + 4))
        else:                                   # a narrow room: its name above it
            x = min(max(0, rect.centerx - label.get_width() // 2),
                    surface.get_width() - label.get_width())
            surface.blit(label, (x, max(0, rect.y - label.get_height() - 4)))

    def _doors(self, surface: pygame.Surface, view: _Fit, world: World, place: Place) -> None:
        """A tick for each door off these roads, the way it leads."""
        length = max(self.settings.door_length, view.scale * DOOR_DEPTH)
        for d in world.doors.values():
            if not (self.reveal_all or d.id in world.seen_doors) or place.distance(d.pos) > 1e-3:
                continue
            start = view.px(d.pos)
            v = d.direction.vector
            end = (start[0] + v.x * length, start[1] - v.y * length)
            colour = LOCKED_COLOUR if d.locked else DOOR_COLOUR if d.visible else HIDDEN_COLOUR
            pygame.draw.line(surface, colour, start, end, 3)

    @staticmethod
    def _at(place: Place, p: Vec2) -> bool:
        """True if ``p`` belongs on this place's map: in one of its areas,
        or (with no areas) on its roads."""
        if place.regions:
            return place.around(p, 0.0) and place.contains(p)
        return place.distance(p) < 1e-3

    def _hero(self, surface: pygame.Surface, view: _Fit, world: World) -> None:
        """A triangle the way he walks and a line the way the view looks."""
        hero = world.hero
        size = self.settings.hero_size
        cx, cy = view.px(hero.pos)
        look = hero.camera.vector
        pygame.draw.line(surface, HERO_COLOUR, (cx, cy),
                         (cx + look.x * size * 2, cy - look.y * size * 2), 1)
        pygame.draw.polygon(surface, HERO_COLOUR, _arrow(cx, cy, hero.heading, size))
        pygame.draw.polygon(surface, EDGE_COLOUR, _arrow(cx, cy, hero.heading, size), 1)


def _seen_runs(s: Segment, seen: set[tuple[int, int]]) -> list[tuple[Vec2, Vec2]]:
    """The stretches of ``s`` whose road points (on the STEP grid) were all seen."""
    v = (s.b - s.a)
    steps = round(v.length() / STEP)
    if steps == 0:
        return []
    unit = v * (1 / steps)
    runs, start = [], None
    for i in range(steps + 1):
        p = s.a + unit * i
        if (round(p.x / STEP), round(p.y / STEP)) in seen:
            start = p if start is None else start
            end = p
        else:
            if start is not None and start != end:
                runs.append((start, end))
            start = None
    if start is not None and start != end:
        runs.append((start, end))
    return runs


def _arrow(cx: float, cy: float, heading: Facing, size: float) -> list[tuple[float, float]]:
    """A triangle centred on (cx, cy) pointing ``heading`` (screen y down)."""
    v = heading.vector
    fx, fy = v.x, -v.y                      # forward on screen
    sx, sy = -fy, fx                        # sideways
    return [(cx + fx * size, cy + fy * size),
            (cx - fx * size * 0.6 + sx * size * 0.7, cy - fy * size * 0.6 + sy * size * 0.7),
            (cx - fx * size * 0.6 - sx * size * 0.7, cy - fy * size * 0.6 - sy * size * 0.7)]


class _Fit:
    """World to screen: ``box`` fitted into ``size`` pixels, north up."""

    def __init__(self, box: list[float], size: tuple[int, int], margin: int,
                 max_scale: float) -> None:
        x0, y0, x1, y1 = box
        w, h = size
        self.scale = min((w - 2 * margin) / max(x1 - x0, 1e-6),
                         (h - 2 * margin) / max(y1 - y0, 1e-6), max_scale)
        self.ox = (w - (x1 - x0) * self.scale) / 2 - x0 * self.scale
        self.oy = (h - (y1 - y0) * self.scale) / 2 + y1 * self.scale

    def px(self, p: Vec2) -> tuple[float, float]:
        """Screen position of the world point ``p``."""
        return (self.ox + p.x * self.scale, self.oy - p.y * self.scale)

    def rect(self, x0: float, y0: float, x1: float, y1: float) -> pygame.Rect:
        """Screen rectangle of a world box."""
        left, top = self.px(Vec2(x0, y1))
        right, bottom = self.px(Vec2(x1, y0))
        return pygame.Rect(round(left), round(top), round(right - left), round(bottom - top))
