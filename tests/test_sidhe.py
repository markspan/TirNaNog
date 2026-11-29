"""The original's Sidhe: one per area, hunting the hero along the roads."""

from __future__ import annotations

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

from tirnanog.config import DEFAULT
from tirnanog.input import Action
from tirnanog.events import Message
from tirnanog.game import Simulation
from tirnanog.geometry import Facing, Vec2
from tirnanog.input import InputState
from tirnanog.world.loader import world_from_dict

# A plain with a main road and two side roads north; a second area east.
WORLD = {
    "gateway": {"pos": [0, 0], "facing": "N"},
    "paths": [[[-10, 0], [30, 0]], [[5, 0], [5, 8]], [[-5, 0], [-5, 8]]],
    "regions": [{"name": "PLAIN", "rect": [-10, -1, 10, 9]},
                {"name": "EAST", "rect": [10.5, -1, 30, 1]}],
    "creatures": [{"id": "s", "name": "SIDHE", "pos": [-5, 8], "heading": "S", "hunts": True}],
}


def make() -> tuple[Simulation, list[str]]:
    sim = Simulation(world_from_dict(WORLD), seed=0)
    said: list[str] = []
    sim.bus.subscribe(Message, lambda m: said.append(m.text))
    return sim, said


def run(sim: Simulation, seconds: float, until: str | None = None,
        said: list[str] | None = None) -> None:
    """Step only the Sidhe for ``seconds``, or until ``until`` is said."""
    for _ in range(int(seconds / 0.02)):
        sim.sidhe.update(0.02)
        if until and said and until in said:
            return


def test_sidhe_walks_the_roads_to_the_hero_and_kills_him():
    sim, said = make()
    sidhe = sim.world.creatures["s"]
    assert sidhe.home == "PLAIN" and DEFAULT.sidhe_speed == DEFAULT.hero.speed / 2
    sim.world.hero.pos = Vec2(5, 8)            # up the other side road
    died = "YOUR SHADE FADES... AND REFORMS AT THE GATEWAY"
    run(sim, 40, until=died, said=said)
    assert said == ["SIDHE!", died]             # warned once on the way in
    assert sidhe.pos.distance(Vec2(5, 8)) < DEFAULT.sidhe.touch_distance
    sim.step(DEFAULT.respawn_time, InputState())
    assert sim.world.hero.pos == sim.world.gateway


def test_sidhe_waits_while_the_hero_is_in_another_area():
    sim, _ = make()
    sidhe = sim.world.creatures["s"]
    sim.world.hero.pos = Vec2(20, 0)
    run(sim, 10)
    assert sidhe.pos == Vec2(-5, 8)


def setup(power: int) -> Simulation:
    """Hero at 0 facing east with weapon power ``power``; the Sidhe on his
    road comes at him from the east. He is reborn at the gateway, -8."""
    data = {**WORLD, "gateway": {"pos": [-8, 0], "facing": "N"},
            "items": [{"id": f"w{k}", "name": "SWORD", "pos": [-8, 0], "power": 1}
                      for k in range(power)]}
    sim = Simulation(world_from_dict(data), seed=0)
    for _ in range(power):
        sim.handle(Action.PICK_UP)
    hero, sidhe = sim.world.hero, sim.world.creatures["s"]
    hero.pos, hero.heading = Vec2(0, 0), Facing.EAST
    sidhe.pos, sidhe.heading = Vec2(3, 0), Facing.WEST
    return sim


def test_thrust_with_power_two_makes_the_sidhe_vanish_and_return():
    sim = setup(power=2)
    hero, sidhe = sim.world.hero, sim.world.creatures["s"]
    while sidhe.pos.x > 1.2:                    # wait until it is in the window
        sim.step(0.02, InputState())
    sim.handle(Action.THRUST)
    sim.step(0.02, InputState())
    assert not sidhe.present
    spot = sidhe.pos
    sim.step(DEFAULT.sidhe.vanish_time / 2, InputState())
    assert sidhe.pos == spot and hero.pos == Vec2(0, 0)    # gone, harmless
    sim.step(DEFAULT.sidhe.vanish_time, InputState())
    assert sidhe.present


def test_thrust_with_power_one_does_nothing_and_the_touch_kills():
    sim = setup(power=1)
    hero, sidhe = sim.world.hero, sim.world.creatures["s"]
    while sidhe.pos.x > 1.2:
        sim.step(0.02, InputState())
    sim.handle(Action.THRUST)
    sim.step(0.02, InputState())
    assert sidhe.present
    for _ in range(100):
        sim.step(0.02, InputState())
    sim.step(DEFAULT.respawn_time, InputState())
    assert hero.pos == sim.world.gateway and not hero.pockets
    assert sim.world.items["w0"].pos == Vec2(0, 0)          # dropped where he died


def test_sidhe_keeps_walking_when_no_road_leads_to_the_hero():
    # A road piece of its own in the PLAIN, joined to nothing: the router
    # finds no route, so the original's rule (towards his side) takes over.
    data = {**WORLD, "paths": WORLD["paths"] + [[[-8, 5], [-8, 7]], [[-8, 7], [-6, 7]]],
            "creatures": [{"id": "s", "name": "SIDHE", "pos": [-8, 5], "heading": "S",
                           "hunts": True}]}
    sim = Simulation(world_from_dict(data), seed=0)
    sim.world.hero.pos = Vec2(5, 0)
    sidhe = sim.world.creatures["s"]
    for _ in range(5):                          # it never stands still for a second
        before = sidhe.pos
        run(sim, 1.0)
        assert sidhe.pos != before


def test_the_forest_sidhe_leads_a_hero_with_the_harp_instead_of_killing_him():
    data = {**WORLD, "items": [{"id": "harp", "name": "HARP", "pos": [5, 8], "tags": ["charm"]}],
            "creatures": [{"id": "s", "name": "SIDHE", "pos": [-5, 8], "heading": "S",
                           "hunts": True, "leads": {"charm": "charm", "to": [-5, 4],
                                                    "restart": [-5, 8]}}]}
    sim = Simulation(world_from_dict(data), seed=0)
    said: list[str] = []
    sim.bus.subscribe(Message, lambda m: said.append(m.text))
    sim.world.hero.pos = Vec2(5, 8)
    sim.handle(Action.PICK_UP)
    sidhe = sim.world.creatures["s"]
    for _ in range(int(90 / 0.02)):
        sim.step(0.02, InputState())
        if sidhe.leading:
            break
    assert sidhe.leading and not sim.world.hero.busy        # touched him, no harm
    for _ in range(int(90 / 0.02)):
        sim.step(0.02, InputState())
        if not sidhe.leading:
            break
    assert not sidhe.leading and sidhe.pos == Vec2(-5, 8)  # led to its spot, starts again
    assert "YOUR SHADE FADES... AND REFORMS AT THE GATEWAY" not in said


def test_sidhe_roams_its_area_while_the_hero_lies_dead():
    sim, said = make()
    sidhe = sim.world.creatures["s"]
    sim.world.hero.pos = Vec2(5, 8)
    run(sim, 40, until="YOUR SHADE FADES... AND REFORMS AT THE GATEWAY", said=said)
    remains = sim.world.hero.pos
    seen, turns, last = set(), 0, sidhe.heading
    for _ in range(int(DEFAULT.respawn_time / 0.02) - 5):
        sim.sidhe.update(0.02)
        sim.combat.update(0.02)
        seen.add((round(sidhe.pos.x), round(sidhe.pos.y)))
        turns += sidhe.heading != last
        last = sidhe.heading
    assert sim.world.hero.pos == remains                # still lying there
    assert len(seen) >= 4 and turns < 8                 # walking about, not jittering
    assert sidhe.pos.distance(remains) > 1
