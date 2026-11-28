"""Tests for rule-driven puzzles, protections, guards and RPG combat."""

from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pytest

from tirnanog.config import Action
from tirnanog.game import Simulation
from tirnanog.geometry import Facing, Vec2
from tirnanog.input import InputState
from tirnanog.systems.combat import RpgModel, elo_p
from tirnanog.world.loader import world_from_dict

BASE = {
    "gateway": {"pos": [0, 0], "facing": "N"},
    "paths": [[[-10, 0], [10, 0]]],
    "regions": [{"name": "Forest of Cern", "rect": [-10, -1, 0, 1]}],
}


def make(**extra) -> Simulation:
    return Simulation(world_from_dict({**BASE, **extra}), seed=0)


def test_elo_win_raises_next_win_probability():
    s = make(creatures=[{"id": "s", "name": "SIDHE", "pos": [1, 0], "rating": 1200}])
    model, foe = RpgModel(), s.world.creatures["s"]
    p1 = model.p_daunt(s.world, foe, attack=1)
    model.on_win(s.world, p1)
    p2 = model.p_daunt(s.world, foe, attack=1)
    assert p2 > p1
    assert s.world.hero.victories == 1


def test_upset_victory_gains_more_rating():
    gain_vs = lambda r: 32 * (1 - elo_p(1000, r))
    assert gain_vs(1400) > gain_vs(800)


def test_dig_rule_reveals_hidden_item():
    s = make(items=[{"id": "spade", "name": "SPADE", "pos": [3, 0]},
                    {"id": "hammer", "name": "CALUMS HAMMER"}],
             rules=[{"id": "dig", "item": "spade", "at": [3, 0], "radius": 0.2,
                     "consume": True, "reveal": ["hammer"]}])
    s.world.hero.pos = Vec2(3, 0)
    s.handle(Action.PICK_UP)
    s.handle(Action.DROP)
    assert s.world.items["hammer"].pos == Vec2(3, 0)
    assert s.world.items["spade"].pos is None


def test_regional_protection_only_applies_in_region():
    s = make(items=[{"id": "harp", "name": "HARP", "pos": [0, 0],
                     "protects": [{"tag": "sidhe", "region": "Forest of Cern"}]}],
             creatures=[{"id": "s", "name": "SIDHE", "pos": [0, 0], "tags": ["sidhe"]}])
    s.handle(Action.PICK_UP)
    foe = s.world.creatures["s"]
    s.world.hero.pos = Vec2(-5, 0)
    assert s.world.hero_protected_from(foe)
    s.world.hero.pos = Vec2(5, 0)
    assert not s.world.hero_protected_from(foe)


def test_guard_blocks_until_protected():
    s = make(items=[{"id": "daisy", "name": "DAISY", "pos": [-2, 0],
                     "protects": [{"tag": "serpent"}]}],
             creatures=[{"id": "n", "name": "NATHAIR", "pos": [4, 0], "speed": 0,
                         "guard": True, "hostile": False, "tags": ["serpent"]}])
    s.step(5.0, InputState(held={Action.WALK_RIGHT}))
    assert s.world.hero.pos.x < 4
    s.world.hero.pos = Vec2(-2, 0)
    s.handle(Action.PICK_UP)
    s.step(5.0, InputState(held={Action.WALK_RIGHT}))
    assert s.world.hero.pos.x == 10


TAP = os.environ.get("TNN_TAP")


@pytest.mark.skipif(not TAP, reason="set TNN_TAP to your TIRNANOG.TAP to run")
def test_extractor_reads_known_objects():
    import sys
    sys.path.insert(0, str(Path(__file__).parents[1] / "tools"))
    from extract_tnn import extract, load_memory
    data = extract(load_memory(Path(TAP)))
    by_name = {l["name"]: [o["name"] for o in l["objects"]] for l in data["locations"]}
    assert "daisy" in by_name["glasmarsh"]
    assert "honeycomb" in by_name["dun dhomnuil"]
