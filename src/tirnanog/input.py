"""Translate pygame events into abstract :class:`Action` values.

Gameplay code only ever sees actions, so keyboard layouts, joysticks or
a replay file can drive the game interchangeably.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pygame

from .config import Action, KeyBindings


@dataclass
class InputState:
    pressed: list[Action] = field(default_factory=list)   # edge-triggered this frame
    held: set[Action] = field(default_factory=set)        # level-triggered
    quit: bool = False

    @property
    def walk_dir(self) -> int:
        return (Action.WALK_RIGHT in self.held) - (Action.WALK_LEFT in self.held)


class InputMapper:
    def __init__(self, bindings: KeyBindings | None = None) -> None:
        self.bindings = bindings or KeyBindings()

    def poll(self) -> InputState:
        state = InputState()
        for ev in pygame.event.get():
            if ev.type == pygame.QUIT:
                state.quit = True
            elif ev.type == pygame.KEYDOWN and ev.key in self.bindings.pressed:
                state.pressed.append(self.bindings.pressed[ev.key])
        keys = pygame.key.get_pressed()
        state.held = {a for k, a in self.bindings.held.items() if keys[k]}
        return state
