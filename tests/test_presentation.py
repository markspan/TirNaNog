"""Sound and status-panel details that follow the original."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

from test_sidhe import make, run

from tirnanog.audio import DROP, PICK_UP, WARNING, square_wave
from tirnanog.config import DEFAULT, ORIGINAL_TIMING
from tirnanog.events import SidheWarning
from tirnanog.geometry import Facing, Vec2
from tirnanog.render.hud import compass_layout


def test_beeps_follow_the_rom_beeper_formula():
    # HL = 437500 / f - 30.125 and DE = f * t (ROM BEEPER, 0x03B5)
    assert round(WARNING.frequency) == 599 and round(WARNING.duration * 1000, 1) == 8.3
    assert PICK_UP.frequency < WARNING.frequency < DROP.frequency
    wave = square_wave(WARNING, 44100, 2, 0.5)
    assert len(wave) == 2 * round(WARNING.duration * 44100)
    assert max(wave) == -min(wave) == int(32767 * 0.5)


def test_the_sidhe_warning_comes_with_a_beep_event():
    sim, said = make()
    beeps: list[SidheWarning] = []
    sim.bus.subscribe(SidheWarning, beeps.append)
    sim.world.hero.pos = Vec2(5, 8)
    run(sim, 40, until="SIDHE!", said=said)
    assert beeps == [SidheWarning("s")]


def test_compass_turns_with_the_view():
    assert compass_layout(Facing.NORTH)[Facing.NORTH] == (0, -1)       # ahead is up
    east = compass_layout(Facing.EAST)
    assert east[Facing.EAST] == (0, -1) and east[Facing.SOUTH] == (1, 0)
    assert east[Facing.NORTH] == (-1, 0) and east[Facing.WEST] == (0, 1)


def test_the_backdrop_animates_once_per_game_loop_however_often_it_is_drawn():
    from tirnanog.render.backdrop import Backdrop
    sky = Backdrop()
    for i in range(50):                                 # 50 draws within one loop
        sky.update(Facing.EAST, None, 0.0, i * 0.001)
    assert sky.frame == 0 and sky._clouds == 0
    sky.update(Facing.EAST, None, 0.0, 1.0)             # a second: 12.5 loops
    assert sky.frame == 12 and sky._clouds == -12


def test_the_road_stays_on_screen_while_the_hero_walks_to_a_door():
    from tirnanog.world.loader import world_from_dict
    w = world_from_dict({"gateway": {"pos": [0, 0], "facing": "N"},
                         "paths": [[[-5, 0], [5, 0]], [[100, -5], [100, 5]]],
                         "doors": [{"id": "d", "pos": [5, 0], "direction": "E",
                                    "target": [100, 0]}]})
    w.hero.pos = Vec2(5.3, 0)                           # past the road's end, on the door's stub
    assert w.road_anchor() == Vec2(5, 0)
    w.hero.pos = Vec2(2, 0)
    assert w.road_anchor() == Vec2(2, 0)


def test_the_map_shows_the_heros_place_and_follows_him():
    import pygame

    from tirnanog.render.fonts import BitmapFont
    from tirnanog.render.mapview import HERO_COLOUR, MapView, places
    from tirnanog.world.loader import world_from_dict
    w = world_from_dict({"gateway": {"pos": [0, 0], "facing": "N"},
                         "paths": [[[-5, 0], [5, 0]], [[0, 0], [0, 5]], [[100, -5], [100, 5]]],
                         "regions": [{"name": "OUT", "rect": [-6, -1, 6, 6]},
                                     {"name": "CAVE", "rect": [99, -6, 101, 6], "style": {"bg": 2}}],
                         "doors": [{"id": "d", "pos": [5, 0], "direction": "E", "target": [100, 0]}]})
    assert len(places(w)) == 2                          # outside, and the cave behind the door
    view = MapView(BitmapFont())
    assert [r.name for r in view.place_of(w).regions] == ["OUT"]
    surf = pygame.Surface((300, 300))
    view.draw(surf, w)
    yellow = sum(surf.get_at((x, y))[:3] == HERO_COLOUR for x in range(300) for y in range(300))
    w.hero.pos = Vec2(100, 2)                           # through the door: the cave alone
    assert [r.name for r in view.place_of(w).regions] == ["CAVE"]
    view.draw(surf, w)
    assert yellow > 0


def test_the_map_knows_only_what_has_been_on_screen():
    from tirnanog.game import Simulation
    from tirnanog.input import Action, InputState
    from tirnanog.systems.exploration import grid
    from tirnanog.world.loader import world_from_dict
    w = world_from_dict({"gateway": {"pos": [0, 0], "facing": "N"},
                         "paths": [[[-10, 0], [10, 0]], [[0, 0], [0, 5]], [[100, -5], [100, 5]]],
                         "regions": [{"name": "OUT", "rect": [-11, -1, 11, 6]},
                                     {"name": "CAVE", "rect": [99, -6, 101, 6]}],
                         "doors": [{"id": "d", "pos": [10, 0], "direction": "E", "target": [100, 0]},
                                   {"id": "h", "pos": [-10, 0], "direction": "W",
                                    "target": [100, 0], "visible": False}]})
    sim = Simulation(w, seed=0, settings=ORIGINAL_TIMING)
    sim.step(0.02, InputState())
    assert grid(Vec2(4, 0)) in w.seen_roads and grid(Vec2(-4, 0)) in w.seen_roads
    assert grid(Vec2(5, 0)) not in w.seen_roads                   # off the screen
    assert grid(Vec2(0, 0.5)) in w.seen_roads                     # the side road's wedge ...
    assert grid(Vec2(0, 1)) not in w.seen_roads                   # ... and no further
    assert w.seen_areas == {"OUT"} and not w.seen_doors
    for _ in range(200):                                          # 6 units: the end shows
        sim.step(0.02, InputState(held={Action.WALK_LEFT}))
    assert w.hero.pos.x < -6 and grid(Vec2(-10, 0)) in w.seen_roads
    assert not w.seen_doors                                       # the hidden door stays hidden


def test_the_comma_key_asks_for_the_whole_map():
    import pygame

    from tirnanog.input import Action, InputMapper
    pygame.display.init()
    pygame.display.set_mode((8, 8))
    mapper = InputMapper()
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_m, mod=0))
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_COMMA, mod=0))
    assert mapper.poll().pressed == [Action.MAP, Action.MAP_ALL]



def test_areas_that_border_each_other_make_one_map():
    from tirnanog.render.mapview import places
    from tirnanog.world.loader import world_from_dict
    w = world_from_dict({"gateway": {"pos": [1, 5], "facing": "N"},
                         "paths": [[[1, 5], [9, 5]], [[11, 5], [19, 5]], [[1, 15], [9, 15]],
                                   [[31, 5], [39, 5]]],
                         "regions": [{"name": "A", "rect": [0, 0, 10, 10]},
                                     {"name": "B", "rect": [10, 0, 20, 10]},       # beside A
                                     {"name": "C", "rect": [0, 10, 10, 20]},       # above A
                                     {"name": "D", "rect": [20, 10, 30, 20]},      # a corner only
                                     {"name": "E", "rect": [30, 0, 40, 10]}]})     # apart
    found = {tuple(sorted(r.name for r in p.regions)): len(p.segments) for p in places(w)}
    assert found == {("A", "B", "C"): 3, ("D",): 0, ("E",): 1}


def test_road_seen_while_walking_is_added_to_the_map_as_a_redraw_would_show_it():
    import pygame

    from tirnanog.game import Simulation
    from tirnanog.input import Action, InputState
    from tirnanog.render.fonts import BitmapFont
    from tirnanog.render.mapview import MapView
    from tirnanog.world.loader import world_from_dict
    w = world_from_dict({"gateway": {"pos": [0, 0], "facing": "N"},
                         "paths": [[[-10, 0], [20, 0]], [[5, -5], [5, 5]], [[12, 0], [12, 6]]],
                         "regions": [{"name": "OUT", "rect": [-11, -6, 21, 7]}]})
    sim, live = Simulation(w, seed=0, settings=ORIGINAL_TIMING), MapView(BitmapFont())
    surf = pygame.Surface((240, 160))
    for _ in range(400):
        sim.step(0.02, InputState(held={Action.WALK_RIGHT}))
        live.draw(surf, w)
    full = pygame.Surface(surf.get_size())
    MapView(BitmapFont()).draw(full, w)
    assert pygame.image.tobytes(surf, "RGB") == pygame.image.tobytes(full, "RGB")


ASSETS = Path(".tnn_cache/assets")
ORIGINAL = Path(".tnn_cache/original_world.json")


@pytest.mark.skipif(not (ASSETS / "manifest.json").exists() or not ORIGINAL.exists(),
                    reason="needs the art and map extracted from your TAP")
def test_a_thrust_holds_the_selected_object_out_in_front():
    import pygame

    from tirnanog.game import Simulation
    from tirnanog.input import Action, InputState
    from tirnanog.render.sprites import SpriteBank
    from tirnanog.render.stage import STAGE_Y, THRUST_RIGHT_X, THRUST_ROW, StageRenderer
    from tirnanog.world.loader import load_world
    w = load_world(ORIGINAL)
    sim, stage = Simulation(w, seed=0), StageRenderer(SpriteBank(ASSETS), ASSETS)
    sword = next(i for i in w.items.values() if i.name == "SWORD" and i.pos is not None)
    w.hero.pos, w.hero.camera, w.hero.heading = sword.pos, Facing.NORTH, Facing.EAST
    surf = pygame.Surface((256, 192))
    box = pygame.Rect(THRUST_RIGHT_X, STAGE_Y + THRUST_ROW - 16, 24, 16)

    def ink() -> bytes:
        stage.draw(surf, w)
        return pygame.image.tobytes(surf.subsurface(box), "RGB")

    sim.handle(Action.PICK_UP)
    still = ink()
    sim.handle(Action.THRUST)
    sim.step(0.02, InputState())
    assert ink() != still                               # the sword is out
    sim.step(DEFAULT.hero.thrust_time + 0.04, InputState())
    assert ink() == still                               # and put away again
