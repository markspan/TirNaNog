"""Headless tests for the level editor: document, operations, checks,
play from here, and a map built from scratch through the window."""

from __future__ import annotations

import json
import os
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame
import pytest

from level_editor import ops, play
from level_editor.checks import ERROR, WARNING, check
from level_editor.document import MapDocument, Ref, blank_map
from level_editor.schema import format_value, parse_value
from level_editor.view import Viewport
from tirnanog.events import AreaEntered, DoorEntered, SidheWarning
from tirnanog.geometry import Facing, Vec2
from tirnanog.input import Action, InputState
from tirnanog.world.loader import world_from_dict

DEMO = Path(__file__).resolve().parents[1] / "src" / "tirnanog" / "data" / "world.json"
ORIGINAL = Path(__file__).resolve().parents[1] / ".tnn_cache" / "original_world.json"


# ------------------------------------------------------------------ helpers
def walk_to(s, target: Vec2, max_steps: int = 5000) -> None:
    """Walk the hero straight to ``target`` on his road (rotating if needed)."""
    hero = s.world.hero
    for _ in range(max_steps):
        if hero.pos.distance(target) < 1e-6:
            return
        lateral = (target - hero.pos).dot(hero.camera.right.vector)
        if abs(lateral) < 1e-6:
            s.handle(Action.ROTATE_RIGHT)
            continue
        dt = min(1 / 50, abs(lateral) / 2.5)
        s.step(dt, InputState(held={Action.WALK_RIGHT if lateral > 0 else Action.WALK_LEFT}))
    raise AssertionError(f"could not reach {target}, stuck at {hero.pos}")


def walk_through(s, direction: Facing, limit: float = 20.0) -> str:
    """Turn so ``direction`` runs across the screen, walk into the door
    that way and return its id."""
    hero = s.world.hero
    while direction not in (hero.camera.left, hero.camera.right):
        s.handle(Action.ROTATE_RIGHT)
    key = Action.WALK_RIGHT if direction == hero.camera.right else Action.WALK_LEFT
    seen: list[str] = []
    s.bus.subscribe(DoorEntered, lambda e: seen.append(e.door_id))
    t = 0.0
    while t < limit and not seen:
        s.step(0.02, InputState(held={key}))
        t += 0.02
    assert seen, f"no door gone through, at {hero.pos}"
    return seen[0]


def doc_with(*lines) -> MapDocument:
    """A blank map with these roads instead."""
    data = blank_map()
    data["paths"] = [list(map(list, line)) for line in lines]
    return MapDocument(data)


# ------------------------------------------------------------------ document
def test_demo_map_round_trips_byte_for_byte(tmp_path):
    doc = MapDocument.load(DEMO)
    out = doc.save(tmp_path / "w.json")
    assert out.read_bytes() == DEMO.read_bytes()


@pytest.mark.skipif(not ORIGINAL.exists(), reason="needs the map decoded from your TAP")
def test_extracted_original_map_round_trips_byte_for_byte(tmp_path):
    doc = MapDocument.load(ORIGINAL)
    assert doc.save(tmp_path / "o.json").read_bytes() == ORIGINAL.read_bytes()
    assert not [p for p in check(doc) if p.severity == ERROR]


def test_edit_makes_one_undo_step_and_redo_brings_it_back():
    doc = MapDocument()
    ops.add_item(doc, (2, 0))
    assert doc.can_undo and doc.dirty
    assert doc.undo() and doc.data["items"] == []
    assert doc.redo() and doc.data["items"][0]["pos"] == [2, 0]


def test_a_failed_edit_leaves_the_map_as_it_was():
    doc = MapDocument()
    with pytest.raises(RuntimeError), doc.edit() as data:
        data["paths"].clear()
        raise RuntimeError
    assert doc.data["paths"] and not doc.can_undo


def test_a_drag_is_one_undo_step():
    doc = MapDocument()
    before = doc.begin()
    for dx in (1, 2, 3):
        doc.restore(before)
        ops.move(doc, Ref("gateway"), (dx, 0))
    assert doc.commit(before)
    assert doc.data["gateway"]["pos"] == [3, 0]
    doc.undo()
    assert doc.data["gateway"]["pos"] == [0, 0] and not doc.can_undo


def test_unknown_keys_survive_editing():
    data = blank_map()
    data["comment"] = "kept"
    data["items"] = [{"id": "a", "name": "A", "pos": [1, 0], "record": "e123"}]
    doc = MapDocument(data)
    ops.move(doc, Ref("items", 0), (2, 0))
    assert doc.data["comment"] == "kept" and doc.data["items"][0]["record"] == "e123"


# ------------------------------------------------------------------ roads
def test_new_road_corners_line_up_with_the_one_before():
    doc = MapDocument()
    ref = ops.add_road(doc, [(0, 5), (6, 5.4), (6.3, 12)])
    assert doc.get(ref) == [[0, 5], [6, 5], [6, 12]]
    assert ops.add_road(doc, [(1, 1), (1, 1)]) is None


def test_moving_a_corner_adds_a_corner_instead_of_a_diagonal():
    doc = doc_with([(0, 0), (10, 0)])
    ops.move_vertex(doc, Ref("paths", 0, vertex=1), (10, 4))
    assert doc.data["paths"][0] == [[0, 0], [10, 0], [10, 4]]
    world_from_dict(doc.data)


def test_moving_a_piece_sideways_keeps_the_road_axis_aligned():
    doc = doc_with([(0, 0), (5, 0), (5, 5), (10, 5)])
    ops.move_segment(doc, Ref("paths", 0, segment=1), (2, 7))
    assert doc.data["paths"][0] == [[0, 0], [7, 0], [7, 5], [10, 5]]
    doc = doc_with([(0, 0), (5, 0), (10, 0)])
    ops.move_segment(doc, Ref("paths", 0, segment=1), (0, 3))
    assert doc.data["paths"][0] == [[0, 0], [5, 0], [5, 3], [10, 3]]


def test_split_cuts_a_road_in_two_and_delete_removes_one_half():
    doc = doc_with([(-8, 0), (8, 0)])
    first, second = ops.split_road(doc, Ref("paths", 0), (2.2, 0.3))
    assert doc.get(first) == [[-8, 0], [2.2, 0]] and doc.get(second) == [[2.2, 0], [8, 0]]
    assert ops.split_road(doc, first, (-8, 0)) is None
    assert ops.delete(doc, second)
    assert doc.data["paths"] == [[[-8, 0], [2.2, 0]]]


def test_a_corner_is_only_deleted_when_the_road_stays_straight():
    doc = doc_with([(0, 0), (5, 0), (5, 5)])
    assert not ops.delete(doc, Ref("paths", 0, vertex=1))
    assert ops.delete(doc, Ref("paths", 0, vertex=2))
    assert doc.data["paths"][0] == [[0, 0], [5, 0]]


# ------------------------------------------------------------------ regions and doors
def test_a_region_inside_another_goes_first():
    doc = MapDocument()
    ref = ops.add_region(doc, (-2, -1), (2, 1), "HUT")
    assert ref.index == 0 and doc.data["regions"][1]["name"] == "THE GATEWAY"
    ops.resize_rect(doc, ref, 2, (4, 2))
    assert doc.get(ref)["rect"] == [-2, -1, 4, 2]


def test_a_portal_is_two_doors_that_lead_to_each_other_and_walk():
    doc = doc_with([(-8, 0), (8, 0)], [(20, 10), (20, 30)])
    a, b = ops.add_portal(doc, (4, 0.2), (20, 30))
    da, db = doc.get(a), doc.get(b)
    assert da["pos"] == [4, 0] and da["direction"] == "N"
    assert db["direction"] == "N" and da["target"] == db["pos"] and db["target"] == da["pos"]
    assert ops.partner(doc, a) == b and ops.partner(doc, b) == a
    s = play.start_simulation(doc, (4, 0))
    assert walk_through(s, Facing.NORTH) == da["id"]
    assert s.world.hero.pos == Vec2(20, 30)
    hero = s.world.hero
    key = Action.WALK_RIGHT if hero.heading == hero.camera.right else Action.WALK_LEFT
    s.step(0.5, InputState(held={key}))             # on the same way on screen ...
    assert hero.pos.y < 30                          # ... away down the road, not back
    assert walk_through(s, Facing.NORTH) == db["id"]
    assert s.world.hero.pos == Vec2(4, 0)


def test_moving_a_door_keeps_its_pair_linked():
    doc = doc_with([(-8, 0), (8, 0)], [(20, 10), (20, 30)])
    a, b = ops.add_portal(doc, (4, 0), (20, 30))
    ops.move(doc, a, (-2, 0))
    assert doc.get(b)["target"] == [2, 0]


def test_a_cave_is_a_room_of_its_own_behind_a_door_and_back():
    doc = MapDocument()
    made = ops.add_cave(doc, (4, 0), "N")
    room = doc.get(made["region"])
    assert room["style"]["bg"] == 2
    assert room["rect"][3] < -30                    # well away from the map proper
    item = ops.add_item(doc, (ops.position(doc, made["back"])[0] + 5, room["rect"][1] + 1))
    world_from_dict(doc.data)
    s = play.start_simulation(doc, (4, 0))
    walk_through(s, Facing.NORTH)
    assert s.world.region_name(s.world.hero.pos) == room["name"]
    target = Vec2.from_seq(doc.get(item)["pos"])
    walk_to(s, target)
    s.handle(Action.PICK_UP)
    assert doc.get(item)["id"] in s.world.hero.pockets
    walk_through(s, Facing.WEST)                    # walking up to the doorway goes through
    assert s.world.hero.pos == Vec2(4, 0)
    assert s.world.region_name(s.world.hero.pos) == "THE GATEWAY"


def test_turning_a_door_of_a_pair_keeps_the_pair_walkable():
    doc = doc_with([(-8, 0), (8, 0)], [(20, 10), (20, 30)])
    a, b = ops.add_portal(doc, (4, 0), (20, 30))
    ops.turn(doc, b, 1)
    assert doc.get(b)["direction"] == "E"
    assert doc.get(a)["target_facing"] == "E"
    assert not [p for p in check(doc) if p.severity == ERROR]


def test_new_rooms_do_not_overlap():
    doc = MapDocument()
    ops.add_cave(doc, (4, 0))
    ops.add_cave(doc, (-4, 0))
    ops.add_interior(doc)
    rects = [r["rect"] for r in doc.data["regions"][1:]]
    for i, r in enumerate(rects):
        for q in rects[i + 1:]:
            assert r[2] <= q[0] or q[2] <= r[0] or r[3] <= q[1] or q[3] <= r[1]


# ------------------------------------------------------------------ things
def test_a_sidhe_hunts_in_the_area_it_is_placed_in():
    doc = MapDocument()
    ref = ops.add_creature(doc, (6, 0.4), sidhe=True)
    rec = doc.get(ref)
    assert rec["pos"] == [6, 0] and rec["hunts"]
    world = world_from_dict(doc.data)
    assert world.creatures[rec["id"]].home == "THE GATEWAY"
    ops.set_field(doc, ref, "home", "NOWHERE")
    assert any("no home region" in p.message for p in check(doc))


def test_a_sidhes_lead_is_checked():
    doc = MapDocument()
    ref = ops.add_creature(doc, (6, 0.4), sidhe=True)
    ops.set_field(doc, ref, "leads", {"charm": "harp", "to": [6, 40], "restart": [6, 0]})
    found = check(doc)
    assert any(p.severity == WARNING and "leads to a point off the roads" in p.message
               for p in found)
    ops.set_field(doc, ref, "leads", {"charm": "harp", "restart": [6, 0]})
    broken = [p for p in check(doc) if p.severity == ERROR]
    assert broken and broken[0].ref == ref           # the creature that cannot be built


def test_renaming_an_item_renames_the_references_to_it():
    doc = doc_with([(-8, 0), (8, 0)])
    key = ops.add_item(doc, (2, 0))
    door = ops.add_door(doc, (5, 0), "N", key=doc.get(key)["id"], locked=True)
    ops.set_field(doc, key, "id", "iron_key")
    assert doc.get(door)["key"] == "iron_key"


def test_every_action_kind_starts_complete():
    from level_editor.schema import ACTION_KINDS

    doc = MapDocument()
    for kind in ACTION_KINDS:
        ops.add_action(doc, kind, (-3, -1), (3, 1))
    errors = [p for p in check(doc) if p.severity == ERROR]
    assert not errors, errors


def test_pick_prefers_things_over_roads_over_regions():
    doc = MapDocument()
    ops.add_item(doc, (3, 0))
    assert ops.pick(doc, (3.05, 0), 0.2) == Ref("items", 0)
    assert ops.pick(doc, (5, 0.1), 0.2) == Ref("paths", 0, segment=0)
    assert ops.pick(doc, (-8, 0), 0.2) == Ref("paths", 0, vertex=0)
    assert ops.pick(doc, (5, 2), 0.2) == Ref("regions", 0)


# ------------------------------------------------------------------ checks
def test_checks_find_a_door_off_the_road_and_a_missing_key():
    doc = MapDocument()
    ref = ops.add_door(doc, (3, 0), "N", key="nothing", locked=True)
    ops.set_field(doc, ref, "pos", [3, 5])
    problems = check(doc)
    messages = [p.message for p in problems]
    assert any("is not on a path" in m for m in messages)
    assert any("'nothing' does not exist" in m for m in messages)
    assert all(p.ref == ref for p in problems if p.message.startswith("door"))


def test_checks_report_a_map_that_cannot_be_built():
    doc = MapDocument()
    doc.data["paths"].append([[0, 0], [3, 3]])
    problems = check(doc)
    assert problems[0].severity == ERROR and "cannot be built" in problems[0].message
    assert problems[0].ref == Ref("paths", 1)


def test_checks_warn_when_a_door_walks_the_hero_back_through_another():
    doc = doc_with([(-8, 0), (8, 0)], [(20, 0), (30, 0)])
    a = ops.add_door(doc, (0, 0), "N", target=(20, 0), exit_heading="W")
    ops.set_field(doc, a, "target_facing", None)        # else the camera decides the way
    ops.add_door(doc, (20, 0), "W", target=(0, 0))
    hints = [p for p in check(doc) if p.ref == a]
    assert any("straight on through" in p.message and p.severity == WARNING for p in hints)


# ------------------------------------------------------------------ schema, view, play
def test_typed_values_become_json():
    assert parse_value("vec", "3, -2.5") == [3, -2.5]
    assert parse_value("rect", "4 4 0 0") == [0, 0, 4, 4]
    assert parse_value("facing", "south") == "S"
    assert parse_value("bool", "yes") is True
    assert parse_value("tags", "seal, gem") == ["seal", "gem"]
    assert parse_value("str", "") is None
    assert format_value("vec", [1.0, 2.5]) == "1 2.5"
    with pytest.raises(ValueError):
        parse_value("vec", "1")


def test_viewport_maps_world_to_screen_and_back():
    v = Viewport((100, 0, 800, 600), center=(10, 5), zoom=20)
    assert v.to_screen((10, 5)) == (500, 300)
    assert v.to_screen((11, 6)) == (520, 280)          # north is up
    assert v.to_world(v.to_screen((3.5, -2))) == pytest.approx((3.5, -2))
    v.zoom_at((200, 100), 2)
    assert v.to_world((200, 100)) == pytest.approx(Viewport((100, 0, 800, 600), (10, 5), 20).to_world((200, 100)))


def test_play_from_here_starts_on_the_nearest_road():
    doc = MapDocument()
    s = play.start_simulation(doc, (5.3, 1.2))
    assert s.world.hero.pos == Vec2(5.3, 0) and s.world.hero.camera is Facing.NORTH
    cmd = play.play_command(Path("m.json"), (5.3, 1.2), Facing.EAST)
    assert cmd[1:] == ["-m", "tirnanog", "--map", "m.json", "--start", "5.3,1.2", "--facing", "E"]


def test_play_refuses_a_broken_map():
    doc = MapDocument()
    doc.data["gateway"]["pos"] = [0, 9]
    with pytest.raises(ValueError):
        play.launch(doc)


# ------------------------------------------------------------------ the window
class Driver:
    """Drives the editor window with synthetic events."""

    def __init__(self, app):
        self.app = app

    def screen(self, p):
        x, y = self.app.view.to_screen(p)
        return round(x), round(y)

    def click(self, p, to=None, button=1):
        a = self.app
        s = self.screen(p)
        e = self.screen(to) if to is not None else s
        a.handle(pygame.event.Event(pygame.MOUSEMOTION, pos=s, rel=(0, 0), buttons=(0, 0, 0)))
        a.handle(pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=s, button=button))
        if to is not None:
            for k in range(1, 5):
                m = (s[0] + (e[0] - s[0]) * k // 4, s[1] + (e[1] - s[1]) * k // 4)
                a.handle(pygame.event.Event(pygame.MOUSEMOTION, pos=m, rel=(0, 0), buttons=(1, 0, 0)))
        a.handle(pygame.event.Event(pygame.MOUSEBUTTONUP, pos=e, button=button))

    def key(self, key, mod=0, text=None):
        self.app.handle(pygame.event.Event(pygame.KEYDOWN, key=key, mod=mod, unicode=text or ""))

    def type(self, text):
        self.app.handle(pygame.event.Event(pygame.TEXTINPUT, text=text))

    def tool(self, name):
        self.app.set_tool(name)


def build_two_area_map(app) -> dict:
    """Build a small map through the editor window: two areas on one road,
    a cave behind a door, a Sidhe and a few items. Returns the record ids."""
    d = Driver(app)
    d.key(pygame.K_n, pygame.KMOD_CTRL)
    app.view.center, app.view.zoom = (0.0, 0.0), 20.0
    app.doc.data["paths"], app.doc.data["regions"] = [], []   # start from nothing at all
    d.tool("road")
    d.click((-12, 0))
    d.click((12, 0))
    d.key(pygame.K_RETURN)
    d.click((6, 0))                                 # a side road north, joined to the first
    d.click((6, 6))
    d.click((6, 6))                                 # a second click on the end finishes
    d.tool("region")
    d.click((-13, -3), to=(0, 3))
    d.click((0, -3), to=(13, 8))
    d.tool("gateway")
    d.click((-10, 0))
    d.tool("item")
    d.click((-6, 0))
    d.click((-3, 0))
    d.tool("sidhe")
    d.click((10, 0))
    d.tool("cave")
    d.click((-8, 0), to=(-8, 2))                    # dragged north: the door leads north
    cave_door = app.selected
    d.tool("select")
    d.key(pygame.K_j)                               # jump to the cave and its way out
    back = app.selected
    room_y = app.doc.get(back)["pos"][1]
    d.tool("item")
    d.click((app.doc.get(back)["pos"][0] + 6, room_y))
    gem = app.selected
    # Name the regions and items through the property panel.
    names = {}
    for ref, field, value in ((Ref("regions", 0), "name", "WEST FIELD"),
                              (Ref("regions", 1), "name", "EAST FIELD"),
                              (Ref("items", 0), "power", "1"), (Ref("items", 1), "power", "1"),
                              (gem, "id", "gem")):
        app.selected = ref
        app.draw()
        row = next(r for r in app.panel.rows if r.field and r.field.name == field)
        app.handle(pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=row.rect.center, button=1))
        d.key(pygame.K_a, pygame.KMOD_CTRL)
        app.panel.input.text = ""
        d.type(value)
        d.key(pygame.K_RETURN)
        names[(ref, field)] = value
    app.draw()
    return {"cave_door": app.doc.get(cave_door)["id"], "back": app.doc.get(back)["id"],
            "gem": "gem"}


def test_a_map_built_from_scratch_in_the_editor_plays(tmp_path):
    from level_editor.app import EditorApp

    app = EditorApp(tmp_path / "two_areas.json")
    ids = build_two_area_map(app)
    errors = [p for p in app.problems if p.severity == ERROR]
    assert not errors, errors
    d = Driver(app)
    d.key(pygame.K_s, pygame.KMOD_CTRL)             # a new map: Save asks for a name
    assert app.prompt is not None
    app.prompt.input.text = ""
    d.type(str(tmp_path / "two_areas.json"))
    d.key(pygame.K_RETURN)
    assert app.prompt is None and not app.doc.dirty
    data = json.loads((tmp_path / "two_areas.json").read_text("utf-8"))
    assert [r["name"] for r in data["regions"]][:2] == ["WEST FIELD", "EAST FIELD"]
    assert len(data["paths"]) == 3 and len(data["doors"]) == 2
    world = world_from_dict(data)
    sidhe = next(c for c in world.creatures.values() if c.hunts)
    assert sidhe.home == "EAST FIELD"

    from tirnanog.game import Simulation

    s = Simulation(world_from_dict(data), seed=3)
    areas: list[str] = []
    warned: list[SidheWarning] = []
    s.bus.subscribe(AreaEntered, lambda e: areas.append(e.name))
    s.bus.subscribe(SidheWarning, warned.append)
    hero = s.world.hero
    assert hero.pos == Vec2(-10, 0)
    walk_to(s, Vec2(-6, 0))
    s.handle(Action.PICK_UP)
    walk_to(s, Vec2(-3, 0))
    s.handle(Action.PICK_UP)
    assert len(hero.pockets) == 2 and s.world.carried_power() == 2
    walk_to(s, Vec2(-8, 0))
    assert walk_through(s, Facing.NORTH) == ids["cave_door"]
    assert s.world.region_name(hero.pos).startswith("CAVE")
    walk_to(s, s.world.items["gem"].pos)
    s.handle(Action.PICK_UP)
    assert "gem" in hero.pockets
    assert walk_through(s, Facing.WEST) == ids["back"]
    assert hero.pos == Vec2(-8, 0) and s.world.region_name(hero.pos) == "WEST FIELD"
    walk_to(s, Vec2(2, 0))
    assert "EAST FIELD" in areas
    start = s.world.creatures[sidhe.id].pos
    for _ in range(100):
        s.step(0.02, InputState())
    assert s.world.creatures[sidhe.id].pos.distance(hero.pos) < start.distance(hero.pos)


def test_the_window_undoes_moves_and_shows_problems(tmp_path):
    from level_editor.app import EditorApp

    app = EditorApp(None)
    d = Driver(app)
    app.view.center, app.view.zoom = (0.0, 0.0), 20.0
    d.tool("door")
    d.click((3, 0))
    door = app.selected
    d.tool("select")
    d.click((3, 0), to=(3, 4))                      # dragged off the road
    assert app.doc.get(door)["pos"] == [3, 4]
    assert any(p.ref == door and p.severity == ERROR for p in app.problems)
    app.draw()
    d.key(pygame.K_z, pygame.KMOD_CTRL)
    assert app.doc.get(door)["pos"] == [3, 0]
    d.key(pygame.K_DELETE)
    assert app.doc.data["doors"] == []
