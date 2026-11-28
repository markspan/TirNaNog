"""Spectrum-style stage renderer: the original game's flat, layered view.

Used when the original art has been extracted from the player's TAP
(``tools/extract_gfx.py`` writes ``stage.json`` next to the sprites). The
screen is built the way the game builds it (see docs/reverse-engineering.md):

* a one-bit picture plus one ink/paper colour per 8 x 8 cell;
* rows 0-63: sky colours by compass point, horizon strip, clouds, grass
  edge (open land) or a ragged edge in the area's colours (interiors),
  animated as in the game: drifting clouds, flapping birds, volcano smoke,
  and the edge strip scrolling slower than the stage (parallax);
* rows 64-127, the stage: no perspective. Along the hero's road one map
  unit is 4 pixels (32 per world unit). The road is two dotted edge
  bitmaps; side roads are wedges; scenery near the road stands on the far
  side, lifted a few rows when it is a little further away;
* the hero is masked (solid against the scenery), everything else is ink.
"""

from __future__ import annotations

import json
from pathlib import Path

import pygame

from .. import config
from ..geometry import Facing, Vec2
from ..world.model import Region, Scenery, World
from ..world.paths import PathNetwork

W, H = config.LOGICAL_W, config.PLAY_H
STAGE_Y = 64                 # first screen row of the 64-row stage
PX = 32.0                    # pixels per world unit (4 per map unit)
UNIT = 8.0                   # map units per world unit
HERO_X = 128                 # hero's centre on screen
FAR_EDGE, NEAR_EDGE = 40, 56  # stage rows of the road's far and near edges
EDGE_FAR, EDGE_NEAR = 0xCD, 0xCE
WEDGE_IN, WEDGE_OUT, ROAD_END = 0xCA, 0xCC, 0xCB
DOOR, SLIM_DOOR = 0x40, 0x38
OPEN_LAND_GROUND = 0x30      # attribute below the sky on open land

# Spectrum colours, index = 3-bit colour (+8 for BRIGHT).
_NORMAL = [(0, 0, 0), (0, 0, 0xD7), (0xD7, 0, 0), (0xD7, 0, 0xD7),
           (0, 0xD7, 0), (0, 0xD7, 0xD7), (0xD7, 0xD7, 0), (0xD7, 0xD7, 0xD7)]
_BRIGHT = [tuple(0xFF if c else 0 for c in rgb) for rgb in _NORMAL]


def attr_colours(attr: int) -> tuple[tuple[int, int, int], tuple[int, int, int]]:
    pal = _BRIGHT if attr & 0x40 else _NORMAL
    return pal[attr & 7], pal[(attr >> 3) & 7]


class Bitmaps:
    """Original bitmaps as white-on-black one-bit surfaces."""

    def __init__(self, asset_dir: Path) -> None:
        self.dir = asset_dir
        self._cache: dict[tuple[int, bool], pygame.Surface | None] = {}
        stage = json.loads((asset_dir / "stage.json").read_text("utf-8"))
        self.sky: list[int] = stage["sky"]
        self.hero_masks: list[int] = stage["hero_masks"]
        sheet = pygame.image.load(str(asset_dir / stage["charset"]))
        self.glyphs = [self._bits(sheet.subsurface((8 * i, 0, 8, 8)))
                       for i in range(sheet.get_width() // 8)]

    @staticmethod
    def _bits(img: pygame.Surface) -> pygame.Surface:
        return pygame.mask.from_surface(img).to_surface(setcolor=(255, 255, 255),
                                                       unsetcolor=(0, 0, 0))

    def get(self, index: int, flip: bool = False) -> pygame.Surface | None:
        """Bitmap by full index (0-255); row items mask bit 7 themselves."""
        key = (index & 0xFF, flip)
        if key not in self._cache:
            path = self.dir / f"gfx_{index & 0xFF:02x}.png"
            surf = self._bits(pygame.image.load(str(path))) if path.exists() else None
            if surf is not None and flip:
                surf = pygame.transform.flip(surf, True, False)
            self._cache[key] = surf
        return self._cache[key]

    def width_chars(self, index: int) -> int:
        surf = self.get(index)
        return surf.get_width() // 8 if surf else 0


def available(asset_dir: Path | None) -> bool:
    return asset_dir is not None and (asset_dir / "stage.json").exists()


class StageRenderer:
    def __init__(self, sprites, asset_dir: Path) -> None:
        self.sprites = sprites               # SpriteBank, for animation timing
        self.bmp = Bitmaps(asset_dir)
        self.bits = pygame.Surface((W, H))
        self._roads: tuple[int, PathNetwork] | None = None
        # Backdrop animation (0x7BDF, called once per frame) and parallax.
        # The game redraws every layer from 0 when the whole screen is
        # rebuilt (turning, new area); after that the grass edge scrolls
        # 1 px per map unit walked (4 px indoors), the clouds drift 1 px
        # per frame facing east or west, the birds flap, the smoke curls.
        self.frame = 0
        self._view: tuple | None = None
        self._along0 = 0.0
        self._clouds = 0

    # ------------------------------------------------------------ helpers
    def _net(self, world: World) -> PathNetwork:
        key = id(world.segments)
        if self._roads is None or self._roads[0] != key:
            self._roads = (key, PathNetwork(world.segments))   # roads only, no door stubs
        return self._roads[1]

    def _blit(self, surf: pygame.Surface | None, x: float, y: float) -> None:
        if surf is not None:
            self.bits.blit(surf, (round(x), round(y)), special_flags=pygame.BLEND_RGB_MAX)

    def _blit_bottom(self, index: int, cx: float, bottom: float, flip: bool = False) -> None:
        """Centre bitmap ``index`` (full 8-bit number) on screen x ``cx`` with
        its last row at ``bottom``. Only row items use bit 7 as "mirrored"."""
        surf = self.bmp.get(index, flip)
        if surf is not None:
            self._blit(surf, cx - surf.get_width() / 2, bottom - surf.get_height())

    # ------------------------------------------------------------ frame
    def draw(self, surface: pygame.Surface, world: World) -> None:
        hero = world.hero
        cam = hero.camera
        region = world.region_at(hero.pos)
        style = (region.style if region and region.style else {"bg": 0})
        self.bits.fill((0, 0, 0))
        self.frame += 1
        along = hero.pos.dot(cam.right.vector)
        view = (cam, region.name if region else None)
        if view != self._view:                   # full redraw: layers back to 0
            self._view, self._along0, self._clouds = view, along, 0
        elif cam in (Facing.EAST, Facing.WEST):
            self._clouds += -1 if cam == Facing.EAST else 1
        self._walked = along - self._along0
        attrs = self._backdrop(style, cam)
        self._stage(world, region, cam)
        self._colourise(surface, attrs)

    def _backdrop(self, style: dict, cam: Facing) -> list[int]:
        """Draw rows 0-63 into the bit layer; return one attribute per row."""
        rows = H // 8 + 1
        bg = style.get("bg", 0)
        c = int(cam)
        if bg == 0:
            attrs = self.bmp.sky[8 * c:8 * c + 8] + [OPEN_LAND_GROUND] * (rows - 8)
            self._wrapped(0xD1, -self._walked * UNIT, 48)          # grass edge: 1 px/unit
            horizon = 0xD2 + c
            y = 24
            if horizon == 0xD4:
                self._blit(self.bmp.get(0xAD), 128, 24)              # the volcano
                self._blit(self.bmp.get(0xD7 + (self.frame // 2) % 4), 128, 0)   # its smoke
                y = 32
            self._blit(self.bmp.get(horizon), 0, y)
            if horizon == 0xD2:
                self._blit(self.bmp.get(0xD6), 64, 16)
                self._blit(self.bmp.get(0xDE + (self.frame // 2) % 2), 96, 16)  # birds flap
            if c & 1:
                self._wrapped(0xCF, self._clouds, 8)                 # drifting clouds
            return attrs
        sky, ground = style.get("sky", 0), style.get("ground", 0x28)
        edge_row = 5 if bg == 1 else 7
        mixed = (ground & 0xF8) | ((sky >> 3) & 7)
        self._wrapped(0xD1, -self._walked * PX, 8 * edge_row)       # 4 px/unit indoors
        return [sky] * edge_row + [mixed] + [ground] * (rows - edge_row - 1)

    def _wrapped(self, index: int, offset: float, y: int) -> None:
        """A full-width strip scrolled horizontally with wrap-around."""
        surf = self.bmp.get(index)
        if surf is None:
            return
        x = round(offset) % surf.get_width()
        self._blit(surf, x, y)
        self._blit(surf, x - surf.get_width(), y)

    def _colourise(self, surface: pygame.Surface, attrs: list[int]) -> None:
        ink = pygame.Surface((W, H))
        paper = pygame.Surface((W, H))
        for row, attr in enumerate(attrs):
            fg, bg = attr_colours(attr)
            ink.fill(fg, (0, 8 * row, W, 8))
            paper.fill(bg, (0, 8 * row, W, 8))
        ink.blit(self.bits, (0, 0), special_flags=pygame.BLEND_RGB_MULT)
        inverse = pygame.Surface((W, H))
        inverse.fill((255, 255, 255))
        inverse.blit(self.bits, (0, 0), special_flags=pygame.BLEND_RGB_SUB)
        paper.blit(inverse, (0, 0), special_flags=pygame.BLEND_RGB_MULT)
        paper.blit(ink, (0, 0), special_flags=pygame.BLEND_RGB_ADD)
        surface.blit(paper, (0, 0))

    # ------------------------------------------------------------ stage
    def _stage(self, world: World, region: Region | None, cam: Facing) -> None:
        hero = world.hero
        right, fwd = cam.right.vector, cam.vector
        ha, hp = hero.pos.dot(right), hero.pos.dot(fwd)

        def sx(along: float) -> float:
            return HERO_X + (along - ha) * PX

        area = region.name if region else None
        self._scenery(world, area, ha, hp, right, fwd, sx)
        self._road(world, ha, hp, right, fwd, sx)
        self._objects(world, hp, fwd, sx)
        self._creatures(world, hp, fwd, sx)
        self._hero(world)

    def _road(self, world, ha, hp, right: Vec2, fwd: Vec2, sx) -> None:
        net = self._net(world)
        pos = world.hero.pos
        horizontal = abs(right.x) > 0.5
        span = net._interval_at(pos, horizontal)
        sign = right.x + right.y                     # +1 if "right" points up the axis
        if span is None:
            # Standing across a road (e.g. just out of a door): no edges,
            # only the wedges of the road under the hero's feet.
            lo = hi = ha
        else:
            lo, hi = sorted((span[0] * sign, span[1] * sign))
        # Side roads crossing ours: wedges where they lead in or out.
        wedges_in, wedges_out = [], []
        for seg in net.segments:
            if seg.is_horizontal == horizontal:
                continue
            a_pos = seg.a.dot(right)
            if not (lo - 1e-6 <= a_pos <= hi + 1e-6):
                continue
            f0, f1 = sorted((seg.a.dot(fwd), seg.b.dot(fwd)))
            if not (f0 - 1e-6 <= hp <= f1 + 1e-6):
                continue
            if f1 - hp > 0.5 + 1e-6:          # overshoots of half a unit are not roads
                wedges_in.append(a_pos)
            if hp - f0 > 0.5 + 1e-6:
                wedges_out.append(a_pos)
        if span is not None:
            self._edge(EDGE_NEAR, NEAR_EDGE, lo, hi, wedges_out, WEDGE_OUT, sx)
            self._edge(EDGE_FAR, FAR_EDGE, lo + 0.25, hi - 0.25, wedges_in, WEDGE_IN, sx)
        for a in wedges_in:
            self._blit_bottom(WEDGE_IN, sx(a), STAGE_Y + 48)
        for a in wedges_out:
            self._blit_bottom(WEDGE_OUT, sx(a), STAGE_Y + 64)
        for end in ((lo, hi) if span is not None else ()):
            if not any(abs(end - a) < 0.6 for a in wedges_in + wedges_out):
                self._blit_bottom(ROAD_END, sx(end), STAGE_Y + 56)

    def _edge(self, index: int, row: int, lo: float, hi: float, gaps: list[float],
              wedge: int, sx) -> None:
        """Tile a 16-pixel edge bitmap along [lo, hi], phase-locked to the map."""
        surf = self.bmp.get(index)
        if surf is None or hi <= lo:
            return
        half_gap = self.bmp.width_chars(wedge) * 4 / PX
        x0, x1 = max(sx(lo), -16), min(sx(hi), W + 16)
        phase = (sx(0) % 16)
        x = x0 - ((x0 - phase) % 16)
        y = STAGE_Y + row
        clip = self.bits.get_clip()
        self.bits.set_clip(pygame.Rect(round(x0), y, round(x1 - x0), 8))
        while x < x1:
            self._blit(surf, x, y)
            x += 16
        for a in gaps:                         # cut the edge where a wedge sits
            gx = sx(a)
            self.bits.fill((0, 0, 0), (round(gx - half_gap * PX), y, round(2 * half_gap * PX), 8))
        self.bits.set_clip(clip)

    def _scenery(self, world, area, ha, hp, right, fwd, sx) -> None:
        for s in world.scenery:
            if s.area != area or s.action:
                continue
            p_along, p_fwd = s.pos.dot(right), s.pos.dot(fwd)
            half = s.half if s.items else self.bmp.width_chars(s.bitmap or 0) / UNIT
            # Visible band: from 2 map units behind to 9 ahead (0x5E5F table).
            if p_fwd - half > hp + 9 / UNIT or p_fwd + half < hp - 2 / UNIT:
                continue
            depth = abs(p_fwd - hp) * UNIT - half * UNIT       # map units beyond its edge
            if depth >= 8:
                continue
            bottom = STAGE_Y + 64 - (5 if depth < 6 else (int(depth) - 2) * 4)
            if s.items:
                self._row(world, s, p_along, half, bottom, sx)
            else:
                self._blit_bottom(s.bitmap, sx(p_along), bottom, s.flip)

    def _row(self, world, s: Scenery, p_along: float, half: float, bottom: float, sx) -> None:
        cam = world.hero.camera
        x = sx(p_along - half)
        last = len(s.items) - 1
        for k, item in enumerate(s.items):
            index, glyph = item, None
            for d in s.doors:
                door = world.doors.get(d.get("door", ""))
                if d.get("hidden") and not (door and door.visible):
                    continue                    # invisible door until revealed
                side = Facing.parse(d["facing"])
                if d["item"] == k and side == cam:
                    index, glyph = d["bitmap"], d.get("lock", 0)
                elif ((k == 0 and side == cam.rotated(1) or k == last and side == cam.rotated(-1))
                      and "at" in d and abs(Vec2.from_seq(d["at"]).dot(cam.vector)
                                            - world.hero.pos.dot(cam.vector)) * UNIT < 4):
                    # Side-on door at the end of the row, only beside our road (0x73E4).
                    index = (d["bitmap"] + 1) | (item & 0x80)
            surf = self.bmp.get(index & 0x7F, bool(index & 0x80))
            if surf is not None:
                if glyph is not None and index & 0x7F in (DOOR, SLIM_DOOR):
                    surf = self._door_icon(surf, index & 0x7F, glyph)
                self._blit(surf, x, bottom - surf.get_height())
            x += self.bmp.width_chars(item & 0x7F) * 8

    def _door_icon(self, door: pygame.Surface, index: int, lock: int) -> pygame.Surface:
        """Stamp the key's letter on the door, as 0x7A35 does."""
        code = lock - 0x8C + 0x60 if 0 <= lock - 0x8C < 0x1F else 0x20
        glyph = self.bmp.glyphs[code - 0x20] if code - 0x20 < len(self.bmp.glyphs) else None
        out = door.copy()
        x = 12 if index == DOOR else 4
        out.fill((0, 0, 0), (x, 16, 8, 8))
        if glyph is not None:
            out.blit(glyph, (x, 16))
        return out

    def _objects(self, world, hp, fwd, sx) -> None:
        right = world.hero.camera.right.vector
        for item in world.items.values():
            if item.pos is None or abs(item.pos.dot(fwd) - hp) * UNIT >= 4:
                continue
            gfx = _gfx_index(item.sprite)
            if gfx is not None:
                self._blit_bottom(gfx, sx(item.pos.dot(right)), STAGE_Y + 57)

    def _creatures(self, world, hp, fwd, sx) -> None:
        cam = world.hero.camera
        for c in world.creatures.values():
            if abs(c.pos.dot(fwd) - hp) * UNIT >= 4:
                continue
            frame = self.sprites.anim_frame(c.sprite, "walk", c.anim_t)
            index = 0xB4 + frame % 7 if c.sprite == "sidhe" else _gfx_index(c.sprite)
            if index is not None:
                self._blit_bottom(index, sx(c.pos.dot(cam.right.vector)), STAGE_Y + 60,
                                  flip=c.heading == cam.left)

    def _hero(self, world) -> None:
        hero = world.hero
        anim = "thrust" if hero.thrust_t > 0 else ("walk" if hero.walking else "stand")
        frame = 1 + self.sprites.anim_frame("hero", anim, hero.anim_t if anim == "walk"
                                            else 0.3 - hero.thrust_t)
        flip = hero.screen_dir < 0
        ink = self.bmp.get(frame, flip)
        mask = self.bmp.get(self.bmp.hero_masks[frame], flip) if frame < len(self.bmp.hero_masks) else None
        if ink is None:
            return
        x = HERO_X - ink.get_width() / 2
        y = STAGE_Y + 60 - ink.get_height()
        if mask is not None:                     # clear the figure to paper first
            mx = HERO_X - mask.get_width() / 2
            self.bits.blit(mask, (round(mx), round(STAGE_Y + 60 - mask.get_height())),
                           special_flags=pygame.BLEND_RGB_SUB)
        self._blit(ink, x, y)


def _gfx_index(sprite: str) -> int | None:
    for name in sprite.split("|"):
        if name.startswith("gfx_"):
            try:
                return int(name[4:], 16)
            except ValueError:
                return None
    return None
