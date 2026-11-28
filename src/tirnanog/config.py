"""Central configuration: display, timing, gameplay tuning and key bindings.

All "magic numbers" live here so balancing and presentation can be tweaked
in one place. The display mimics the ZX Spectrum: a 256x192 logical canvas,
upscaled by an integer factor, using the Spectrum's 15-colour palette.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum, auto

import pygame

# ---------------------------------------------------------------- display
LOGICAL_W, LOGICAL_H = 256, 192          # native Spectrum resolution
SCALE = 4                                # integer upscale, keeps pixels crisp
FPS = 50                                 # PAL frame rate, as on the original
TITLE = "Tir Na Nog (remake)"

# Screen layout in logical pixels: play area on top, status panel below.
PLAY_H = 136
PANEL_Y = PLAY_H
HORIZON_Y = 70                           # where the far ground meets the sky
PATH_Y = 120                             # baseline the hero walks on

# ZX Spectrum palette (normal + BRIGHT). Values are the commonly used
# emulator approximations (0xD7 for normal, 0xFF for bright).
SPECTRUM: dict[str, tuple[int, int, int]] = {
    "black": (0, 0, 0),
    "blue": (0, 0, 0xD7),
    "red": (0xD7, 0, 0),
    "magenta": (0xD7, 0, 0xD7),
    "green": (0, 0xD7, 0),
    "cyan": (0, 0xD7, 0xD7),
    "yellow": (0xD7, 0xD7, 0),
    "white": (0xD7, 0xD7, 0xD7),
    "bright_blue": (0, 0, 0xFF),
    "bright_red": (0xFF, 0, 0),
    "bright_magenta": (0xFF, 0, 0xFF),
    "bright_green": (0, 0xFF, 0),
    "bright_cyan": (0, 0xFF, 0xFF),
    "bright_yellow": (0xFF, 0xFF, 0),
    "bright_white": (0xFF, 0xFF, 0xFF),
}

# ---------------------------------------------------------------- projection
PX_PER_UNIT = 24.0       # horizontal pixels per world unit at the path plane
VIEW_DEPTH = 10.0        # how far behind the path scenery is still drawn
VIEW_HALF_WIDTH = 7.0    # world units visible either side of the hero
FOCAL = 3.0              # perspective strength; larger is flatter

# ---------------------------------------------------------------- gameplay
HERO_SPEED = 2.5         # world units per second
CREATURE_SPEED = 1.6
REACH = 0.9              # thrust and pick-up radius in world units
MAX_POCKETS = 4          # the original's carrying limit
SHADE_MAX = 1.0
SHADE_REGEN = 0.02       # per second
DAUNT_TIME = 6.0         # seconds a struck creature stays deterred
ATTACK_COOLDOWN = 1.2
MESSAGE_TIME = 4.0
DOOR_DEPTH = 0.6         # length of the stub you walk into to use a door


class Action(Enum):
    """Abstract input actions. Systems never look at raw keys."""
    WALK_LEFT = auto()
    WALK_RIGHT = auto()
    ROTATE_LEFT = auto()
    ROTATE_RIGHT = auto()
    PICK_UP = auto()
    DROP = auto()
    THRUST = auto()
    SELECT_1 = auto()
    SELECT_2 = auto()
    SELECT_3 = auto()
    SELECT_4 = auto()
    TOGGLE_AUTORUN = auto()
    TOGGLE_FREEZE = auto()
    SAVE = auto()
    LOAD = auto()
    QUIT = auto()


SELECT_ACTIONS = (Action.SELECT_1, Action.SELECT_2, Action.SELECT_3, Action.SELECT_4)


@dataclass
class KeyBindings:
    """Rebindable mapping from pygame key codes to actions.

    Defaults loosely follow the original layout: walking on the bottom row,
    rotation on the second row, take/drop on the third, selection on the top.
    """

    held: dict[int, Action] = field(default_factory=lambda: {
        pygame.K_z: Action.WALK_LEFT,
        pygame.K_x: Action.WALK_RIGHT,
        pygame.K_LEFT: Action.WALK_LEFT,
        pygame.K_RIGHT: Action.WALK_RIGHT,
    })
    pressed: dict[int, Action] = field(default_factory=lambda: {
        pygame.K_a: Action.ROTATE_LEFT,
        pygame.K_s: Action.ROTATE_RIGHT,
        pygame.K_q: Action.PICK_UP,
        pygame.K_w: Action.DROP,
        pygame.K_SPACE: Action.THRUST,
        pygame.K_1: Action.SELECT_1,
        pygame.K_2: Action.SELECT_2,
        pygame.K_3: Action.SELECT_3,
        pygame.K_4: Action.SELECT_4,
        pygame.K_r: Action.TOGGLE_AUTORUN,
        pygame.K_p: Action.TOGGLE_FREEZE,
        pygame.K_F5: Action.SAVE,
        pygame.K_F9: Action.LOAD,
        pygame.K_ESCAPE: Action.QUIT,
    })
