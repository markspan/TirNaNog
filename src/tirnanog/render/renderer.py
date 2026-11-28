"""Draws the play area: sky, ground, roads, scenery and actors.

Uses the painter's algorithm: every visible thing becomes a ``Drawable``
sorted far-to-near. Everything is drawn onto the 256x192 logical surface,
which the game upscales with nearest-neighbour filtering.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

import pygame

from .. import config
from ..config import SPECTRUM as C
from ..geometry import Vec2
from ..world.model import World
from .projection import clip_depth, project, visible
from .sprites import SpriteBank

ROAD_HALF_WIDTH = 0.35
SKY = C["black"]
GROUND_BANDS = (C["green"], C["bright_green"])   # far -> near
ROAD = C["yellow"]


@dataclass(order=True)
class Drawable:
    sort_key: float
    draw: Callable[[pygame.Surface], None] = field(compare=False)


class WorldRenderer:
    def __init__(self, sprites: SpriteBank) -> None:
        self.sprites = sprites
        self.play_rect = pygame.Rect(0, 0, config.LOGICAL_W, config.PLAY_H)

    def draw(self, surface: pygame.Surface, world: World) -> None:
        surface.set_clip(self.play_rect)
        self._draw_backdrop(surface)
        self._draw_roads(surface, world)
        for d in sorted(self._collect(world), reverse=True):
            d.draw(surface)
        surface.set_clip(None)

    # ------------------------------------------------------- backdrop
    def _draw_backdrop(self, surface: pygame.Surface) -> None:
        surface.fill(SKY, self.play_rect)
        top = config.HORIZON_Y
        h = config.PLAY_H - top
        for i, colour in enumerate(GROUND_BANDS):
            y = top + i * h // len(GROUND_BANDS)
            surface.fill(colour, (0, y, config.LOGICAL_W, h))

    def _draw_roads(self, surface: pygame.Surface, world: World) -> None:
        """Project every segment as a ground quad (receding or crossing)."""
        hero = world.hero
        cam = hero.camera
        for seg in world.paths.segments:
            clipped = clip_depth(seg.a, seg.b, hero.pos, cam)
            if clipped is None:
                continue
            a, b = clipped
            d = b - a
            length = d.length()
            if length < 1e-6:
                continue
            perp = Vec2(-d.y / length, d.x / length) * ROAD_HALF_WIDTH
            extend = Vec2(d.x / length, d.y / length) * ROAD_HALF_WIDTH
            a2, b2 = a - extend, b + extend   # square off the ends
            corners = [a2 + perp, b2 + perp, b2 - perp, a2 - perp]
            pts = [(p.x, p.y) for p in (project(c, hero.pos, cam) for c in corners)]
            pygame.draw.polygon(surface, ROAD, pts)

    # ------------------------------------------------------- actors/props
    def _collect(self, world: World) -> list[Drawable]:
        hero = world.hero
        cam = hero.camera
        out: list[Drawable] = []

        def sprite_at(pos: Vec2, name: str, frame: int = 0, scale: float = 1.0,
                      flip: bool = False, bias: float = 0.0) -> None:
            pr = project(pos, hero.pos, cam)
            if not visible(pr):
                return
            img = self.sprites.get(name, frame, pr.scale * scale, flip)
            rect = img.get_rect(midbottom=(round(pr.x), round(pr.y)))
            out.append(Drawable(pr.depth + bias, lambda s, i=img, r=rect: s.blit(i, r)))

        for p in world.props:
            sprite_at(p.pos, p.kind, scale=p.scale)

        for door in world.doors.values():
            if door.visible:
                self._door(out, door.end, hero.pos, cam)

        for item in world.items.values():
            if item.pos is not None:
                sprite_at(item.pos, item.sprite, bias=-0.01)

        for c in world.creatures.values():
            anim = "walk"
            frame = self.sprites.anim_frame(c.sprite, anim, c.anim_t)
            sprite_at(c.pos, c.sprite, frame, flip=(c.heading == cam.left), bias=-0.02)

        anim = "thrust" if hero.thrust_t > 0 else ("walk" if hero.walking else "stand")
        frame = self.sprites.anim_frame("hero", anim, hero.anim_t if anim == "walk"
                                        else 0.3 - hero.thrust_t)
        sprite_at(hero.pos, "hero", frame, flip=hero.screen_dir < 0, bias=-0.03)
        return out

    @staticmethod
    def _door(out: list[Drawable], pos: Vec2, eye: Vec2, cam) -> None:
        pr = project(pos, eye, cam)
        if not visible(pr):
            return
        w, h = round(14 * pr.scale), round(30 * pr.scale)
        rect = pygame.Rect(0, 0, w, h)
        rect.midbottom = (round(pr.x), round(pr.y))

        def draw(s: pygame.Surface, r=rect) -> None:
            pygame.draw.rect(s, C["white"], r.inflate(4, 2))
            pygame.draw.rect(s, C["black"], r)

        out.append(Drawable(pr.depth + 0.01, draw))

