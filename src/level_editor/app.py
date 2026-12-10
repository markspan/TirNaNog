"""The editor window: tool palette, map view, property panel.

The window only turns mouse and keys into calls of :mod:`.ops` on the
:class:`~.document.MapDocument`, and draws (:mod:`.draw`, :mod:`.panel`).
Keys (also listed in the panel when nothing is selected):

=================  ==========================================================
V R A T D P C N    tools: select, road, region (area), gateway, door, portal,
H K O L Y Q U M    cave, interior; Sidhe, creature, item (object), prop,
                   scenery, action, rule, anchor (marker)
Del                delete the selection (a road corner, or the whole road)
X                  split the selected road (or the one under the cursor) there
, .                turn the selected door, creature or gateway
J                  jump to where the selected door leads
Tab                jump to the next region
G / F              cycle the snapping grid / show the whole map
F5 / F6            play from the cursor / from the gateway
Ctrl Z, Y          undo, redo
Ctrl N O S         new, open, save (Shift: save as)
wheel, right drag  zoom, pan (arrow keys pan too)
=================  ==========================================================

In the select tool, drag moves what is under the cursor (Shift drags a
whole road), the corners of a selected region resize it, and Shift-click
on a door while another is selected links the two as a pair.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import pygame

from tirnanog.config import DEFAULT, Settings

from . import ops, play
from .checks import ERROR, Problem, check
from .document import MapDocument, Ref
from .draw import MapPainter
from .panel import COLORS, Panel, TextInput
from .schema import ACTION_KINDS
from .view import Viewport

PROP_KINDS = ("tree", "stone", "standing_stone", "hut", "altar", "reeds", "cave_mouth",
              "rock_wall")
"""Props the perspective renderer can draw without extra art."""

STATUS_H = 24
BUTTON_H = 26


@dataclass(frozen=True)
class Tool:
    """A palette entry: its name, label, shortcut key and what it says."""

    name: str
    label: str
    key: str
    hint: str


TOOLS = (
    Tool("select", "Select / move", "V", "click to select, drag to move; Shift-click a door to link"),
    Tool("road", "Road", "R", "click corners; Enter, right-click or a second click ends"),
    Tool("region", "Region", "A", "drag out a named area"),
    Tool("gateway", "Gateway", "T", "click a road: where the hero starts"),
    Tool("door", "Door", "D", "click a road (drag to point it); then set its target"),
    Tool("portal", "Portal", "P", "click two road points: a door at each, leading to the other"),
    Tool("cave", "Cave", "C", "click a road (drag to point the door): a room behind a door"),
    Tool("interior", "Interior", "N", "click: a new empty area off the map, reached by portals"),
    Tool("sidhe", "Sidhe", "H", "click a road: a Sidhe hunting in that area"),
    Tool("creature", "Creature", "K", "click a road: a creature"),
    Tool("item", "Item", "O", "click a road: an object lying there"),
    Tool("prop", "Prop", "L", "click: a tree, stone, hut... (choose on the right)"),
    Tool("scenery", "Scenery", "Y", "click: an original-style scenery bitmap"),
    Tool("action", "Action", "Q", "drag its zone (choose the kind on the right)"),
    Tool("rule", "Rule", "U", "click: a drop rule at that spot"),
    Tool("anchor", "Anchor", "M", "click: a place name for the wilds around it"),
    Tool("altar", "Altar", "", "click: where the seal is mended"),
    Tool("play", "Play here", "F5", "click a road to play from there"),
)

COMMANDS = (("New", "new"), ("Open", "open"), ("Save", "save"), ("Save as", "save_as"),
            ("Undo", "undo"), ("Redo", "redo"), ("Fit view", "fit"))

ROAD_BOUND = ("gateway", "door", "portal", "cave", "sidhe", "creature", "item", "play")
"""Tools whose click goes onto the nearest road."""


@dataclass
class Drag:
    """A move or resize in progress (select tool)."""

    ref: Ref
    start: tuple[float, float]          # world point pressed
    screen: tuple[int, int]
    mode: str = "move"                  # move, road (whole road) or resize
    corner: int = 0
    anchor: tuple[float, float] = (0.0, 0.0)   # the thing's reference point at the start
    before: str | None = None           # the document when the drag began


@dataclass
class Prompt:
    """A question in the status bar, answered by typing."""

    label: str
    input: TextInput
    done: Callable[[str], None]


@dataclass
class Press:
    """Where a click of a placing tool went down."""

    world: tuple[float, float]
    screen: tuple[int, int]
    extra: dict = field(default_factory=dict)


class EditorApp:
    """The editor window and its main loop."""

    def __init__(self, path: Path | None = None, assets: Path | None = None,
                 settings: Settings = DEFAULT) -> None:
        """Open the window on the map at ``path`` (a new map if None)."""
        self.settings = settings
        self.cfg = settings.editor
        self.assets = assets
        pygame.init()
        pygame.display.set_caption("Tir Na Nog map editor")
        self.window = pygame.display.set_mode((self.cfg.width, self.cfg.height), pygame.RESIZABLE)
        pygame.key.set_repeat(300, 40)
        pygame.key.stop_text_input()
        self.font = pygame.font.Font(None, self.cfg.font_size + 4)
        self.small = pygame.font.Font(None, self.cfg.font_size)
        self.painter = MapPainter(self.small)
        self.view = Viewport((0, 0, 1, 1), zoom=self.cfg.zoom, min_zoom=self.cfg.min_zoom,
                             max_zoom=self.cfg.max_zoom)
        self.panel = Panel(pygame.Rect(0, 0, 1, 1), self.font)
        self.layout()
        self.doc = MapDocument(undo_depth=self.cfg.undo_depth)
        if path is not None and Path(path).exists():
            self.doc = MapDocument.load(path, self.cfg.undo_depth)
        elif path is not None:
            self.doc.path = Path(path)
        self.tool = "select"
        self.selected: Ref | None = None
        self.grid_index = 0
        self.action_kind = ACTION_KINDS[0]
        self.prop_kind = PROP_KINDS[0]
        self.status = "ready"
        self.prompt: Prompt | None = None
        self.drag: Drag | None = None
        self.panning = False
        self.road_pts: list[tuple[float, float]] = []
        self.press: Press | None = None
        self.portal_first: tuple[tuple[float, float], str] | None = None
        self.mouse = (0, 0)
        self.running = True
        self.quit_asked = False
        self._problems: list[Problem] = []
        self._checked = -1
        self._region_jump = 0
        self.fit()

    # ------------------------------------------------------------ layout
    def layout(self) -> None:
        """Place the palette, the map view and the panel in the window."""
        w, h = self.window.get_size()
        pw, rw = self.cfg.palette_width, self.cfg.panel_width
        self.view.rect = (pw, 0, max(50, w - pw - rw), h - STATUS_H)
        self.panel.rect = pygame.Rect(w - rw, 0, rw, h)

    @property
    def grid(self) -> float:
        """The snapping step, world units."""
        return self.cfg.grid_steps[self.grid_index]

    @property
    def tol(self) -> float:
        """How far from a thing a click still picks it, in world units."""
        return self.cfg.pick_radius / self.view.zoom

    def fit(self) -> None:
        """Show the whole map."""
        box = ops.bounds(self.doc, ("paths", "regions", "doors", "creatures", "items"))
        if box:
            self.view.fit(box)

    def center_on(self, ref: Ref) -> None:
        """Bring ``ref`` to the middle of the view."""
        at = ops.position(self.doc, ref)
        if at is not None:
            self.view.center = (float(at[0]), float(at[1]))

    # ------------------------------------------------------------ checks
    @property
    def problems(self) -> list[Problem]:
        """The map's problems, rechecked after every change."""
        if self._checked != self.doc.revision and (self.drag is None or self.drag.before is None):
            self._problems = check(self.doc, self.settings)
            self._checked = self.doc.revision
        return self._problems

    # ------------------------------------------------------------ main loop
    def run(self) -> None:
        """Edit until the window is closed."""
        clock = pygame.time.Clock()
        self.draw()
        while self.running:
            events = [pygame.event.wait(250), *pygame.event.get()]
            for event in events:
                self.handle(event)
            self.draw()
            clock.tick(self.cfg.fps)
        pygame.quit()

    def handle(self, event: pygame.event.Event) -> None:
        """Act on one event."""
        if event.type == pygame.QUIT:
            self.request_quit()
        elif event.type in (pygame.WINDOWRESIZED, pygame.VIDEORESIZE):
            self.layout()
        elif self.prompt is not None and event.type in (pygame.KEYDOWN, pygame.TEXTINPUT):
            self._prompt_key(event)
        elif self.panel.input is not None and event.type in (pygame.KEYDOWN, pygame.TEXTINPUT):
            self.panel.handle_key(event, self.doc, self.selected)
        elif event.type == pygame.KEYDOWN:
            self.key(event)
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button in (1, 2, 3):
            self.mouse_down(event.pos, event.button)
        elif event.type == pygame.MOUSEBUTTONUP and event.button in (1, 2, 3):
            self.mouse_up(event.pos, event.button)
        elif event.type == pygame.MOUSEMOTION:
            self.mouse_move(event.pos, event.rel)
        elif event.type == pygame.MOUSEWHEEL:
            if self.panel.rect.collidepoint(self.mouse):
                self.panel.wheel(self.mouse, event.y)
            elif self.view.contains(self.mouse):
                self.view.zoom_at(self.mouse, self.cfg.zoom_step ** event.y)

    def request_quit(self) -> None:
        """Close the window, asking first if there are unsaved changes."""
        if not self.doc.dirty or self.quit_asked:
            self.running = False
            return
        self.quit_asked = True
        self.ask("Unsaved changes. Quit anyway? (y/n)", "",
                 lambda t: setattr(self, "running", t.strip().lower().startswith("y")))

    # ------------------------------------------------------------ keys
    def key(self, event: pygame.event.Event) -> None:
        """A key press outside text entry."""
        ctrl = event.mod & pygame.KMOD_CTRL
        shift = event.mod & pygame.KMOD_SHIFT
        k = event.key
        if ctrl:
            actions = {pygame.K_z: "redo" if shift else "undo", pygame.K_y: "redo",
                       pygame.K_s: "save_as" if shift else "save", pygame.K_o: "open",
                       pygame.K_n: "new"}
            if k in actions:
                self.command(actions[k])
            return
        if k == pygame.K_ESCAPE:
            self.escape()
        elif k in (pygame.K_RETURN, pygame.K_KP_ENTER):
            self.finish_road()
        elif k in (pygame.K_DELETE, pygame.K_BACKSPACE):
            self.delete_selected(whole=bool(shift))
        elif k == pygame.K_x:
            self.split_here()
        elif k in (pygame.K_COMMA, pygame.K_PERIOD):
            if self.selected and ops.turn(self.doc, self.selected.whole,
                                          1 if k == pygame.K_PERIOD else -1):
                self.status = "turned"
        elif k == pygame.K_j:
            self.jump_to_target()
        elif k == pygame.K_TAB:
            self.next_region()
        elif k == pygame.K_g:
            self.grid_index = (self.grid_index + 1) % len(self.cfg.grid_steps)
            self.status = f"grid {self.grid}"
        elif k == pygame.K_f:
            self.fit()
        elif k == pygame.K_F5:
            self.play_from(self.cursor_world() if self.view.contains(self.mouse) else self.view.center)
        elif k == pygame.K_F6:
            self.play_from(None)
        elif k in (pygame.K_LEFT, pygame.K_RIGHT, pygame.K_UP, pygame.K_DOWN):
            step = 60
            dx = {pygame.K_LEFT: step, pygame.K_RIGHT: -step}.get(k, 0)
            dy = {pygame.K_UP: step, pygame.K_DOWN: -step}.get(k, 0)
            self.view.pan(dx, dy)
        elif k in (pygame.K_PLUS, pygame.K_EQUALS, pygame.K_KP_PLUS):
            self.view.zoom_at(self._view_mid(), self.cfg.zoom_step)
        elif k in (pygame.K_MINUS, pygame.K_KP_MINUS):
            self.view.zoom_at(self._view_mid(), 1 / self.cfg.zoom_step)
        else:
            name = pygame.key.name(k).upper()
            for tool in TOOLS:
                if tool.key == name and len(name) == 1:
                    self.set_tool(tool.name)

    def _view_mid(self) -> tuple[float, float]:
        """The middle of the map view, in pixels."""
        x, y, w, h = self.view.rect
        return x + w / 2, y + h / 2

    def escape(self) -> None:
        """Drop what is under way: a road, a portal, the selection, the tool."""
        if self.road_pts or self.portal_first or self.press:
            self.road_pts, self.portal_first, self.press = [], None, None
            self.status = "cancelled"
        elif self.selected is not None:
            self.selected = None
        else:
            self.set_tool("select")

    def set_tool(self, name: str) -> None:
        """Switch tools."""
        self.tool = name
        self.road_pts, self.portal_first, self.press = [], None, None
        if name not in ("select",):
            self.selected = None
        self.status = next(t.hint for t in TOOLS if t.name == name)

    # ------------------------------------------------------------ commands
    def command(self, name: str) -> None:
        """A file or history command."""
        if name == "undo":
            self.status = "undone" if self.doc.undo() else "nothing to undo"
            self._keep_selection()
        elif name == "redo":
            self.status = "redone" if self.doc.redo() else "nothing to redo"
            self._keep_selection()
        elif name == "save":
            if self.doc.path is None:
                self.command("save_as")
            else:
                self._save(self.doc.path)
        elif name == "save_as":
            self.ask("Save as:", str(self.doc.path or "map.json"), lambda t: self._save(Path(t)))
        elif name == "open":
            self.ask("Open map:", str(self.doc.path or ""), self._open)
        elif name == "new":
            self.doc = MapDocument(undo_depth=self.cfg.undo_depth)
            self.selected = None
            self.fit()
            self.status = "new map"
        elif name == "fit":
            self.fit()

    def _save(self, path: Path) -> None:
        """Write the map, saying so (and whether the game will load it)."""
        try:
            self.doc.save(path)
        except OSError as e:
            self.status = f"could not save: {e}"
            return
        errors = sum(p.severity == ERROR for p in self.problems)
        self.status = f"saved {path}" + (f" ({errors} errors: the game will refuse it)" if errors else "")

    def _open(self, text: str) -> None:
        """Load the map at ``text``."""
        try:
            self.doc = MapDocument.load(Path(text.strip()), self.cfg.undo_depth)
        except (OSError, ValueError) as e:
            self.status = f"could not open: {e}"
            return
        self.selected = None
        self.fit()
        self.status = f"opened {text}"

    def ask(self, label: str, default: str, done: Callable[[str], None]) -> None:
        """Ask for a line of text in the status bar."""
        self.prompt = Prompt(label, TextInput(default), done)
        pygame.key.start_text_input()

    def _prompt_key(self, event: pygame.event.Event) -> None:
        """Typing into the status-bar question."""
        prompt = self.prompt
        if prompt is None:
            return
        result = prompt.input.handle(event)
        if result is None:
            return
        self.prompt = None
        pygame.key.stop_text_input()
        self.quit_asked = False
        if result == "commit":
            prompt.done(prompt.input.text)

    def _keep_selection(self) -> None:
        """Forget a selection that no longer exists."""
        if self.selected is not None and not self.doc.exists(self.selected):
            self.selected = self.selected.whole if self.doc.exists(self.selected.whole) else None

    # ------------------------------------------------------------ edits
    def delete_selected(self, whole: bool = False) -> None:
        """Delete the selection."""
        if self.selected is None:
            return
        ref = self.selected.whole if whole or self.selected.segment is not None else self.selected
        if ops.delete(self.doc, ref):
            self.status = f"deleted {ref.kind[:-1] if ref.kind.endswith('s') else ref.kind}"
            self.selected = None if ref == ref.whole else ref.whole
            self._keep_selection()
        else:
            self.status = "cannot delete that"

    def split_here(self) -> None:
        """Split the selected road, or the one under the cursor, at the cursor."""
        at = self.cursor_world()
        ref = self.selected if self.selected and self.selected.kind == "paths" else None
        if ref is None:
            hit = ops.pick(self.doc, at, self.tol)
            ref = hit if hit and hit.kind == "paths" else None
        if ref is None:
            self.status = "no road to split here"
            return
        result = ops.split_road(self.doc, ref.whole, ops.snap_point(at, self.grid))
        if result:
            self.selected = result[1]
            self.status = "road split in two"
        else:
            self.status = "that is the end of the road"

    def jump_to_target(self) -> None:
        """Show where the selected door leads (and select the door there)."""
        if self.selected is None or self.selected.kind != "doors":
            self.status = "select a door first"
            return
        rec = self.doc.get(self.selected)
        other = ops.partner(self.doc, self.selected)
        self.view.center = (float(rec["target"][0]), float(rec["target"][1]))
        if other is not None:
            self.selected = other
        self.status = "jumped to the door's target"

    def next_region(self) -> None:
        """Bring the next region into view."""
        regions = self.doc.data.get("regions", [])
        if not regions:
            return
        self._region_jump = (self._region_jump + 1) % len(regions)
        ref = Ref("regions", self._region_jump)
        self.view.fit(tuple(regions[self._region_jump]["rect"]), 0.3)
        self.selected = ref
        self.status = f"region {regions[self._region_jump].get('name')}"

    def play_from(self, at: tuple[float, float] | None) -> None:
        """Start the game on the map from ``at`` (None: the gateway)."""
        try:
            play.launch(self.doc, at, None, self.assets)
        except ValueError as e:
            lines = str(e).splitlines()
            self.status = "cannot play: " + (lines[1].strip() if len(lines) > 1 else lines[0])
            return
        except OSError as e:
            self.status = f"cannot start the game: {e}"
            return
        self.status = "game started" + (f" at {at[0]:.2f}, {at[1]:.2f}" if at else " at the gateway")

    # ------------------------------------------------------------ mouse
    def cursor_world(self) -> tuple[float, float]:
        """The world point under the mouse."""
        return self.view.to_world(self.mouse)

    def road_point(self, p: tuple[float, float]) -> tuple[float, float]:
        """``p`` snapped to the grid and, if a road is near, onto it."""
        g = ops.snap_point(p, self.grid)
        for q in (g, p):
            hit = ops.nearest_on_road(self.doc, q)
            if hit and hit[1] <= max(self.tol * 1.5, self.grid * 0.5):
                return ops.snap_point(hit[0], 1 / 8)
        return g

    def road_corner(self, p: tuple[float, float]) -> tuple[float, float]:
        """Where a road corner clicked at ``p`` goes: onto a corner or a road
        nearby (so roads join), else onto the grid."""
        for line in self.doc.data.get("paths", []):
            for q in line:
                if ops._dist(p, q) <= self.tol:
                    return float(q[0]), float(q[1])
        hit = ops.nearest_on_road(self.doc, p)
        if hit and hit[1] <= self.tol:
            g = ops.snap_point(p, self.grid)
            hit2 = ops.nearest_on_road(self.doc, g)
            best = hit2 if hit2 and hit2[1] <= self.tol else hit
            return ops.snap_point(best[0], 1 / 8)
        return ops.snap_point(p, self.grid)

    def mouse_down(self, pos: tuple[int, int], button: int) -> None:
        """A mouse button went down."""
        self.mouse = pos
        if self.panel.rect.collidepoint(pos):
            if button == 1:
                self._panel_click(pos)
            return
        if pos[0] < self.cfg.palette_width:
            if button == 1:
                self._palette_click(pos)
            return
        if not self.view.contains(pos):
            return
        if self.panel.input is not None:
            self.panel.stop_edit()
        if button == 2 or (button == 3 and self.tool != "road"):
            self.panning = True
            return
        if button == 3:
            self.finish_road()
            return
        w = self.view.to_world(pos)
        if self.tool == "select":
            self._select_down(w, pos)
        elif self.tool == "road":
            self._road_click(w)
        else:
            snapped = self.road_point(w) if self.tool in ROAD_BOUND else ops.snap_point(w, self.grid)
            self.press = Press(snapped, pos)

    def mouse_move(self, pos: tuple[int, int], rel: tuple[int, int]) -> None:
        """The mouse moved."""
        self.mouse = pos
        if self.panning:
            self.view.pan(*rel)
            return
        d = self.drag
        if d is None:
            return
        if d.before is None:
            if abs(pos[0] - d.screen[0]) + abs(pos[1] - d.screen[1]) < 4:
                return
            d.before = self.doc.begin()
        w = self.view.to_world(pos)
        self.doc.restore(d.before)
        if d.mode == "resize":
            ops.resize_rect(self.doc, d.ref, d.corner, ops.snap_point(w, self.grid))
            return
        raw = (d.anchor[0] + w[0] - d.start[0], d.anchor[1] + w[1] - d.start[1])
        if d.ref.kind in ("gateway", "doors", "creatures", "items"):
            target = self.road_point(raw)
        else:
            target = ops.snap_point(raw, self.grid)
        delta = (target[0] - d.anchor[0], target[1] - d.anchor[1])
        if d.mode == "road":
            ops.move_road(self.doc, d.ref.whole, delta)
        else:
            ops.move(self.doc, d.ref, delta)

    def mouse_up(self, pos: tuple[int, int], button: int) -> None:
        """A mouse button came up."""
        self.mouse = pos
        if self.panning and button in (2, 3):
            self.panning = False
            return
        if button != 1:
            return
        if self.drag is not None:
            d, self.drag = self.drag, None
            if d.before is not None:
                moved = self.doc.commit(d.before)
                self.status = "moved" if moved else self.status
                if d.ref.kind == "paths":
                    self.selected = d.ref.whole
                self._keep_selection()
            return
        if self.press is not None and self.view.contains(pos):
            press, self.press = self.press, None
            self._place(press, self.view.to_world(pos), pos)

    def _drag_direction(self, press: Press, pos: tuple[int, int]) -> str | None:
        """The way a door was dragged out (None for a plain click)."""
        dx, dy = pos[0] - press.screen[0], pos[1] - press.screen[1]
        if abs(dx) + abs(dy) < 8:
            return None
        if abs(dx) >= abs(dy):
            return "E" if dx > 0 else "W"
        return "S" if dy > 0 else "N"

    def _select_down(self, w: tuple[float, float], pos: tuple[int, int]) -> None:
        """Select tool: pick, link doors, or start moving or resizing."""
        shift = pygame.key.get_mods() & pygame.KMOD_SHIFT
        if self.selected is not None and self.selected.kind in ops.RECT_KEYS:
            corner = ops.pick_corner(self.doc, w, self.tol, only=self.selected)
            if corner:
                self.drag = Drag(corner[0], w, pos, "resize", corner[1])
                return
        ref = ops.pick(self.doc, w, self.tol)
        if shift and ref and ref.kind == "doors" and self.selected and \
                self.selected.kind == "doors" and ref != self.selected:
            ops.link(self.doc, self.selected, ref)
            self.status = "doors linked: each leads to the other"
            return
        self.selected = ref
        self.panel.scroll = 0
        if ref is None:
            return
        mode = "road" if ref.kind == "paths" and shift else "move"
        if ref.kind in ("regions", "scatter", "actions") and ref.kind != "actions":
            rect = self.doc.get(ref)[ops.RECT_KEYS[ref.kind]]
            anchor = (rect[0], rect[1])
        elif ref.kind == "paths" and mode == "road":
            anchor = tuple(self.doc.get(ref.whole)[0])
        elif ref.kind == "paths" and ref.segment is not None:
            anchor = tuple(self.doc.get(ref.whole)[ref.segment])
        else:
            anchor = ops.position(self.doc, ref) or w
        self.drag = Drag(ref, w, pos, mode, anchor=(float(anchor[0]), float(anchor[1])))

    def _road_click(self, w: tuple[float, float]) -> None:
        """Road tool: add a corner, or end the road on a repeated click."""
        p = self.road_corner(w)
        if self.road_pts:
            p = ops.axis_constrain(self.road_pts[-1], p)
            if ops._dist(p, self.road_pts[-1]) < 1e-6:
                self.finish_road()
                return
        self.road_pts.append(p)
        self.status = f"{len(self.road_pts)} corners; Enter or right-click ends the road"

    def finish_road(self) -> None:
        """Make the road drawn so far."""
        if self.tool != "road" or not self.road_pts:
            return
        ref = ops.add_road(self.doc, self.road_pts)
        self.road_pts = []
        self.status = "road added" if ref else "a road needs two corners"

    def _place(self, press: Press, w: tuple[float, float], pos: tuple[int, int]) -> None:
        """A placing tool's click (or drag) is over: make the thing."""
        at, doc, cfg = press.world, self.doc, self.cfg
        tool = self.tool
        ref: Ref | None = None
        if tool == "region":
            ref = ops.add_region(doc, at, ops.snap_point(w, self.grid),
                                 style={"bg": 0, "sky": 13, "ground": 32})
        elif tool == "action":
            b = ops.snap_point(w, self.grid)
            if at[0] == b[0] or at[1] == b[1]:
                half = max(self.grid, 1.0)
                at, b = (at[0] - half, at[1] - half), (at[0] + half, at[1] + half)
            ref = ops.add_action(doc, self.action_kind, at, b)
        elif tool == "gateway":
            ops.set_gateway(doc, at)
            ref = Ref("gateway")
        elif tool == "altar":
            ops.set_altar(doc, at)
            ref = Ref("altar")
        elif tool == "door":
            ref = ops.add_door(doc, at, self._drag_direction(press, pos), settings=cfg)
            self.status = "door added: set its target in the panel, or Shift-click a door to link"
        elif tool == "portal":
            direction = self._drag_direction(press, pos)
            if self.portal_first is None:
                self.portal_first = (at, direction or ops.default_direction(doc, at))
                self.status = "now click the other end of the portal"
                return
            (a, dir_a), self.portal_first = self.portal_first, None
            ref = ops.add_portal(doc, a, at, dir_a, direction, settings=cfg)[1]
            self.status = "portal added: two doors, each leading to the other"
        elif tool == "cave":
            made = ops.add_cave(doc, at, self._drag_direction(press, pos), settings=cfg)
            ref = made["door"]
            self.status = f"cave {doc.get(made['region'])['name']} added below the map (J jumps there)"
        elif tool == "interior":
            ref = ops.add_interior(doc, settings=cfg)
            self.view.fit(tuple(doc.get(ref)["rect"]), 0.2)
            self.status = "interior added: draw its roads, then join it with a portal"
        elif tool in ("sidhe", "creature"):
            ref = ops.add_creature(doc, at, sidhe=tool == "sidhe", settings=cfg)
        elif tool == "item":
            ref = ops.add_item(doc, at, settings=cfg)
        elif tool == "prop":
            ref = ops.add_prop(doc, at, self.prop_kind)
        elif tool == "scenery":
            ref = ops.add_scenery(doc, at)
        elif tool == "rule":
            ref = ops.add_rule(doc, at)
        elif tool == "anchor":
            ref = ops.add_anchor(doc, at)
        elif tool == "play":
            self.play_from(at)
            return
        if ref is not None:
            self.selected = ref
            self.panel.scroll = 0

    # ------------------------------------------------------------ side bars
    def _palette_rows(self) -> list[tuple[pygame.Rect, str, str]]:
        """Palette buttons: (rect, kind, name) with kind ``tool`` or ``command``."""
        rows = []
        y = 8
        for tool in TOOLS:
            rows.append((pygame.Rect(6, y, self.cfg.palette_width - 12, BUTTON_H - 3), "tool", tool.name))
            y += BUTTON_H
        y += 10
        for _, name in COMMANDS:
            rows.append((pygame.Rect(6, y, self.cfg.palette_width - 12, BUTTON_H - 3), "command", name))
            y += BUTTON_H
        return rows

    def _palette_click(self, pos: tuple[int, int]) -> None:
        """A click on the palette."""
        for rect, kind, name in self._palette_rows():
            if rect.collidepoint(pos):
                if kind == "tool":
                    self.set_tool(name)
                else:
                    self.command(name)
                return

    def _panel_click(self, pos: tuple[int, int]) -> None:
        """A click on the panel: a field, a choice or a problem."""
        problem = self.panel.click(pos, self.doc, self.selected, self._choose)
        if problem is not None and problem.ref is not None and self.doc.exists(problem.ref):
            self.tool = "select"
            self.selected = problem.ref
            self.center_on(problem.ref)
            self.status = problem.message

    def _choose(self, choice: str) -> None:
        """A tool option was picked in the panel."""
        if self.tool == "action":
            self.action_kind = choice
        elif self.tool == "prop":
            self.prop_kind = choice

    # ------------------------------------------------------------ drawing
    def draw(self) -> None:
        """Draw the whole window."""
        surf = self.window
        flagged = {p.ref for p in self.problems if p.ref is not None and p.severity == ERROR}
        self.painter.draw(surf, self.doc, self.view, self.selected, flagged, self.grid)
        self._draw_preview(surf)
        self._draw_palette(surf)
        self.panel.draw(surf, self.doc, self.selected, self.problems, self._header(),
                        self._choices())
        self._draw_status(surf)
        pygame.display.flip()

    def _header(self) -> list[str]:
        """Panel title lines."""
        name = (self.doc.path.name if self.doc.path else "untitled") + (" *" if self.doc.dirty else "")
        ref = self.selected
        if ref is None or not self.doc.exists(ref):
            tool = next(t for t in TOOLS if t.name == self.tool)
            if self.tool == "select":
                return [name, "Click a thing to see and edit it.",
                        "Keys: V R A T D P C N H K O L Y Q U M tools,",
                        "Del delete, X split road, , . turn, J door target,",
                        "Tab next region, G grid, F fit, F5 play here,",
                        "Ctrl Z/Y undo/redo, Ctrl S save, Ctrl O open."]
            return [name, f"{tool.label}: {tool.hint}"]
        rec = self.doc.get(ref)
        title = {"paths": "road", "gateway": "gateway", "altar": "altar"}.get(ref.kind, ref.kind[:-1])
        ident = rec.get("id") or rec.get("name") or rec.get("kind") if isinstance(rec, dict) else ""
        lines = [f"{title} {ident or ''}".strip(), name]
        if ref.kind == "doors":
            other = ops.partner(self.doc, ref)
            lines.append("leads to door " + self.doc.get(other)["id"] if other else "leads to a point")
        if ref.kind == "creatures" and rec.get("hunts"):
            home = rec.get("home") or ops.region_name_at(self.doc, tuple(rec["pos"])) or "no region"
            lines.append(f"hunts in {home}")
        return lines

    def _choices(self) -> tuple[list[str], str] | None:
        """The current tool's options for the panel."""
        if self.tool == "action":
            return list(ACTION_KINDS), self.action_kind
        if self.tool == "prop":
            return list(PROP_KINDS), self.prop_kind
        return None

    def _draw_preview(self, surf: pygame.Surface) -> None:
        """What the current tool is about to make."""
        clip = surf.get_clip()
        surf.set_clip(pygame.Rect(self.view.rect))
        if self.tool == "road" and self.road_pts:
            nxt = ops.axis_constrain(self.road_pts[-1], self.road_corner(self.cursor_world()))
            self.painter.preview_line(surf, self.view, [*self.road_pts, nxt])
        elif self.press is not None and self.tool in ("region", "action"):
            self.painter.preview_rect(surf, self.view, self.press.world,
                                      ops.snap_point(self.cursor_world(), self.grid))
        elif self.press is not None:
            self.painter.marker(surf, self.view, self.press.world,
                                self._drag_direction(self.press, self.mouse))
        if self.portal_first is not None:
            self.painter.marker(surf, self.view, *self.portal_first)
        surf.set_clip(clip)

    def _draw_palette(self, surf: pygame.Surface) -> None:
        """The tool buttons and the commands."""
        surf.fill(COLORS["bg"], (0, 0, self.cfg.palette_width, surf.get_height()))
        labels = {t.name: (t.label, t.key) for t in TOOLS}
        labels.update({n: (label, "") for label, n in COMMANDS})
        for rect, kind, name in self._palette_rows():
            on = kind == "tool" and name == self.tool
            pygame.draw.rect(surf, COLORS["button_on" if on else "button"], rect, border_radius=3)
            label, key = labels[name]
            surf.blit(self.panel.text(label, COLORS["text"]), (rect.x + 6, rect.y + 4))
            if key:
                k = self.panel.text(key, COLORS["dim"])
                surf.blit(k, (rect.right - k.get_width() - 5, rect.y + 4))

    def _draw_status(self, surf: pygame.Surface) -> None:
        """The status bar under the map: cursor, grid, zoom and the last message."""
        x, y, w, h = self.view.rect
        bar = pygame.Rect(x, y + h, w, STATUS_H)
        surf.fill(COLORS["edit"] if self.prompt else COLORS["bg"], bar)
        if self.prompt is not None:
            text = f"{self.prompt.label} {self.prompt.input.text}|   (Enter / Esc)"
            surf.blit(self.panel.text(text, COLORS["title"]), (bar.x + 8, bar.y + 4))
            return
        cx, cy = ops.snap_point(self.cursor_world(), self.grid)
        area = ops.region_name_at(self.doc, (cx, cy))
        info = f"{cx:g}, {cy:g}  {area}   grid {self.grid:g}  zoom {self.view.zoom:.1f}   "
        surf.blit(self.panel.text(info + self.status, COLORS["text"]), (bar.x + 8, bar.y + 4))
