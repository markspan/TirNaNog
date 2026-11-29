"""A live top-down map of the world, for the map window (key M).

The map shows the *place* the hero is in: the roads joined to his own
without going through a door, with the areas they cross. Outside that is
the whole overworld; inside a cave, a passage or a building it is that
interior alone, as doors are the only way between them. North is up.

Only what the hero has seen is drawn (``systems.exploration`` keeps
track), so the map fills in as he explores. For testing, ``reveal_all``
(Shift+M, or ``MapWindow.reveal_all``) shows everything: every road,
area and door, hidden doors in their own colour, objects and creatures.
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
picture and redrawn only when something new has been seen, the place
changes or the window is resized.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

import pygame

from ..config import DEFAULT, MapWindow
from ..geometry import STEP, Facing, Vec2
from ..world.model import DOOR_DEPTH, World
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
HERO_COLOUR = SPECTRUM["bright_yellow"]
LABEL_COLOUR = SPECTRUM["bright_white"]
BACKGROUND = SPECTRUM["black"]
DIM = 0.55          # areas are drawn at this fraction of their colour


@dataclass(frozen=True)
class Place:
    """Roads joined without doors, and the box around them."""

    segments: tuple[Segment, ...]
    x0: float
    y0: float
    x1: float
    y1: float

    def around(self, p: Vec2, reach: float = 1.0) -> bool:
        """True if ``p`` lies within ``reach`` of the box around the roads
        (a quick test for things that move)."""
        return (self.x0 - reach <= p.x <= self.x1 + reach
                and self.y0 - reach <= p.y <= self.y1 + reach)

    def distance(self, p: Vec2) -> float:
        """How far ``p`` is from the nearest of these roads."""
        return min(_segment_distance(s, p) for s in self.segments)


def _segment_distance(s: Segment, p: Vec2) -> float:
    """Distance from ``p`` to the axis-aligned segment ``s``."""
    x = min(max(p.x, min(s.a.x, s.b.x)), max(s.a.x, s.b.x))
    y = min(max(p.y, min(s.a.y, s.b.y)), max(s.a.y, s.b.y))
    return Vec2(x, y).distance(p)


def places(segments: Iterable[Segment]) -> list[Place]:
    """Split the roads into places: groups that touch or cross."""
    segs = list(segments)
    parent = list(range(len(segs)))

    def root(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i, a in enumerate(segs):
        for j in range(i + 1, len(segs)):
            if _touch(a, segs[j]):
                parent[root(i)] = root(j)
    groups: dict[int, list[Segment]] = {}
    for i, s in enumerate(segs):
        groups.setdefault(root(i), []).append(s)
    out = []
    for group in groups.values():
        xs = [c for s in group for c in (s.a.x, s.b.x)]
        ys = [c for s in group for c in (s.a.y, s.b.y)]
        out.append(Place(tuple(group), min(xs), min(ys), max(xs), max(ys)))
    return out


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
        self._cache: tuple[tuple, pygame.Surface, _Fit] | None = None

    def place_of(self, world: World) -> Place | None:
        """The place whose roads are nearest the hero."""
        key = id(world.segments)
        if self._places is None or self._places[0] != key:
            self._places = (key, places(world.segments))
        found = self._places[1]
        return min(found, key=lambda p: p.distance(world.hero.pos)) if found else None

    def draw(self, surface: pygame.Surface, world: World) -> None:
        """Draw the hero's place onto the whole of ``surface``."""
        place = self.place_of(world)
        if place is None:
            surface.fill(BACKGROUND)
            return
        key = (id(place), surface.get_size(), self.reveal_all, len(world.seen_roads),
               len(world.seen_doors), len(world.seen_areas), world.hero_sees_hidden(),
               tuple(d.locked for d in world.doors.values()))
        if self._cache is None or self._cache[0] != key:
            picture = pygame.Surface(surface.get_size())
            view = self._draw_place(picture, world, place)
            self._cache = (key, picture, view)
        _, picture, view = self._cache
        surface.blit(picture, (0, 0))
        self._things(surface, view, world, place)
        self._hero(surface, view, world)

    def _draw_place(self, surface: pygame.Surface, world: World, place: Place) -> _Fit:
        """Everything but the hero; returns the fit used."""
        surface.fill(BACKGROUND)
        regions = [r for r in world.regions
                   if r.x0 < place.x1 and r.x1 > place.x0 and r.y0 < place.y1 and r.y1 > place.y0]
        box = [place.x0, place.y0, place.x1, place.y1]
        for r in regions:
            box = [min(box[0], r.x0), min(box[1], r.y0), max(box[2], r.x1), max(box[3], r.y1)]
        view = _Fit(box, surface.get_size(), self.settings.margin, self.settings.max_scale)
        everything = self.reveal_all
        for r in regions:
            if everything or r.name in world.seen_areas:
                self._region(surface, view, r)
        width = max(1, round(view.scale * self.settings.road_width))
        for s in place.segments:
            for a, b in ([(s.a, s.b)] if everything else _seen_runs(s, world.seen_roads)):
                pygame.draw.line(surface, ROAD_COLOUR, view.px(a), view.px(b), width)
        self._doors(surface, view, world, place)
        return view

    def _things(self, surface: pygame.Surface, view: _Fit, world: World, place: Place) -> None:
        """Objects lying about and creatures, if shown (they move, so
        they are drawn every frame)."""
        if self.reveal_all or self.settings.show_items:
            for item in world.items.values():
                if item.pos is not None and place.around(item.pos):
                    pygame.draw.circle(surface, ITEM_COLOUR, view.px(item.pos), 3)
        if self.reveal_all or self.settings.show_creatures:
            for c in world.creatures.values():
                if c.present and place.around(c.pos):
                    pygame.draw.circle(surface, CREATURE_COLOUR, view.px(c.pos), 4)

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
