"""Status panel along the bottom of the screen.

Shows, as in the original: the four pockets (selected one marked with an
asterisk), the current general location, a compass for the camera
orientation and the latest information volunteered by creatures. A shade
bar is added because this remake makes the hidden hit counter visible.
"""

from __future__ import annotations

from collections import deque
import pygame

from .. import config
from ..config import SPECTRUM as C
from ..events import EventBus, Message
from ..geometry import Facing
from ..world.model import World
from .bitmapfont import BitmapFont


class Hud:
    def __init__(self, bus: EventBus, font: BitmapFont | None = None) -> None:
        self.font = font or BitmapFont()
        self.messages: deque[tuple[str, float]] = deque(maxlen=2)
        bus.subscribe(Message, self._on_message)

    def _on_message(self, ev: Message) -> None:
        self.messages.append((ev.text, config.MESSAGE_TIME))

    def update(self, dt: float) -> None:
        aged = [(t, life - dt) for t, life in self.messages if life - dt > 0]
        self.messages.clear()
        self.messages.extend(aged)

    def _text(self, surface: pygame.Surface, text: str, pos: tuple[int, int],
              colour: str = "bright_white") -> None:
        surface.blit(self.font.render(text, C[colour]), pos)

    def draw(self, surface: pygame.Surface, world: World) -> None:
        y0 = config.PANEL_Y
        surface.fill(C["blue"], (0, y0, config.LOGICAL_W, config.LOGICAL_H - y0))
        pygame.draw.line(surface, C["bright_white"], (0, y0), (config.LOGICAL_W, y0))

        hero = world.hero
        # pockets: 2 x 2 grid on the left
        for slot in range(config.MAX_POCKETS):
            x = 4 + (slot % 2) * 78
            y = y0 + 4 + (slot // 2) * 9
            name = world.items[hero.pockets[slot]].name if slot < len(hero.pockets) else "-"
            mark = "*" if slot == hero.selected and slot < len(hero.pockets) else " "
            self._text(surface, f"{slot + 1}{mark}{name[:10]}", (x, y),
                       "bright_yellow" if mark == "*" else "bright_white")

        self._text(surface, world.region_name(hero.pos), (4, y0 + 24), "bright_cyan")

        # shade bar
        w = int(60 * max(0.0, hero.shade) / config.SHADE_MAX)
        pygame.draw.rect(surface, C["white"], (160, y0 + 25, 62, 6), 1)
        pygame.draw.rect(surface, C["bright_magenta"], (161, y0 + 26, w, 4))

        self._compass(surface, hero.camera, (238, y0 + 16))

        for i, (text, _) in enumerate(self.messages):
            self._text(surface, text[:42], (4, y0 + 36 + i * 9), "bright_green")

    def _compass(self, surface: pygame.Surface, camera: Facing, centre: tuple[int, int]) -> None:
        cx, cy = centre
        pygame.draw.circle(surface, C["white"], centre, 12, 1)
        v = camera.vector
        tip = (cx + round(v.x * 9), cy - round(v.y * 9))   # world +y is screen up
        pygame.draw.line(surface, C["bright_red"], centre, tip, 2)
        self._text(surface, camera.letter, (cx - 2, cy + 13), "bright_yellow")
