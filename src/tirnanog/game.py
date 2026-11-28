"""Composition root: wires world, systems, input and rendering together.

``Simulation`` is the headless game (no window), which makes it testable
and scriptable. ``App`` adds the pygame window, main loop and drawing.
"""

from __future__ import annotations

import random
from pathlib import Path

import pygame

from . import config
from .config import SELECT_ACTIONS, Action
from .events import EventBus, Message, QuestCompleted
from .input import InputMapper, InputState
from .render.hud import Hud
from .render import stage
from .render.bitmapfont import CharsetFont
from .render.renderer import WorldRenderer
from .render.sprites import SpriteBank
from .save import load_game, save_game
from .systems.ai import CreatureAI
from .systems.combat import ClassicModel, CombatSystem, RpgModel
from .systems.inventory import InventorySystem
from .systems.movement import MovementSystem
from .systems.rules import MAIN_QUEST, RuleSystem
from .world.loader import load_world
from .world.model import World


class Simulation:
    """All game rules, advanced by :meth:`step`. Owns no window."""

    def __init__(self, world: World, seed: int | None = None,
                 save_dir: Path = Path("saves"), combat: str = "rpg") -> None:
        self.world = world
        self.bus = EventBus()
        # A real PRNG, seedable for reproducible tests and replays.
        self.rng = random.Random(seed)
        self.save_dir = save_dir
        self.frozen = False
        self.won = False

        self.inventory = InventorySystem(world, self.bus)
        self.movement = MovementSystem(world, self.bus)
        model = {"rpg": RpgModel, "classic": ClassicModel}[combat]()
        self.combat = CombatSystem(world, self.bus, self.inventory, self.rng, model)
        self.ai = CreatureAI(world, self.rng)
        self.rules = RuleSystem(world, self.bus)
        self.bus.subscribe(QuestCompleted, self._on_quest)

    def _on_quest(self, ev: QuestCompleted) -> None:
        if ev.quest_id == MAIN_QUEST:
            self.won = True

    def handle(self, action: Action) -> None:
        hero = self.world.hero
        if action is Action.TOGGLE_FREEZE:
            self.frozen = not self.frozen
            return
        if self.frozen:
            return
        match action:
            case Action.ROTATE_LEFT:
                self.movement.rotate_camera(-1)
            case Action.ROTATE_RIGHT:
                self.movement.rotate_camera(1)
            case Action.PICK_UP:
                self.inventory.pick_up()
            case Action.DROP:
                self.inventory.drop()
            case Action.THRUST:
                self.combat.thrust()
            case Action.TOGGLE_AUTORUN:
                hero.autorun = not hero.autorun
            case Action.SAVE:
                save_game(self.world, self.save_dir)
                self.bus.publish(Message("GAME SAVED"))
            case Action.LOAD:
                try:
                    load_game(self.world, self.save_dir)
                    self.bus.publish(Message("GAME RESTORED"))
                except FileNotFoundError:
                    self.bus.publish(Message("NO SAVED GAME"))
            case a if a in SELECT_ACTIONS:
                self.inventory.select(SELECT_ACTIONS.index(a))

    def step(self, dt: float, inp: InputState) -> None:
        for action in inp.pressed:
            self.handle(action)
        if self.frozen or self.won:
            return
        self.movement.update(dt, inp.walk_dir)
        self.ai.update(dt)
        self.combat.update(dt)


class App:
    """Window, fixed-timestep loop and presentation."""

    def __init__(self, map_path: Path | None = None, asset_dir: Path | None = None,
                 seed: int | None = None, combat: str = "rpg") -> None:
        pygame.init()
        pygame.display.set_caption(config.TITLE)
        self.window = pygame.display.set_mode(
            (config.LOGICAL_W * config.SCALE, config.LOGICAL_H * config.SCALE))
        self.canvas = pygame.Surface((config.LOGICAL_W, config.LOGICAL_H))
        self.clock = pygame.time.Clock()
        self.sim = Simulation(load_world(map_path), seed, combat=combat)
        self.input = InputMapper()
        assets = asset_dir or Path("assets")
        bank = SpriteBank(assets)
        # The original-style stage when both the art and the map come from
        # the player's TAP; otherwise the perspective renderer.
        self.renderer = (stage.StageRenderer(bank, assets)
                         if stage.available(assets) and self.sim.world.scenery
                         else WorldRenderer(bank))
        charset = assets / "charset.png"   # the original font, if extracted
        self.hud = Hud(self.sim.bus, CharsetFont(charset) if charset.exists() else None)
        self.sim.bus.publish(Message("CUCHULAINN AWAKES AT THE GATEWAY"))

    def run(self) -> None:
        dt = 1.0 / config.FPS
        while True:
            inp = self.input.poll()
            if inp.quit or Action.QUIT in inp.pressed:
                break
            self.sim.step(dt, inp)
            self.hud.update(dt)
            self.draw()
            self.clock.tick(config.FPS)
        pygame.quit()

    def draw(self) -> None:
        self.renderer.draw(self.canvas, self.sim.world)
        self.hud.draw(self.canvas, self.sim.world)
        if self.sim.frozen or self.sim.won:
            self._banner("THE SEAL IS WHOLE. TIR NA NOG IS FREE" if self.sim.won else "FROZEN")
        pygame.transform.scale(self.canvas, self.window.get_size(), self.window)
        pygame.display.flip()

    def _banner(self, text: str) -> None:
        img = self.hud.font.render(text, config.SPECTRUM["bright_yellow"])
        r = img.get_rect(center=(config.LOGICAL_W // 2, 30))
        self.canvas.fill(config.SPECTRUM["black"], r.inflate(6, 4))
        self.canvas.blit(img, r)
