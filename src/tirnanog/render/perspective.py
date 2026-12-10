"""The perspective renderer, for maps without the original art.

Draws the play area with a simple pinhole perspective (see
:mod:`~tirnanog.render.projection`): a black sky, flat cyan ground, roads
as cyan strips with dotted black edges, and every prop, door, item and
creature as a sprite, sorted back to front (painter's algorithm). Used for
hand-made maps; maps decoded from the player's TAP use the stage renderer.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

import pygame

from ..config import DEFAULT, Settings
from ..geometry import Facing, Vec2
from ..world.model import Door, World
from .fonts import BitmapFont
from .palette import SPECTRUM as C
from .projection import clip_depth, project, visible
from .sprites import SpriteBank, hero_animation

ROAD_HALF_WIDTH = 0.35      # world units either side of a road's centre line
DOOR_SIZE = (14, 30)        # door rectangle at scale 1, in pixels
SKY = C["black"]            # colours seen in the original under emulation
GROUND = C["cyan"]
ROAD = C["cyan"]
ROAD_EDGE = C["black"]


@dataclass(order=True)
class Drawable:
    """Something to draw, ordered by depth (largest first when reversed)."""

    sort_key: float
    draw: Callable[[pygame.Surface], None] = field(compare=False)


class PerspectiveRenderer:
    """Draws the world in perspective onto the canvas's play area."""

    def __init__(self, sprites: SpriteBank, settings: Settings = DEFAULT) -> None:
        """Draw ``sprites`` with the perspective and display ``settings``."""
        self.sprites = sprites
        self.font = BitmapFont()
        self.view = settings.perspective
        self.width = settings.display.width
        self.play_rect = pygame.Rect(0, 0, settings.display.width, settings.display.play_height)

    def draw(self, surface: pygame.Surface, world: World) -> None:
        """Draw one frame of the play area."""
        surface.set_clip(self.play_rect)
        self._draw_backdrop(surface)
        self._draw_roads(surface, world)
        for d in sorted(self._collect(world), reverse=True):
            d.draw(surface)
        surface.set_clip(None)

    # ------------------------------------------------------- backdrop
    def _draw_backdrop(self, surface: pygame.Surface) -> None:
        """Sky above the horizon, flat ground below."""
        surface.fill(SKY, self.play_rect)
        top = self.view.horizon_y
        surface.fill(GROUND, (0, top, self.width, self.play_rect.height - top))

    def _draw_roads(self, surface: pygame.Surface, world: World) -> None:
        """Every road segment as a ground strip with dotted edges."""
        hero = world.hero
        cam = hero.camera
        for seg in world.paths.segments:
            clipped = clip_depth(seg.a, seg.b, hero.pos, cam, self.view)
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
            pts = [(p.x, p.y) for p in (self._project(c, hero.pos, cam) for c in corners)]
            pygame.draw.polygon(surface, ROAD, pts)
            self._dotted(surface, pts[0], pts[1])
            self._dotted(surface, pts[3], pts[2])

    def _project(self, p: Vec2, eye: Vec2, cam: Facing):
        """:func:`project` with this renderer's view."""
        return project(p, eye, cam, self.view, self.width)

    @staticmethod
    def _dotted(surface: pygame.Surface, a, b, step: int = 3) -> None:
        """A dotted road edge from ``a`` to ``b``, as on the original."""
        (x0, y0), (x1, y1) = a, b
        n = max(1, int(max(abs(x1 - x0), abs(y1 - y0)) / step))
        for i in range(n + 1):
            t = i / n
            surface.set_at((round(x0 + (x1 - x0) * t), round(y0 + (y1 - y0) * t)), ROAD_EDGE)

    # ------------------------------------------------------- actors/props
    def _collect(self, world: World) -> list[Drawable]:
        """Everything standing in the world, as drawables."""
        hero = world.hero
        cam = hero.camera
        out: list[Drawable] = []

        def sprite_at(pos: Vec2, name: str, frame: int = 0, scale: float = 1.0,
                      flip: bool = False, bias: float = 0.0) -> None:
            """Queue sprite ``name`` standing at ``pos``; ``bias`` breaks
            depth ties (actors in front of props at the same spot)."""
            pr = self._project(pos, hero.pos, cam)
            if not visible(pr, self.view, self.width):
                return
            img = self.sprites.get(name, frame, pr.scale * scale, flip)
            rect = img.get_rect(midbottom=(round(pr.x), round(pr.y)))
            out.append(Drawable(pr.depth + bias, lambda s, i=img, r=rect: s.blit(i, r)))

        for p in world.props:
            sprite_at(p.pos, p.kind, scale=p.scale)
        for door in world.doors.values():
            if door.visible:
                self._door(out, door, hero.pos, cam)
        for item in world.items.values():
            if item.pos is not None:
                sprite_at(item.pos, item.sprite, bias=-0.01)
        for c in world.creatures.values():
            if c.present:
                frame = self.sprites.anim_frame(c.sprite, "walk", c.stride)
                sprite_at(c.pos, c.sprite, frame, flip=(c.heading == cam.left), bias=-0.02)
        anim, t = hero_animation(world)
        frame = self.sprites.anim_frame("hero", anim, t)
        sprite_at(hero.pos, "hero", frame, flip=hero.screen_dir < 0, bias=-0.03)
        return out

    def _door(self, out: list[Drawable], door: Door, eye: Vec2, cam: Facing) -> None:
        """Queue a door: a dark doorway in a white frame, its symbol above."""
        pr = self._project(door.end, eye, cam)
        if not visible(pr, self.view, self.width):
            return
        rect = pygame.Rect(0, 0, round(DOOR_SIZE[0] * pr.scale), round(DOOR_SIZE[1] * pr.scale))
        rect.midbottom = (round(pr.x), round(pr.y))

        def draw(s: pygame.Surface, r=rect) -> None:
            """Paint the door."""
            pygame.draw.rect(s, C["white"], r.inflate(4, 2))
            pygame.draw.rect(s, C["black"], r)
            if door.symbol:
                glyph = self.font.render(door.symbol, C["bright_white"])
                s.blit(glyph, glyph.get_rect(midbottom=(r.centerx, r.top - 2)))

        out.append(Drawable(pr.depth + 0.01, draw))

