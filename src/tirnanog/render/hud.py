"""The status panel along the bottom of the screen.

As in the original it shows the pockets (the selected one marked with an
asterisk), a compass that turns with the view (the direction the camera
looks is always at the top, under a fixed arrow), the latest messages
("information volunteered by creatures") and the location name. A shade
bar and the hero's rating are added because this remake makes those
hidden values visible.
"""

from __future__ import annotations

import textwrap
from collections import deque

import pygame

from ..config import DEFAULT, Settings
from ..events import EventBus, Message
from ..geometry import Facing
from ..world.model import FULL_SHADE, World
from .fonts import BitmapFont, Font
from .palette import SPECTRUM as C

# Layout in canvas pixels, relative to the panel's top-left.
COMPASS_CENTRE = (22, 26)
COMPASS_ARM, COMPASS_LABEL = 19, 10
COMPASS_ARROW = 4                   # half length of the up arrow in the middle
#: Screen direction (dx, dy; +y down) of a compass point that is this many
#: quarter turns clockwise from the camera direction: ahead is up.
SCREEN_DIRS = ((0, -1), (1, 0), (0, 1), (-1, 0))
POCKETS_X, POCKET_COLUMN, POCKETS_Y, LINE_H = 48, 74, 3, 9
SHADE_BAR = (200, 3, 54, 6)         # x, y, width, height of the frame
RATING_POS = (200, 12)
MESSAGES_POS = (48, 22)
MESSAGE_LINES = 2
LOCATION_Y = 46


def compass_layout(camera: Facing) -> dict[Facing, tuple[int, int]]:
    """Where each compass letter goes, as a screen direction (+y down):
    ``camera`` at the top, ``camera.right`` on the right."""
    return {f: SCREEN_DIRS[(f - camera) % 4] for f in Facing}


class Hud:
    """Collects messages from the event bus and draws the panel."""

    def __init__(self, bus: EventBus, font: Font | None = None,
                 settings: Settings = DEFAULT) -> None:
        """Listen for messages on ``bus``; draw with ``font`` (default: the built-in one)."""
        self.font = font or BitmapFont()
        self.display = settings.display
        self.pockets = settings.hero.pockets
        self.message_time = settings.message_time
        self.messages: deque[tuple[str, float]] = deque(maxlen=MESSAGE_LINES)
        bus.subscribe(Message, self._on_message)

    def _on_message(self, ev: Message) -> None:
        """Show a new message for ``message_time`` seconds."""
        self.messages.append((ev.text, self.message_time))

    def update(self, dt: float) -> None:
        """Age the messages, dropping expired ones."""
        aged = [(t, life - dt) for t, life in self.messages if life - dt > 0]
        self.messages.clear()
        self.messages.extend(aged)

    def _text(self, surface: pygame.Surface, text: str, pos: tuple[int, int],
              colour: str = "bright_white") -> None:
        """Draw ``text`` at ``pos`` in a named Spectrum colour."""
        surface.blit(self.font.render(text, C[colour]), pos)

    def draw(self, surface: pygame.Surface, world: World) -> None:
        """Draw the panel below the play area."""
        width, y0 = self.display.width, self.display.play_height
        surface.fill(C["black"], (0, y0, width, self.display.height - y0))
        hero = world.hero
        cw = self.font.cell_w
        self._compass(surface, hero.camera, (COMPASS_CENTRE[0], y0 + COMPASS_CENTRE[1]))
        self._pocket_list(surface, world, y0)

        bx, by, bw, bh = SHADE_BAR
        filled = int((bw - 2) * max(0.0, hero.shade) / FULL_SHADE)
        pygame.draw.rect(surface, C["white"], (bx, y0 + by, bw, bh), 1)
        pygame.draw.rect(surface, C["bright_magenta"], (bx + 1, y0 + by + 1, filled, bh - 2))
        self._text(surface, f"R{int(hero.rating)}", (RATING_POS[0], y0 + RATING_POS[1]))

        lines = [ln for text, _ in self.messages
                 for ln in textwrap.wrap(text, (width - 50) // cw)][-MESSAGE_LINES:]
        for i, line in enumerate(lines):
            self._text(surface, line, (MESSAGES_POS[0], y0 + MESSAGES_POS[1] + i * LINE_H),
                       "bright_yellow")

        loc = world.region_name(hero.pos).upper()[:(width - 48) // cw]
        self._text(surface, loc, (width - 2 - cw * len(loc), y0 + LOCATION_Y), "bright_green")

    def _pocket_list(self, surface: pygame.Surface, world: World, y0: int) -> None:
        """The pockets in two columns, names cut to fit."""
        hero = world.hero
        cw = self.font.cell_w
        for slot in range(self.pockets):
            x = POCKETS_X + (slot % 2) * POCKET_COLUMN
            y = y0 + POCKETS_Y + (slot // 2) * LINE_H
            held = slot < len(hero.pockets)
            name = world.items[hero.pockets[slot]].name if held else "-"
            mark = "*" if held and slot == hero.selected else " "
            room = (72 if slot % 2 == 0 else 76) // cw - 2
            self._text(surface, f"{slot + 1}{mark}{name[:room]}", (x, y),
                       "bright_yellow" if mark == "*" else "bright_white")

    def _compass(self, surface: pygame.Surface, camera: Facing, centre: tuple[int, int]) -> None:
        """The compass as in the original: a blue rose and a green arrow
        pointing up, with the letters turned so the way the camera looks
        is at the top and screen-right is on the right."""
        cx, cy = centre
        blue, green = C["bright_blue"], C["bright_green"]
        inner = COMPASS_LABEL + 5                # arms start outside the letters
        for dx, dy in SCREEN_DIRS:
            tip = (cx + dx * COMPASS_ARM, cy + dy * COMPASS_ARM)
            pygame.draw.line(surface, blue, (cx + dx * inner, cy + dy * inner), tip, 1)
            pygame.draw.circle(surface, blue, tip, 2)
        top, a = cy - COMPASS_ARROW, COMPASS_ARROW
        pygame.draw.line(surface, green, (cx, top), (cx, cy + a), 1)
        pygame.draw.polygon(surface, green, [(cx, top), (cx - 2, top + 2), (cx + 2, top + 2)])
        for f, (dx, dy) in compass_layout(camera).items():
            glyph = self.font.render(f.letter, green)
            surface.blit(glyph, (cx + dx * COMPASS_LABEL - glyph.get_width() // 2,
                                 cy + dy * COMPASS_LABEL - glyph.get_height() // 2))
