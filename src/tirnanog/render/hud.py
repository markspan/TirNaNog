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
        """Panel layout (logical px, panel is 256x56):

        compass rose at the left; pockets, stats and messages in the middle;
        shade bar top-right; location name bottom-right as in the original.
        """
        y0 = config.PANEL_Y
        surface.fill(C["black"], (0, y0, config.LOGICAL_W, config.LOGICAL_H - y0))
        hero = world.hero

        self._compass(surface, hero.camera, (22, y0 + 26))

        for slot in range(config.MAX_POCKETS):
            x = 48 + (slot % 2) * 74
            y = y0 + 3 + (slot // 2) * 9
            name = world.items[hero.pockets[slot]].name if slot < len(hero.pockets) else "-"
            mark = "*" if slot == hero.selected and slot < len(hero.pockets) else " "
            self._text(surface, f"{slot + 1}{mark}{name[:10]}", (x, y),
                       "bright_yellow" if mark == "*" else "bright_white")

        w = int(52 * max(0.0, hero.shade) / config.SHADE_MAX)
        pygame.draw.rect(surface, C["white"], (200, y0 + 3, 54, 6), 1)
        pygame.draw.rect(surface, C["bright_magenta"], (201, y0 + 4, w, 4))
        self._text(surface, f"R{int(hero.rating)}", (200, y0 + 12), "bright_white")

        for i, (text, _) in enumerate(self.messages):
            self._text(surface, text[:34], (48, y0 + 22 + i * 9), "bright_yellow")

        loc = world.region_name(hero.pos).upper()[:34]
        self._text(surface, loc, (config.LOGICAL_W - 2 - 6 * len(loc), y0 + 46), "bright_green")

    def _compass(self, surface: pygame.Surface, camera: Facing, centre: tuple[int, int]) -> None:
        """Compass rose; the arm the camera looks along is highlighted."""
        cx, cy = centre
        for f in Facing:
            v = f.vector
            tip = (cx + round(v.x * 14), cy - round(v.y * 14))   # world +y is up
            colour = C["bright_green"] if f == camera else C["bright_blue"]
            pygame.draw.line(surface, colour, centre, tip, 1)
            pygame.draw.circle(surface, colour, tip, 2)
            lx, ly = cx + round(v.x * 7) - 2, cy - round(v.y * 7) - 3
            self._text(surface, f.letter, (lx, ly), "bright_green" if f == camera else "bright_blue")
