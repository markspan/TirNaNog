"""The original's actions: cave wights, faces, the Olc weed, the Nathair,
digging, the Altar of the Seal, cave faces, the torc and the oracle."""

from __future__ import annotations

import os
from dataclasses import replace

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

from tirnanog.config import DEFAULT, ORIGINAL_SPEED, ORIGINAL_TIMING
from tirnanog.events import Message
from tirnanog.game import Simulation
from tirnanog.geometry import Facing, Vec2
from tirnanog.input import Action, InputState
from tirnanog.world.loader import world_from_dict
from tirnanog.world.model import TRAPPED

LOOP = DEFAULT.loop_time
COMPASS = ["N", "E", "S", "W"]
ZONE = [-1, -1, 30, 1]


def make(actions, items=(), settings=ORIGINAL_TIMING, **extra) -> tuple[Simulation, list[str]]:
    """A road along y = 0 from 0 to 30, the gateway at 0, played at the
    original's walking speed unless ``settings`` says otherwise."""
    data = {"gateway": {"pos": [0, 0], "facing": "N"}, "paths": [[[0, 0], [30, 0]]],
            "regions": [{"name": "PLAIN", "rect": [-1, -1, 31, 1]}],
            "items": list(items), "actions": actions, **extra}
    sim = Simulation(world_from_dict(data), seed=0, settings=settings)
    said: list[str] = []
    sim.bus.subscribe(Message, lambda m: said.append(m.text))
    return sim, said


def walk(sim: Simulation, to_x: float, limit: float = 30.0) -> None:
    """Walk the hero along the road (camera north) until he reaches ``to_x``."""
    hero = sim.world.hero
    held = {Action.WALK_RIGHT if to_x > hero.pos.x else Action.WALK_LEFT}
    t = 0.0
    while abs(hero.pos.x - to_x) > 0.02 and t < limit and not hero.busy:
        sim.step(0.02, InputState(held=held))
        t += 0.02


def wait(sim: Simulation, seconds: float) -> None:
    """Let the game run without input."""
    for _ in range(round(seconds / 0.02)):
        sim.step(0.02, InputState())


# ------------------------------------------------------------ cave wight
WIGHT = {"id": "w", "kind": "wight", "pos": [10, 0], "zone": ZONE, "compass": COMPASS,
         "wakes": [12, 0], "bars": [11.875, 0], "ward_gfx": 0x2A}
STICK = {"id": "stick", "name": "STICK", "pos": [1, 0], "gfx": 0x70}
RUBY = {"id": "ruby", "name": "RUBY", "pos": [1, 0], "gfx": 0x2A}


def test_wight_wakes_past_the_ashes_and_bars_the_way_back():
    sim, _ = make([WIGHT], [STICK])
    hero, wight = sim.world.hero, sim.world.actions[0]
    hero.pos = Vec2(1, 0)
    sim.handle(Action.PICK_UP)
    walk(sim, 11.5)
    assert not wight.state.get("sprites")              # asleep: nothing to see
    walk(sim, 13)
    wait(sim, 6 * LOOP)
    assert wight.state["state"] == 2 and wight.state["sprites"]     # risen
    walk(sim, 5)                                        # going back ...
    assert hero.trap >= TRAPPED                         # ... caught at its spot
    wait(sim, 2.0)
    assert hero.trap == 0 and not hero.pockets
    assert sim.world.items["stick"].pos.x > 11.8        # dropped where he was caught
    assert hero.pos.x >= 11.875 + 5 / 8                 # pushed back the way he came


def test_wight_kills_a_hero_with_nothing_left_to_drop():
    sim, said = make([WIGHT])
    sim.world.hero.pos = Vec2(13, 0)
    wait(sim, 0.1)
    sim.world.actions[0].state.update(state=2, bitmap=0xBC, timer=5)
    walk(sim, 5)
    wait(sim, 1.0)
    assert "YOUR SHADE FADES... AND REFORMS AT THE GATEWAY" in said
    wait(sim, DEFAULT.respawn_time)
    assert sim.world.hero.pos == sim.world.gateway


def test_the_caves_gem_wards_the_wight_off():
    sim, _ = make([WIGHT], [RUBY])
    hero, wight = sim.world.hero, sim.world.actions[0]
    hero.pos = Vec2(1, 0)
    sim.handle(Action.PICK_UP)
    walk(sim, 13)
    wait(sim, 6 * LOOP)
    walk(sim, 5, limit=1.0)
    assert 0 < hero.trap < TRAPPED                      # held a moment, no more
    walk(sim, 5)
    wait(sim, 1.0)
    assert hero.pockets == ["ruby"] and hero.pos.x < 6
    assert wight.state["state"] == 4                    # sunk back into the ashes


# ------------------------------------------------------------ digging
def test_a_tool_dropped_on_the_spot_turns_into_the_treasure():
    spot = {"id": "t", "kind": "treasure", "pos": [8, 0.5], "zone": ZONE, "compass": COMPASS,
            "bitmap": 0x92, "gives": "stone", "say": "FOUND IT"}
    spade = {"id": "spade", "name": "SPADE", "pos": [1, 0], "gfx": 0x6D, "tags": ["tool"]}
    stone = {"id": "stone", "name": "STONE OF FAL", "gfx": 0x92}
    sim, said = make([spot], [spade, stone])
    w = sim.world
    w.hero.pos = Vec2(1, 0)
    sim.handle(Action.PICK_UP)
    w.hero.pos, w.hero.camera = Vec2(8, 0), Facing.EAST        # looking along to it
    wait(sim, 2 * LOOP)
    sim.handle(Action.DROP)
    wait(sim, 2 * LOOP)
    assert w.items["stone"].pos == Vec2(8, 0) and w.items["spade"].pos is None
    assert "FOUND IT" in said


# ------------------------------------------------------------ the Altar
def test_the_altar_takes_its_objects_letter_by_letter_and_then_the_quest_is_won():
    stamps = [{"gfx": 0x67, "letter": "o", "offset": 41}, {"gfx": 0x7F, "letter": "", "offset": 0}]
    altar = {"id": "a", "kind": "seal", "pos": [8, 0.25], "zone": ZONE, "compass": COMPASS,
             "bitmap": 0xC4, "stamps": stamps, "say": "YOU WIN"}
    spear = {"id": "spear", "name": "SPEAR", "pos": [8, 0], "gfx": 0x67}
    hammer = {"id": "hammer", "name": "HAMMER", "pos": [8, 0], "gfx": 0x7F}
    sim, said = make([altar], [spear, hammer])
    w = sim.world
    w.hero.pos = Vec2(8, 0)
    sim.handle(Action.PICK_UP)
    sim.handle(Action.PICK_UP)
    wait(sim, 2 * LOOP)
    sim.handle(Action.SELECT_1)                         # the spear: its letter
    sim.handle(Action.DROP)
    wait(sim, 2 * LOOP)
    assert w.stamps == {0xC4: [("o", 41)]} and not sim.won
    sim.handle(Action.DROP)
    wait(sim, 3 * LOOP)
    assert w.stamps == {0xC4: [("o", 41)]}
    assert sim.won and "YOU WIN" in said


# ------------------------------------------------------------ the torc and the Nathair
NATHAIR = {"id": "n", "kind": "nathair", "pos": [15, 0.5], "zone": ZONE, "compass": COMPASS,
           "bitmap": 0x19, "say": "SNAKE!"}
HALF = {"name": "HALF TORC", "gfx": 0x6F}
TORC = {"id": "torc", "name": "TORC", "gfx": 0x6E, "tags": ["cloak"]}


def test_two_half_torcs_make_the_torc_which_hides_the_hero_from_the_nathair():
    sim, said = make([NATHAIR], [{**HALF, "id": "h1", "pos": [1, 0]},
                                 {**HALF, "id": "h2", "pos": [2, 0]}, TORC],
                     combine={"gfx": 0x6F, "into": "torc"})
    w = sim.world
    w.hero.pos = Vec2(1, 0)
    sim.handle(Action.PICK_UP)
    w.hero.pos = Vec2(2, 0)
    sim.handle(Action.PICK_UP)
    assert w.hero.pockets == ["torc"] and w.hero_cloaked()
    walk(sim, 20)
    assert "SNAKE!" not in said and not w.hero.busy


def test_the_nathair_wakes_and_its_coils_kill():
    sim, said = make([NATHAIR])
    walk(sim, 20)
    assert said[0] == "SNAKE!"
    assert "YOUR SHADE FADES... AND REFORMS AT THE GATEWAY" in said


# ------------------------------------------------------------ faces and the weed
FACE = {"id": "f", "kind": "face", "pos": [8, 0.5], "zone": ZONE, "compass": COMPASS,
        "bitmap": 0xB2}


def test_a_face_catches_a_hero_without_the_book_when_it_shows():
    sim, _ = make([FACE], [STICK])
    w = sim.world
    w.hero.pos = Vec2(1, 0)
    sim.handle(Action.PICK_UP)
    w.hero.pos = Vec2(8.25, 0)
    w.clock = 0.0                                       # frame 0: the face shows
    wait(sim, LOOP)
    assert w.hero.trap >= TRAPPED


def test_the_book_keeps_the_faces_quiet():
    book = {"id": "book", "name": "BOOK", "pos": [1, 0], "tags": ["book"]}
    sim, _ = make([FACE], [book])
    w = sim.world
    w.hero.pos = Vec2(1, 0)
    sim.handle(Action.PICK_UP)
    w.hero.pos = Vec2(8.25, 0)
    w.clock = 0.0
    wait(sim, LOOP)
    assert w.hero.trap == 0 and w.actions[0].state["sprites"]


def test_the_olc_weed_catches_whoever_walks_into_it_while_open():
    weed = {"id": "o", "kind": "weed", "pos": [8, 0.5], "zone": ZONE, "compass": COMPASS,
            "bitmap": 0x5F}
    sim, _ = make([weed], [STICK])
    w = sim.world
    w.hero.pos = Vec2(1, 0)
    sim.handle(Action.PICK_UP)
    w.hero.pos = Vec2(4, 0)
    walk(sim, 9)
    assert w.hero.trap >= TRAPPED


# ------------------------------------------------------------ cave faces
def test_a_cave_face_trades_its_gift_for_the_object_it_wants():
    say = {"name": "FACE!", "ask": "BRING ANTLERS", "greet": "HELLO", "wrong": "NO",
           "thanks": "THANK YOU"}
    face = {"id": "c", "kind": "cave_face", "pos": [8, 0], "zone": ZONE, "compass": COMPASS,
            "wants_gfx": 0x79, "gives": "harp", "say": say}
    antlers = {"id": "antlers", "name": "ANTLERS", "pos": [1, 0], "gfx": 0x79}
    harp = {"id": "harp", "name": "HARP", "gfx": 0x72}
    sim, said = make([face], [STICK, antlers, harp])
    w = sim.world
    w.hero.pos = Vec2(1, 0)
    sim.handle(Action.PICK_UP)
    sim.handle(Action.PICK_UP)
    walk(sim, 8)
    wait(sim, 25 * LOOP)
    assert "FACE!" in said and said[-1] == "BRING ANTLERS"
    sim.handle(Action.SELECT_1)                         # the stick first: wrong
    sim.handle(Action.DROP)
    wait(sim, 2 * LOOP)
    assert said[-1] == "NO"
    sim.handle(Action.DROP)                             # then the antlers
    wait(sim, 2 * LOOP)
    assert said[-1] == "THANK YOU"
    assert w.items["harp"].pos == w.hero.pos and w.items["antlers"].pos is None


# ------------------------------------------------------------ the oracle
def test_an_oracle_object_dropped_in_the_oracles_area_speaks_and_is_gone():
    quartz = {"id": "quartz", "name": "QUARTZ", "pos": [1, 0], "tags": ["oracle"],
              "description": "A STONE SPEAKS"}
    sim, said = make([], [quartz], oracle_area="PLAIN")
    sim.world.hero.pos = Vec2(1, 0)
    sim.handle(Action.PICK_UP)
    assert "A STONE SPEAKS" not in said                 # kept for the oracle
    sim.handle(Action.DROP)
    assert said[-1] == "A STONE SPEAKS" and sim.world.items["quartz"].pos is None


def test_a_fast_hero_cannot_step_over_a_trap_spot():
    """At twice the original speed the hero moves two map units a loop;
    the spot tests must still see him pass the wight's bars and the weed."""
    fast = replace(ORIGINAL_TIMING, hero=replace(ORIGINAL_TIMING.hero, speed=2 * ORIGINAL_SPEED))
    sim, _ = make([WIGHT], [STICK], settings=fast)
    hero = sim.world.hero
    hero.pos = Vec2(1, 0)
    sim.handle(Action.PICK_UP)
    walk(sim, 13)
    wait(sim, 6 * LOOP)
    walk(sim, 5)
    assert hero.trap >= TRAPPED
