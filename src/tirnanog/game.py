"""Composition root: wires world, systems, input and rendering together.

:class:`Simulation` is the headless game (no window), which makes it
testable and scriptable. :class:`App` adds the window, the main loop and
drawing.
"""

from __future__ import annotations

import random
import time
from pathlib import Path

import pygame

from .audio import Beeper
from .config import DEFAULT, Settings
from .events import EventBus, Message, QuestCompleted
from .geometry import Facing, Vec2
from .input import SELECT_ACTIONS, Action, InputMapper, InputState
from .render import stage
from .render.fonts import BitmapFont, CharsetFont, Font
from .render.hud import Hud
from .render.mapview import MapView
from .render.palette import SPECTRUM
from .render.perspective import PerspectiveRenderer
from .render.sprites import SpriteBank
from .save import load_game, save_game
from .systems.actions import ActionSystem
from .systems.ai import CreatureAI
from .systems.combat import MODELS, CombatSystem
from .systems.exploration import ExplorationSystem
from .systems.inventory import InventorySystem
from .systems.movement import MovementSystem
from .systems.rules import MAIN_QUEST, RuleSystem
from .systems.sidhe import SidheSystem
from .systems.traps import TrapSystem
from .world.loader import load_world
from .world.model import World


class Simulation:
    """All game rules, advanced by :meth:`step`. Owns no window.

    ``seed`` makes runs reproducible, ``combat`` picks the fight model for
    ordinary creatures (see :data:`~tirnanog.systems.combat.MODELS`) and
    ``settings`` every tunable number.
    """

    def __init__(self, world: World, seed: int | None = None,
                 save_dir: Path = Path("saves"), combat: str = "rpg",
                 settings: Settings = DEFAULT) -> None:
        """Wire the systems to ``world`` and one event bus."""
        self.world = world
        self.settings = settings
        self.bus = EventBus()
        self.rng = random.Random(seed)
        self.save_dir = save_dir
        self.frozen = False
        self.won = False

        self.inventory = InventorySystem(world, self.bus, settings)
        self.movement = MovementSystem(world, self.bus, settings)
        self.ai = CreatureAI(world, self.rng, settings)
        self.sidhe = SidheSystem(world, self.bus, settings, self.rng)
        self.combat = CombatSystem(world, self.bus, self.inventory, self.rng,
                                   MODELS[combat](settings.elo), settings)
        self.rules = RuleSystem(world, self.bus, settings)
        self.traps = TrapSystem(world, self.bus, self.inventory, settings)
        self.actions = ActionSystem(world, self.bus, settings)
        self.exploration = ExplorationSystem(world)
        self.bus.subscribe(QuestCompleted, self._on_quest)

    def place_hero(self, pos: Vec2, camera: Facing | None = None) -> None:
        """Start the hero at the road point nearest ``pos`` (the level
        editor's "play from here"). ``camera`` defaults to one that lets
        him walk along the road there."""
        hero = self.world.hero
        hero.pos = (self.world.paths.nearest_point(pos) or pos).snapped()
        if camera is None:
            along_x = self.world.paths.travel_limit(hero.pos, Facing.EAST) > 0 or                 self.world.paths.travel_limit(hero.pos, Facing.WEST) > 0
            camera = Facing.NORTH if along_x else Facing.EAST
        hero.camera, hero.heading = camera, camera.right

    def _on_quest(self, ev: QuestCompleted) -> None:
        """Winning the main quest ends the game."""
        if ev.quest_id == MAIN_QUEST:
            self.won = True

    def handle(self, action: Action) -> None:
        """Carry out a one-off player action (walking is in :meth:`step`)."""
        if action is Action.TOGGLE_FREEZE:
            self.frozen = not self.frozen
            return
        if self.frozen:
            return
        if self.world.hero.busy and action not in (Action.SAVE, Action.LOAD):
            return                              # caught or dead: no control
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
                self.world.hero.autorun = not self.world.hero.autorun
            case Action.SAVE:
                save_game(self.world, self.save_dir)
                self.bus.publish(Message("GAME SAVED"))
            case Action.LOAD:
                self._load()
            case a if a in SELECT_ACTIONS:
                self.inventory.select(SELECT_ACTIONS.index(a))

    def _load(self) -> None:
        """Restore the saved game, if there is one."""
        try:
            load_game(self.world, self.save_dir)
            self.bus.publish(Message("GAME RESTORED"))
        except FileNotFoundError:
            self.bus.publish(Message("NO SAVED GAME"))

    def step(self, dt: float, inp: InputState) -> None:
        """Advance the game by ``dt`` seconds of play with input ``inp``.

        Order matters: the Sidhe judge a thrust before combat counts its
        time down; the trap state is counted before the actions look at it.
        """
        for action in inp.pressed:
            self.handle(action)
        if self.frozen or self.won:
            return
        self.movement.update(dt, inp.walk_dir)
        self.ai.update(dt)
        self.sidhe.update(dt)
        self.combat.update(dt)
        self.traps.update(dt)
        self.actions.update(dt)
        self.exploration.update()


def make_renderer(world: World, assets: Path, bank: SpriteBank):
    """The original-style stage when both the art and the map come from
    the player's TAP; otherwise the perspective renderer."""
    if stage.available(assets) and world.scenery:
        return stage.StageRenderer(bank, assets)
    return PerspectiveRenderer(bank)


def make_font(assets: Path) -> Font:
    """The original font if it was extracted, else the built-in one."""
    charset = assets / "charset.png"
    return CharsetFont(charset) if charset.exists() else BitmapFont()


class App:
    """The window, the fixed-timestep loop and presentation."""

    def __init__(self, map_path: Path | None = None, asset_dir: Path | None = None,
                 seed: int | None = None, combat: str = "rpg",
                 settings: Settings = DEFAULT, start: Vec2 | None = None,
                 camera: Facing | None = None) -> None:
        """Open the window and load the map, art and font. ``start`` puts
        the hero on the road nearest that point instead of the gateway."""
        display = settings.display
        self.display = display
        pygame.init()
        pygame.display.set_caption(display.title)
        self.window = pygame.display.set_mode(
            (display.width * display.scale, display.height * display.scale))
        self.canvas = pygame.Surface((display.width, display.height))
        self.clock = pygame.time.Clock()
        self.sim = Simulation(load_world(map_path), seed, combat=combat, settings=settings)
        if start is not None:
            self.sim.place_hero(start, camera)
        self.input = InputMapper()
        assets = asset_dir or Path("assets")
        self.renderer = make_renderer(self.sim.world, assets, SpriteBank(assets))
        self.hud = Hud(self.sim.bus, make_font(assets), settings)
        self.beeper = Beeper(self.sim.bus, settings.audio)
        self.main_window = pygame.Window.from_display_module()
        self.map_settings = settings.map_window
        self.map_view = MapView(self.hud.font, settings.map_window)
        self.map_window: pygame.Window | None = None
        self.sim.bus.publish(Message("CUCHULAINN AWAKES AT THE GATEWAY"))

    def run(self) -> None:
        """Play until the window closes or the player quits.

        The game advances in fixed steps of 1 / fps by the real time that
        has passed, so a slow frame (a busy screen, the map redrawing)
        never slows the game down; key presses act once, on the next
        step."""
        dt = 1.0 / self.display.fps
        behind, last, pending = 0.0, time.perf_counter(), []
        while True:
            inp = self.input.poll()
            closed = {w.id for w in inp.closed}
            if inp.quit or Action.QUIT in inp.pressed or self.main_window.id in closed:
                break
            if self.map_window and self.map_window.id in closed:
                self.toggle_map()
            if Action.MAP in inp.pressed:
                self.toggle_map()
            if Action.MAP_ALL in inp.pressed:
                self.toggle_map(reveal_all=True)
            now = time.perf_counter()
            behind = min(behind + now - last, self.display.max_catch_up)
            last = now
            pending += inp.pressed
            while behind >= dt:
                self.sim.step(dt, InputState(pressed=pending, held=inp.held))
                self.hud.update(dt)
                pending, behind = [], behind - dt
            self.draw()
            self.clock.tick(self.display.fps)
        pygame.quit()

    def draw(self) -> None:
        """Draw one frame and show it, scaled up to the window."""
        self.renderer.draw(self.canvas, self.sim.world)
        self.hud.draw(self.canvas, self.sim.world)
        if self.sim.frozen or self.sim.won:
            self._banner("THE SEAL IS WHOLE. TIR NA NOG IS FREE" if self.sim.won else "FROZEN")
        pygame.transform.scale(self.canvas, self.window.get_size(), self.window)
        pygame.display.flip()
        if self.map_window is not None:
            self.map_view.draw(self.map_window.get_surface(), self.sim.world)
            self.map_window.flip()

    def toggle_map(self, reveal_all: bool = False) -> None:
        """Open the live map in a window of its own, or close it. With
        ``reveal_all`` (the comma key, for testing) it shows everything; an open
        map showing only what was seen switches to everything instead."""
        if self.map_window is not None and reveal_all and not self.map_view.reveal_all:
            self.map_view.reveal_all = True
            return
        if self.map_window is not None:
            self.map_window.destroy()
            self.map_window = None
            return
        self.map_view.reveal_all = reveal_all or self.map_settings.reveal_all
        s = self.map_settings
        self.map_window = pygame.Window(s.title, (s.width, s.height), resizable=True,
                                        position=self._beside_game(s.width))
        self.main_window.focus()                # keep the keys on the game

    def _beside_game(self, width: int) -> tuple[int, int]:
        """Where the map window goes: right of the game window, or left
        of it if the screen has no room on the right, so the game (which
        keeps the keys, and so stays in front) never hides it."""
        x, y = self.main_window.position
        w, _ = self.main_window.size
        gap = self.map_settings.gap
        screen_w = pygame.display.get_desktop_sizes()[0][0]
        if x + w + gap + width > screen_w and x - gap - width >= 0:
            return (x - gap - width, y)
        return (x + w + gap, y)

    def _banner(self, text: str) -> None:
        """A message across the top of the play area."""
        img = self.hud.font.render(text, SPECTRUM["bright_yellow"])
        r = img.get_rect(center=(self.display.width // 2, 30))
        self.canvas.fill(SPECTRUM["black"], r.inflate(6, 4))
        self.canvas.blit(img, r)
