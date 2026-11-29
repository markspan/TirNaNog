"""Sound and status-panel details that follow the original."""

from __future__ import annotations

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

from tirnanog.audio import DROP, PICK_UP, WARNING, square_wave
from tirnanog.events import SidheWarning
from tirnanog.geometry import Facing, Vec2
from tirnanog.render.hud import compass_layout

from test_sidhe import make, run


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
    from tirnanog.render.stage import StageRenderer
    from tirnanog.world.loader import world_from_dict
    from tirnanog.world.paths import PathNetwork
    w = world_from_dict({"gateway": {"pos": [0, 0], "facing": "N"},
                         "paths": [[[-5, 0], [5, 0]], [[100, -5], [100, 5]]],
                         "doors": [{"id": "d", "pos": [5, 0], "direction": "E",
                                    "target": [100, 0]}]})
    roads = PathNetwork(w.segments)
    w.hero.pos = Vec2(5.3, 0)                           # past the road's end, on the door's stub
    assert StageRenderer._road_anchor(w, roads) == Vec2(5, 0)
    w.hero.pos = Vec2(2, 0)
    assert StageRenderer._road_anchor(w, roads) == Vec2(2, 0)
