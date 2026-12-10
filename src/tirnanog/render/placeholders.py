"""Procedural placeholder sprites, used when no original art is available.

Deliberately simple shapes of our own. Each painter turns a frame number
into a surface; :data:`PAINTERS` maps sprite names to painters and
:data:`ANIMS` gives each name its animations (frame lists by animation
name). The sprite bank falls back to these when the manifest lacks a name.
"""

from __future__ import annotations

import math
from collections.abc import Callable

import pygame

from .palette import SPECTRUM as C

Painter = Callable[[int], pygame.Surface]   # frame index -> surface
PAINTERS: dict[str, Painter] = {}
ANIMS: dict[str, dict[str, list[int]]] = {}


def painter(name: str, anims: dict[str, list[int]] | None = None):
    """Decorator registering a procedural placeholder sprite ``name``
    with its animations (frame lists by animation name)."""
    def wrap(fn: Painter) -> Painter:
        """Register ``fn`` and return it unchanged."""
        PAINTERS[name] = fn
        ANIMS[name] = anims or {"stand": [0]}
        return fn
    return wrap


def _surf(w: int, h: int) -> pygame.Surface:
    """A transparent canvas to paint a placeholder on."""
    s = pygame.Surface((w, h), pygame.SRCALPHA)
    s.fill((0, 0, 0, 0))
    return s


# ------------------------------------------------------------ placeholders
# Deliberately simple, original shapes. Replace them via the manifest.

INK = C["black"]   # the original draws actors in black ink on cyan


@painter("hero", {"stand": [0], "walk": list(range(1, 9)), "thrust": [9, 10]})
def _hero(frame: int) -> pygame.Surface:
    """Placeholder hero."""
    s = _surf(28, 48)
    swing = 0.0
    if 1 <= frame <= 8:
        swing = math.sin((frame - 1) / 8 * 2 * math.pi)
    # legs
    for side in (-1, 1):
        dx = round(side * swing * 5)
        pygame.draw.line(s, INK, (14, 30), (14 + dx, 46), 3)
    # body, cloak and head
    pygame.draw.rect(s, INK, (9, 14, 10, 17), 1)
    pygame.draw.lines(s, INK, False, [(9, 14), (4, 32), (9, 30)])
    pygame.draw.circle(s, INK, (14, 9), 5, 1)
    pygame.draw.line(s, INK, (11, 4), (18, 4), 2)    # hair band
    # arm, extended on thrust frames
    reach = 12 if frame >= 9 else 4
    pygame.draw.line(s, INK, (17, 18), (17 + reach, 20 + (frame == 10) * -2), 2)
    return s


@painter("sidhe", {"stand": [0], "walk": [0, 1, 2, 1]})
def _sidhe(frame: int) -> pygame.Surface:
    """Placeholder sidhe."""
    s = _surf(20, 28)
    bob = (0, -1, -2)[frame % 3]
    pygame.draw.ellipse(s, INK, (3, 10 + bob, 14, 12))
    pygame.draw.circle(s, INK, (13, 8 + bob), 5)
    pygame.draw.line(s, INK, (7, 21), (5 + frame, 27), 2)
    pygame.draw.line(s, INK, (13, 21), (15 - frame, 27), 2)
    pygame.draw.line(s, INK, (5, 14 + bob), (1, 22), 2)  # long arm
    s.set_at((15, 7 + bob), C["bright_yellow"])
    return s


@painter("harper", {"stand": [0], "walk": [0]})
def _harper(frame: int) -> pygame.Surface:
    """Placeholder harper."""
    s = _surf(22, 40)
    pygame.draw.polygon(s, C["bright_cyan"], [(11, 8), (3, 39), (19, 39)])
    pygame.draw.circle(s, C["bright_white"], (11, 6), 5)
    pygame.draw.arc(s, C["bright_yellow"], (12, 14, 10, 14), -1.5, 1.5, 2)
    return s


@painter("tree")
def _tree(_: int) -> pygame.Surface:
    """Placeholder tree."""
    s = _surf(40, 64)
    pygame.draw.rect(s, INK, (17, 36, 6, 28), 1)
    for cx, cy, r in ((20, 22, 16), (11, 32, 10), (29, 32, 10), (20, 10, 10)):
        pygame.draw.circle(s, INK, (cx, cy), r, 1)
    return s


@painter("stone")
def _stone(_: int) -> pygame.Surface:
    """Placeholder stone."""
    s = _surf(14, 8)
    pygame.draw.ellipse(s, INK, (0, 0, 14, 8), 1)
    return s


@painter("standing_stone")
def _standing_stone(_: int) -> pygame.Surface:
    """Placeholder standing stone."""
    s = _surf(14, 44)
    pygame.draw.polygon(s, INK, [(3, 43), (1, 8), (7, 0), (13, 6), (11, 43)], 1)
    return s


@painter("altar")
def _altar(_: int) -> pygame.Surface:
    """Placeholder altar."""
    s = _surf(32, 16)
    pygame.draw.rect(s, INK, (0, 4, 32, 4), 1)
    pygame.draw.rect(s, INK, (4, 8, 6, 8), 1)
    pygame.draw.rect(s, INK, (22, 8, 6, 8), 1)
    return s


@painter("hut")
def _hut(_: int) -> pygame.Surface:
    """Placeholder hut."""
    s = _surf(56, 48)
    pygame.draw.rect(s, INK, (6, 22, 44, 26), 1)
    pygame.draw.polygon(s, INK, [(0, 24), (28, 0), (55, 24)], 1)
    pygame.draw.rect(s, INK, (24, 30, 9, 18))
    return s


@painter("reeds")
def _reeds(_: int) -> pygame.Surface:
    """Placeholder reeds."""
    s = _surf(12, 20)
    for x, h in ((2, 18), (5, 20), (8, 15), (10, 17)):
        pygame.draw.line(s, INK, (x, 20), (x, 20 - h))
    return s


@painter("cave_mouth")
def _cave(_: int) -> pygame.Surface:
    """Placeholder cave mouth."""
    s = _surf(48, 40)
    pygame.draw.ellipse(s, INK, (0, 0, 48, 56), 1)
    pygame.draw.ellipse(s, INK, (12, 14, 24, 40))
    return s


@painter("rock_wall")
def _rock_wall(_: int) -> pygame.Surface:
    """Placeholder rock wall."""
    s = _surf(160, 60)
    for x in range(0, 160, 20):
        pygame.draw.line(s, INK, (x, 0), (x + 10, 60))
    return s


@painter("door_cave")
def _door_cave(_: int) -> pygame.Surface:
    """Placeholder door cave."""
    """Cave mouth marker (red dot on the printed map)."""
    s = _surf(18, 26)
    pygame.draw.ellipse(s, INK, (0, 0, 18, 40), 1)
    pygame.draw.ellipse(s, INK, (4, 8, 10, 30))
    return s


@painter("door_tunnel")
def _door_tunnel(_: int) -> pygame.Surface:
    """Placeholder door tunnel."""
    """Tunnel or transport marker (green dot on the printed map)."""
    s = _surf(16, 22)
    pygame.draw.rect(s, INK, (0, 2, 16, 20), 1)
    pygame.draw.rect(s, INK, (4, 8, 8, 14))
    return s


def _icon(color: str, shape: Callable[[pygame.Surface, tuple], object]) -> Painter:
    """A painter for a 12x12 item icon drawn by ``shape`` in ``color``."""
    def paint(_: int) -> pygame.Surface:
        """Paint the icon (every frame is the same)."""
        s = _surf(12, 12)
        shape(s, C[color])
        return s
    return paint


PAINTERS.update({
    "sword": _icon("bright_cyan", lambda s, c: pygame.draw.line(s, c, (1, 10), (11, 0), 2)),
    "spear": _icon("bright_yellow", lambda s, c: pygame.draw.line(s, c, (0, 11), (11, 0), 1)),
    "shield": _icon("bright_red", lambda s, c: pygame.draw.circle(s, c, (6, 6), 5)),
    "key": _icon("bright_yellow", lambda s, c: (pygame.draw.circle(s, c, (3, 6), 3, 1),
                                                 pygame.draw.line(s, c, (6, 6), (11, 6)))),
    "food": _icon("yellow", lambda s, c: pygame.draw.rect(s, c, (2, 4, 8, 7))),
    "seal": _icon("bright_white", lambda s, c: pygame.draw.polygon(s, c, [(6, 0), (12, 11), (0, 11)])),
    "item": _icon("white", lambda s, c: pygame.draw.rect(s, c, (3, 3, 6, 6))),
})
for _name in ("sword", "spear", "shield", "key", "food", "seal", "item"):
    ANIMS.setdefault(_name, {"stand": [0]})
