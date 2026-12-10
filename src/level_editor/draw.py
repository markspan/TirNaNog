"""Drawing the map top-down: regions, roads, doors, creatures and the rest.

North is up. Regions are tinted by their backdrop (open land, interior,
cave), roads are thick lines, doors are arrows showing the way their stub
leads, with a line to where they lead while selected. Things with a
problem get a red ring.
"""

from __future__ import annotations

import contextlib
import itertools
import math

import pygame

from tirnanog.geometry import Facing

from . import ops
from .document import MapDocument, Ref
from .view import Viewport

Color = tuple[int, int, int]

MAP_COLORS: dict[str, Color] = {
    "bg": (18, 20, 24), "grid": (30, 33, 40), "grid_major": (42, 46, 56),
    "axis": (70, 60, 60), "road": (215, 190, 120), "road_sel": (255, 240, 160),
    "vertex": (255, 255, 255), "land": (40, 80, 45), "interior": (95, 70, 45),
    "cave": (70, 70, 85), "region_line": (120, 140, 120), "label": (200, 205, 210),
    "door": (120, 220, 255), "door_locked": (255, 120, 90), "door_hidden": (150, 150, 200),
    "link": (120, 220, 255), "creature": (130, 170, 255), "sidhe": (255, 80, 80),
    "item": (255, 225, 60), "prop": (110, 150, 100), "scenery": (150, 120, 170),
    "action": (200, 110, 230), "anchor": (180, 180, 180), "rule": (255, 160, 60),
    "gateway": (255, 255, 255), "altar": (255, 200, 255), "selection": (255, 255, 0),
    "problem": (255, 60, 60), "preview": (255, 255, 255), "scatter": (90, 120, 90),
}

BG_COLORS = {0: "land", 1: "interior", 2: "cave"}


class MapPainter:
    """Draws a document into the map view."""

    def __init__(self, font: pygame.font.Font) -> None:
        """Label with ``font``."""
        self.font = font
        self._labels: dict[tuple[str, Color], pygame.Surface] = {}

    def label(self, s: str, color: Color = MAP_COLORS["label"]) -> pygame.Surface:
        """``s`` rendered (cached)."""
        key = (s, color)
        surf = self._labels.get(key)
        if surf is None:
            if len(self._labels) > 3000:
                self._labels.clear()
            surf = self._labels[key] = self.font.render(s, True, color)
        return surf

    # ------------------------------------------------------------ whole map
    def draw(self, surf: pygame.Surface, doc: MapDocument, view: Viewport,
             selected: Ref | None, flagged: set[Ref], grid: float) -> None:
        """Draw everything, ``selected`` highlighted, ``flagged`` ringed."""
        clip = surf.get_clip()
        surf.set_clip(pygame.Rect(view.rect))
        surf.fill(MAP_COLORS["bg"], view.rect)
        self._grid(surf, view, grid)
        data = doc.data
        sel = selected.whole if selected else None
        for i, rec in enumerate(data.get("regions", [])):
            self._region(surf, view, rec, Ref("regions", i) == sel)
        for i, rec in enumerate(data.get("scatter", [])):
            self._rect(surf, view, rec.get("rect"), MAP_COLORS["scatter"],
                       Ref("scatter", i) == sel, f"{rec.get('kind')} x{rec.get('count')}")
        for i, rec in enumerate(data.get("actions", [])):
            self._rect(surf, view, rec.get("zone"), MAP_COLORS["action"],
                       Ref("actions", i) == sel, None)
        for i, line in enumerate(data.get("paths", [])):
            self._road(surf, view, line, selected if sel == Ref("paths", i) else None)
        for i, rec in enumerate(data.get("doors", [])):
            self._door(surf, view, doc, Ref("doors", i), rec, Ref("doors", i) == sel)
        for kind, color in (("props", "prop"), ("scenery", "scenery"), ("anchors", "anchor")):
            for i, rec in enumerate(data.get(kind, [])):
                if rec.get("pos"):
                    self._dot(surf, view, rec["pos"], MAP_COLORS[color], 3,
                              Ref(kind, i) == sel, rec.get("kind") or rec.get("name"))
        for i, rec in enumerate(data.get("rules", [])):
            if rec.get("at"):
                self._diamond(surf, view, rec["at"], MAP_COLORS["rule"], Ref("rules", i) == sel)
        for i, rec in enumerate(data.get("actions", [])):
            if rec.get("pos"):
                self._diamond(surf, view, rec["pos"], MAP_COLORS["action"],
                              Ref("actions", i) == sel, rec.get("kind"))
        for i, rec in enumerate(data.get("items", [])):
            if rec.get("pos"):
                self._item(surf, view, rec, Ref("items", i) == sel)
        for i, rec in enumerate(data.get("creatures", [])):
            self._creature(surf, view, doc, rec, Ref("creatures", i) == sel)
        if "altar" in data:
            self._diamond(surf, view, data["altar"], MAP_COLORS["altar"], sel == Ref("altar"), "altar")
        if "gateway" in data:
            self._gateway(surf, view, data["gateway"], sel == Ref("gateway"))
        for ref in flagged:
            at = ops.position(doc, ref) if doc.exists(ref) else None
            if at is not None:
                s = view.to_screen(at)
                pygame.draw.circle(surf, MAP_COLORS["problem"], s, 11, 2)
        surf.set_clip(clip)

    def _grid(self, surf: pygame.Surface, view: Viewport, grid: float) -> None:
        """Grid lines at ``grid`` spacing (coarser when they would crowd),
        every eighth one brighter, and the axes."""
        step = grid
        while step * view.zoom < 8:
            step *= 2
        x0, y0, x1, y1 = view.visible()
        rx, ry, rw, rh = view.rect
        k = math.floor(x0 / step)
        while k * step <= x1:
            sx = view.to_screen((k * step, 0))[0]
            color = MAP_COLORS["grid_major"] if k % 8 == 0 else MAP_COLORS["grid"]
            pygame.draw.line(surf, MAP_COLORS["axis"] if k == 0 else color,
                             (sx, ry), (sx, ry + rh))
            k += 1
        k = math.floor(y0 / step)
        while k * step <= y1:
            sy = view.to_screen((0, k * step))[1]
            color = MAP_COLORS["grid_major"] if k % 8 == 0 else MAP_COLORS["grid"]
            pygame.draw.line(surf, MAP_COLORS["axis"] if k == 0 else color,
                             (rx, sy), (rx + rw, sy))
            k += 1

    # ------------------------------------------------------------ pieces
    def _screen_rect(self, view: Viewport, rect: list) -> pygame.Rect:
        """A world rectangle on screen."""
        a = view.to_screen((rect[0], rect[3]))
        b = view.to_screen((rect[2], rect[1]))
        return pygame.Rect(round(a[0]), round(a[1]), max(1, round(b[0] - a[0])),
                           max(1, round(b[1] - a[1])))

    def _region(self, surf: pygame.Surface, view: Viewport, rec: dict, selected: bool) -> None:
        """A region: tinted by its backdrop, outlined, named."""
        rect = rec.get("rect")
        if not rect or len(rect) != 4:
            return
        r = self._screen_rect(view, rect)
        if not r.colliderect(pygame.Rect(view.rect)):
            return
        bg = (rec.get("style") or {}).get("bg", 0)
        tint = pygame.Surface(r.size, pygame.SRCALPHA)
        tint.fill((*MAP_COLORS[BG_COLORS.get(bg, "land")], 70))
        surf.blit(tint, r.topleft)
        pygame.draw.rect(surf, MAP_COLORS["selection"] if selected else MAP_COLORS["region_line"],
                         r, 2 if selected else 1)
        if r.w > 40 and r.h > 14:
            name = self.label(str(rec.get("name", "")))
            surf.blit(name, (r.x + 3, r.y + 2), pygame.Rect(0, 0, r.w - 6, name.get_height()))
        if selected:
            for c in ops.corners(rect):
                pygame.draw.rect(surf, MAP_COLORS["selection"],
                                 pygame.Rect(0, 0, 7, 7).move(view.to_screen(c)).move(-3, -3))

    def _rect(self, surf: pygame.Surface, view: Viewport, rect: list | None, color: Color,
              selected: bool, text: str | None) -> None:
        """An action zone or a scatter area: an outline."""
        if not rect or len(rect) != 4:
            return
        r = self._screen_rect(view, rect)
        pygame.draw.rect(surf, MAP_COLORS["selection"] if selected else color, r, 1)
        if text and r.w > 40:
            surf.blit(self.label(text, color), (r.x + 3, r.bottom - 16))
        if selected:
            for c in ops.corners(rect):
                pygame.draw.rect(surf, MAP_COLORS["selection"],
                                 pygame.Rect(0, 0, 7, 7).move(view.to_screen(c)).move(-3, -3))

    def _road(self, surf: pygame.Surface, view: Viewport, line: list, selected: Ref | None) -> None:
        """A road; its corners when selected or close up."""
        pts = [view.to_screen(p) for p in line]
        if len(pts) < 2:
            return
        width = max(2, min(6, round(view.zoom * 0.2)))
        color = MAP_COLORS["road_sel"] if selected else MAP_COLORS["road"]
        for k, (a, b) in enumerate(itertools.pairwise(pts)):
            seg_sel = selected is not None and selected.segment == k
            pygame.draw.line(surf, MAP_COLORS["selection"] if seg_sel else color, a, b,
                             width + (2 if seg_sel else 0))
        if selected or view.zoom >= 12:
            for j, p in enumerate(pts):
                on = selected is not None and selected.vertex == j
                pygame.draw.circle(surf, MAP_COLORS["selection"] if on else MAP_COLORS["vertex"],
                                   p, 4 if on else 2)

    def _arrow(self, surf: pygame.Surface, at: tuple[float, float], facing: Facing,
               color: Color, size: float) -> None:
        """A small arrow at screen point ``at`` pointing ``facing`` (north up)."""
        v = facing.vector
        dx, dy = v.x, -v.y
        tip = (at[0] + dx * size, at[1] + dy * size)
        left = (at[0] - dy * size * 0.5, at[1] + dx * size * 0.5)
        right = (at[0] + dy * size * 0.5, at[1] - dx * size * 0.5)
        pygame.draw.polygon(surf, color, [tip, left, right])

    def _door(self, surf: pygame.Surface, view: Viewport, doc: MapDocument, ref: Ref,
              rec: dict, selected: bool) -> None:
        """A door: its stub and an arrow the way it leads; when selected a
        line to its target and the target's arrival arrow."""
        try:
            facing = Facing.parse(rec["direction"])
            p = rec["pos"]
        except (KeyError, ValueError, TypeError, AttributeError):
            return
        if rec.get("locked"):
            color = MAP_COLORS["door_locked"]
        elif rec.get("visible", True) is False:
            color = MAP_COLORS["door_hidden"]
        else:
            color = MAP_COLORS["door"]
        s = view.to_screen(p)
        end = view.to_screen((p[0] + facing.vector.x * 0.875, p[1] + facing.vector.y * 0.875))
        pygame.draw.line(surf, color, s, end, 2)
        self._arrow(surf, end, facing, color, max(6, min(12, view.zoom * 0.5)))
        pygame.draw.circle(surf, MAP_COLORS["selection"] if selected else color, s, 5 if selected else 3)
        if selected and rec.get("target"):
            t = view.to_screen(rec["target"])
            pygame.draw.line(surf, MAP_COLORS["link"], s, t, 1)
            pygame.draw.circle(surf, MAP_COLORS["link"], t, 6, 1)
            how = rec.get("target_facing") or rec.get("exit_heading")
            if how:
                with contextlib.suppress(ValueError):
                    self._arrow(surf, t, Facing.parse(how), MAP_COLORS["link"], 10)
        if view.zoom >= 16 or selected:
            surf.blit(self.label(str(rec.get("id", "")), color), (s[0] + 6, s[1] + 4))

    def _dot(self, surf: pygame.Surface, view: Viewport, p: list, color: Color, r: int,
             selected: bool, text: str | None = None) -> None:
        """A small round marker."""
        s = view.to_screen(p)
        pygame.draw.circle(surf, color, s, r)
        if selected:
            pygame.draw.circle(surf, MAP_COLORS["selection"], s, r + 4, 2)
        if text and (view.zoom >= 20 or selected):
            surf.blit(self.label(str(text), color), (s[0] + 5, s[1] - 14))

    def _diamond(self, surf: pygame.Surface, view: Viewport, p: list, color: Color,
                 selected: bool, text: str | None = None) -> None:
        """A diamond marker (rules, actions, the altar)."""
        x, y = view.to_screen(p)
        pygame.draw.polygon(surf, color, [(x, y - 6), (x + 6, y), (x, y + 6), (x - 6, y)], 2)
        if selected:
            pygame.draw.circle(surf, MAP_COLORS["selection"], (x, y), 10, 2)
        if text and (view.zoom >= 16 or selected):
            surf.blit(self.label(str(text), color), (x + 8, y - 14))

    def _item(self, surf: pygame.Surface, view: Viewport, rec: dict, selected: bool) -> None:
        """An item lying on the ground: a square with its name close up."""
        x, y = view.to_screen(rec["pos"])
        pygame.draw.rect(surf, MAP_COLORS["item"], (x - 4, y - 4, 8, 8))
        if selected:
            pygame.draw.circle(surf, MAP_COLORS["selection"], (x, y), 10, 2)
        if view.zoom >= 14 or selected:
            surf.blit(self.label(str(rec.get("name", "")), MAP_COLORS["item"]), (x + 7, y - 16))

    def _creature(self, surf: pygame.Surface, view: Viewport, doc: MapDocument, rec: dict,
                  selected: bool) -> None:
        """A creature: a disc (red for a Sidhe) with its heading; a selected
        Sidhe outlines its home region."""
        try:
            p = rec["pos"]
            heading = Facing.parse(rec.get("heading", "E"))
        except (KeyError, ValueError, TypeError, AttributeError):
            return
        sidhe = bool(rec.get("hunts"))
        color = MAP_COLORS["sidhe" if sidhe else "creature"]
        s = view.to_screen(p)
        pygame.draw.circle(surf, color, s, 7)
        self._arrow(surf, (s[0] + heading.vector.x * 7, s[1] - heading.vector.y * 7),
                    heading, color, 7)
        if sidhe:
            surf.blit(self.label("S", (0, 0, 0)), (s[0] - 4, s[1] - 8))
        if selected:
            pygame.draw.circle(surf, MAP_COLORS["selection"], s, 12, 2)
            if sidhe:
                home = rec.get("home") or ops.region_name_at(doc, tuple(p))
                ref = doc.find("regions", home) if home else None
                if ref is not None:
                    r = self._screen_rect(view, doc.get(ref)["rect"])
                    pygame.draw.rect(surf, MAP_COLORS["sidhe"], r, 2)
        if view.zoom >= 14 or selected:
            surf.blit(self.label(str(rec.get("name", "")), color), (s[0] + 9, s[1] - 18))

    def _gateway(self, surf: pygame.Surface, view: Viewport, gate: dict, selected: bool) -> None:
        """The gateway: a star with the starting camera."""
        try:
            x, y = view.to_screen(gate["pos"])
            facing = Facing.parse(gate.get("facing", "N"))
        except (KeyError, ValueError, TypeError, AttributeError):
            return
        pts = []
        for k in range(10):
            a = math.pi / 2 + k * math.pi / 5
            rad = 10 if k % 2 == 0 else 4
            pts.append((x + rad * math.cos(a), y - rad * math.sin(a)))
        pygame.draw.polygon(surf, MAP_COLORS["gateway"], pts, 0 if selected else 2)
        self._arrow(surf, (x + facing.vector.x * 12, y - facing.vector.y * 12), facing,
                    MAP_COLORS["gateway"], 8)
        if selected:
            pygame.draw.circle(surf, MAP_COLORS["selection"], (x, y), 14, 2)

    # ------------------------------------------------------------ previews
    def preview_line(self, surf: pygame.Surface, view: Viewport, pts: list) -> None:
        """A road being drawn."""
        if len(pts) >= 2:
            pygame.draw.lines(surf, MAP_COLORS["preview"], False,
                              [view.to_screen(p) for p in pts], 2)
        for p in pts:
            pygame.draw.circle(surf, MAP_COLORS["preview"], view.to_screen(p), 3)

    def preview_rect(self, surf: pygame.Surface, view: Viewport, a: tuple, b: tuple) -> None:
        """A rectangle being dragged out."""
        pygame.draw.rect(surf, MAP_COLORS["preview"], self._screen_rect(view, ops.norm_rect(a, b)), 1)

    def marker(self, surf: pygame.Surface, view: Viewport, p: tuple, facing: str | None = None) -> None:
        """Where a door or a portal end will go."""
        s = view.to_screen(p)
        pygame.draw.circle(surf, MAP_COLORS["preview"], s, 6, 2)
        if facing:
            self._arrow(surf, s, Facing.parse(facing), MAP_COLORS["preview"], 14)
