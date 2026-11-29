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
