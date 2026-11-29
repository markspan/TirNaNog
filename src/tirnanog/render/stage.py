"""Spectrum-style stage renderer: the original game's flat, layered view.

Used when the original art has been extracted from the player's TAP
(``tools/extract_gfx.py``). The screen is built the way the game builds
it (see docs/reverse-engineering.md, "The screen"):

* a one-bit picture, coloured afterwards with one ink/paper attribute per
  character row (:meth:`StageRenderer._colourise`);
* rows 0-63, the backdrop (:mod:`~tirnanog.render.backdrop`);
* rows 64-127, the stage, without perspective
  (:mod:`~tirnanog.render.stageview`): scenery beside the road, the road
  itself (:mod:`~tirnanog.render.road`), objects, what the actions draw
  (:mod:`tirnanog.systems.actions`), Sidhe and the hero. The hero is
  masked (solid against the scenery); everything else is ink.
"""

from __future__ import annotations

from pathlib import Path

import pygame

from ..geometry import Vec2
from ..world.model import DOOR_DEPTH, Scenery, SceneryDoor, World
from ..world.paths import PathNetwork
from .backdrop import Backdrop
from .bitmaps import Bitmaps, InkLayer, available, gfx_index
from .palette import attr_colours
from .road import RoadPainter
from .sprites import SpriteBank, hero_animation
from .stageview import GROUND_ROW, HERO_X, OBJECT_ROW, STAGE_H, STAGE_Y, UNIT, StageView

__all__ = ["StageRenderer", "available"]

SCREEN_W, PLAY_H = 256, 136             # the original's play area
DOOR, SLIM_DOOR = 0x40, 0x38            # door bitmaps that carry a key letter
SIDHE_FRAMES = (0xB4, 7)                # first bitmap, frame count
BAND_BEHIND, BAND_AHEAD = 2, 9          # scenery seen from 2 map units behind to 9 ahead
MAX_DEPTH = 8                           # map units beyond its edge scenery is still drawn
SIDE_DOOR_REACH = 4                     # map units: side-on doors only beside our road
KEY_GLYPHS = (0x8C, 0x1F, 0x60)         # key bitmap 0x8C.. gets glyph 0x60.. (0x7A35)
EPS = 1e-6


class StageRenderer:
    """Draws the original-style screen for the hero's position."""

    def __init__(self, sprites: SpriteBank, asset_dir: Path) -> None:
        """Load the original art from ``asset_dir``; ``sprites`` times the animations."""
        self.sprites = sprites                  # animation timing for actors
        self.bmp = Bitmaps(asset_dir)
        self.layer = InkLayer(self.bmp, (SCREEN_W, PLAY_H))
        self.backdrop = Backdrop()
        self.road = RoadPainter(self.layer)
        self._roads: tuple[int, PathNetwork] | None = None

    def _road_network(self, world: World) -> PathNetwork:
        """The roads alone, without door stubs (the stage draws no stubs)."""
        key = id(world.segments)
        if self._roads is None or self._roads[0] != key:
            self._roads = (key, PathNetwork(world.segments))
        return self._roads[1]

    @staticmethod
    def _road_anchor(world: World, roads: PathNetwork) -> Vec2:
        """Where to look up the road to draw. Walking to a door the hero
        leaves the road's end (or side) for the door's stub; the original
        keeps drawing the road he left, end outline and all, until he is
        through, so on a stub this is its doorway."""
        hero = world.hero.pos
        if roads.contains(hero):
            return hero
        for door in world.doors.values():
            rel = hero - door.pos
            way = door.direction.vector
            along = rel.dot(way)
            if -EPS <= along <= DOOR_DEPTH + EPS and (rel - way * along).length() < EPS:
                return door.pos
        return hero

    # ------------------------------------------------------------ frame
    def draw(self, surface: pygame.Surface, world: World) -> None:
        """Draw one frame of the play area onto ``surface``."""
        hero = world.hero
        region = world.region_at(hero.pos)
        style = region.style if region and region.style else {"bg": 0}
        view = StageView.of(world)
        self.layer.clear()
        self.bmp.set_stamps(world.stamps)
        self.backdrop.update(view.camera, region.name if region else None, view.along,
                             world.clock)
        attrs = self.backdrop.draw(self.layer, style, view.camera, PLAY_H // 8 + 1)
        self._scenery(world, region.name if region else None, view)
        roads = self._road_network(world)
        self.road.draw(roads, self._road_anchor(world, roads), view)
        self._objects(world, view)
        self._actions(world, view)
        self._creatures(world, view)
        if hero.dead_for <= 0 and hero.vanished_for <= 0:   # dead (0x6941) or going through
            self._hero(world)
        self._colourise(surface, attrs)

    def _colourise(self, surface: pygame.Surface, attrs: list[int]) -> None:
        """Colour the one-bit picture, one attribute per character row."""
        bits = self.layer.surface
        ink = pygame.Surface((SCREEN_W, PLAY_H))
        paper = pygame.Surface((SCREEN_W, PLAY_H))
        for row, attr in enumerate(attrs):
            fg, bg = attr_colours(attr)
            ink.fill(fg, (0, 8 * row, SCREEN_W, 8))
            paper.fill(bg, (0, 8 * row, SCREEN_W, 8))
        ink.blit(bits, (0, 0), special_flags=pygame.BLEND_RGB_MULT)
        inverse = pygame.Surface((SCREEN_W, PLAY_H))
        inverse.fill((255, 255, 255))
        inverse.blit(bits, (0, 0), special_flags=pygame.BLEND_RGB_SUB)
        paper.blit(inverse, (0, 0), special_flags=pygame.BLEND_RGB_MULT)
        paper.blit(ink, (0, 0), special_flags=pygame.BLEND_RGB_ADD)
        surface.blit(paper, (0, 0))

    # ------------------------------------------------------------ scenery
    def _scenery(self, world: World, area: str | None, view: StageView) -> None:
        """Scenery of the hero's area within the visible band (0x5E5F):
        from 2 map units behind the road to 9 ahead, lifted a few rows the
        further beyond the road it stands."""
        for s in world.scenery:
            if s.area != area or s.action:
                continue
            half = s.half if s.items else self.bmp.width_chars(s.bitmap or 0) / UNIT
            depth = view.depth_of(s.pos)
            if depth - half > BAND_AHEAD / UNIT or depth + half < -BAND_BEHIND / UNIT:
                continue
            beyond = abs(depth) * UNIT - half * UNIT       # map units past its edge
            if beyond >= MAX_DEPTH:
                continue
            bottom = STAGE_Y + STAGE_H - (5 if beyond < 6 else (int(beyond) - 2) * 4)
            if s.items:
                self._row(world, s, half, bottom, view)
            else:
                self.layer.standing(s.bitmap, view.screen_x(s.pos), bottom, s.flip)

    def _row(self, world: World, s: Scenery, half: float, bottom: float,
             view: StageView) -> None:
        """A scenery row, left to right, with its doors in place."""
        x = view.x(s.pos.dot(view.right) - half)
        for k, item in enumerate(s.items):
            index, lock = self._row_item(world, s, k, item, view)
            surf = self.bmp.get(index & 0x7F, bool(index & 0x80))    # bit 7: mirrored
            if surf is not None:
                if lock is not None and index & 0x7F in (DOOR, SLIM_DOOR):
                    surf = self._door_icon(surf, index & 0x7F, lock)
                self.layer.blit(surf, x, bottom - surf.get_height())
            x += self.bmp.width_chars(item & 0x7F) * 8

    def _row_item(self, world: World, s: Scenery, k: int, item: int,
                  view: StageView) -> tuple[int, int | None]:
        """What row item ``k`` shows from here: the item itself, a door seen
        from the front (with its key's bitmap), or a door seen side-on at
        the row's end, which only shows beside our road (0x73E4)."""
        index, lock = item, None
        last = len(s.items) - 1
        for d in s.doors:
            if d.hidden and not self._door_visible(world, d):
                continue
            if d.item == k and d.facing == view.camera:
                index, lock = d.bitmap, d.lock
            elif self._side_on(d, k, last, view):
                index = (d.bitmap + 1) | (item & 0x80)
        return index, lock

    @staticmethod
    def _door_visible(world: World, d: SceneryDoor) -> bool:
        """True if the hidden door ``d`` shows: revealed, or the hero
        carries something that shows invisible doors (0x7360)."""
        door = world.doors.get(d.door)
        return bool(door and door.visible) or world.hero_sees_hidden()

    @staticmethod
    def _side_on(d: SceneryDoor, k: int, last: int, view: StageView) -> bool:
        """True if door ``d`` shows side-on at row item ``k``."""
        at_end = (k == 0 and d.facing == view.camera.rotated(1)
                  or k == last and d.facing == view.camera.rotated(-1))
        return (at_end and d.at is not None
                and abs(view.depth_of(d.at)) * UNIT < SIDE_DOOR_REACH)

    def _door_icon(self, door: pygame.Surface, index: int, lock: int) -> pygame.Surface:
        """The door with its key's letter stamped on it, as 0x7A35 does."""
        first, count, glyph0 = KEY_GLYPHS
        code = lock - first + glyph0 if 0 <= lock - first < count else 0x20
        glyph = self.bmp.glyphs[code - 0x20] if code - 0x20 < len(self.bmp.glyphs) else None
        out = door.copy()
        x = 12 if index == DOOR else 4
        out.fill((0, 0, 0), (x, 16, 8, 8))
        if glyph is not None:
            out.blit(glyph, (x, 16))
        return out

    # ------------------------------------------------------------ actors
    def _objects(self, world: World, view: StageView) -> None:
        """Objects lying on the hero's road."""
        for item in world.items.values():
            if item.pos is None or not view.on_road(item.pos):
                continue
            gfx = gfx_index(item.sprite)
            if gfx is not None:
                self.layer.standing(gfx, view.screen_x(item.pos), STAGE_Y + OBJECT_ROW)

    def _actions(self, world: World, view: StageView) -> None:
        """What the actions draw (see ``systems.actions``): sprites centred
        on a point with their top some rows into the stage, or at a fixed
        place on the screen (a cave face in the sky)."""
        for a in world.actions:
            for sp in a.state.get("sprites", ()):
                surf = self.bmp.get(sp["bitmap"], sp["flip"])
                if surf is None:
                    continue
                if "screen" in sp:
                    self.layer.blit(surf, *sp["screen"])
                else:
                    x = view.screen_x(sp["at"]) - surf.get_width() / 2
                    self.layer.blit(surf, x, STAGE_Y + sp["row"])

    def _creatures(self, world: World, view: StageView) -> None:
        """Creatures on the hero's road. A Sidhe shows only while it walks
        across the view (0x85AB)."""
        cam = view.camera
        for c in world.creatures.values():
            if not c.present or not view.on_road(c.pos):
                continue
            if c.hunts and c.heading not in (cam.left, cam.right):
                continue
            frame = self.sprites.anim_frame(c.sprite, "walk", c.stride)
            first, count = SIDHE_FRAMES
            index = first + frame % count if c.sprite == "sidhe" else gfx_index(c.sprite)
            if index is not None:
                self.layer.standing(index, view.screen_x(c.pos), STAGE_Y + GROUND_ROW,
                                    flip=c.heading == cam.left)

    def _hero(self, world: World) -> None:
        """The hero at the centre, cut out of the scenery by his mask."""
        hero = world.hero
        anim, t = hero_animation(world)
        frame = 1 + self.sprites.anim_frame("hero", anim, t)   # bitmaps 0x01..
        flip = hero.screen_dir < 0
        ink = self.bmp.get(frame, flip)
        if ink is None:
            return
        masks = self.bmp.hero_masks
        mask = self.bmp.get(masks[frame], flip) if frame < len(masks) else None
        bottom = STAGE_Y + GROUND_ROW
        if mask is not None:
            self.layer.cut_out(mask, HERO_X - mask.get_width() / 2, bottom - mask.get_height())
        if not world.hero_cloaked():            # the torc: only his outline (0x80A8)
            self.layer.blit(ink, HERO_X - ink.get_width() / 2, bottom - ink.get_height())

