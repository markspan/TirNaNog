"""Player input: abstract actions, key bindings and the per-frame state.

Gameplay code only ever sees :class:`Action` values, never keys, so a
keyboard layout, a joystick or a replay file can drive the game alike.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum, auto

import pygame


class Action(Enum):
    """Everything the player can ask for."""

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
    MAP = auto()                # open or close the live map window
    MAP_ALL = auto()            # the same, showing everything (for testing)
    QUIT = auto()


#: The pocket-selection actions, in pocket order.
SELECT_ACTIONS = (Action.SELECT_1, Action.SELECT_2, Action.SELECT_3, Action.SELECT_4)


@dataclass
class KeyBindings:
    """Rebindable mapping from pygame key codes to actions.

    ``held`` actions act for as long as the key is down (walking);
    ``pressed`` actions fire once per key press, ``shifted`` ones once per
    press with Shift held (taking precedence over ``pressed``). The defaults loosely
    follow the original: walking on the bottom row, turning on the second,
    take and drop on the third, pocket selection on the top.
    """

    held: dict[int, Action] = field(default_factory=lambda: {
        pygame.K_z: Action.WALK_LEFT,
        pygame.K_x: Action.WALK_RIGHT,
        pygame.K_LEFT: Action.WALK_LEFT,
        pygame.K_RIGHT: Action.WALK_RIGHT,
    })
    shifted: dict[int, Action] = field(default_factory=lambda: {
        pygame.K_m: Action.MAP_ALL,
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
        pygame.K_m: Action.MAP,
        pygame.K_ESCAPE: Action.QUIT,
    })


@dataclass
class InputState:
    """What the player is doing in one frame."""

    pressed: list[Action] = field(default_factory=list)   # fired this frame, in order
    held: set[Action] = field(default_factory=set)        # keys down right now
    quit: bool = False                                    # the game was closed
    closed: list = field(default_factory=list)            # windows whose close box was clicked

    @property
    def walk_dir(self) -> int:
        """-1 to walk left on screen, +1 to walk right, 0 to stand."""
        return (Action.WALK_RIGHT in self.held) - (Action.WALK_LEFT in self.held)


class InputMapper:
    """Turns pygame's event queue and keyboard state into an :class:`InputState`."""

    def __init__(self, bindings: KeyBindings | None = None) -> None:
        """Use ``bindings``, or the default keys."""
        self.bindings = bindings or KeyBindings()

    def poll(self) -> InputState:
        """Drain pygame's event queue and read the held keys."""
        state = InputState()
        for ev in pygame.event.get():
            if ev.type == pygame.QUIT:
                state.quit = True
            elif ev.type == pygame.WINDOWCLOSE and getattr(ev, "window", None) is not None:
                state.closed.append(ev.window)
            elif ev.type == pygame.KEYDOWN:
                shift = ev.mod & pygame.KMOD_SHIFT
                if shift and ev.key in self.bindings.shifted:
                    state.pressed.append(self.bindings.shifted[ev.key])
                elif ev.key in self.bindings.pressed:
                    state.pressed.append(self.bindings.pressed[ev.key])
        keys = pygame.key.get_pressed()
        state.held = {a for k, a in self.bindings.held.items() if keys[k]}
        return state
