"""The right-hand side of the editor: the selected thing's properties and
the live list of problems, plus the one-line text input both use.

The panel shows what the document holds, field by field
(:func:`~.schema.fields_for`). A click toggles a yes/no field, turns a
direction, or opens the field for typing; Enter stores the typed text
through :func:`~.ops.set_field`, so every change can be undone.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import pygame

from tirnanog.geometry import Facing

from . import ops
from .checks import ERROR, Problem
from .document import MapDocument, Ref
from .schema import Field, fields_for, format_value, parse_value

Color = tuple[int, int, int]

COLORS: dict[str, Color] = {
    "bg": (28, 30, 36), "text": (225, 225, 225), "dim": (120, 124, 134),
    "key": (150, 190, 255), "edit": (60, 64, 90), "error": (255, 110, 100),
    "warning": (240, 200, 90), "rule": (60, 64, 74), "title": (255, 255, 255),
    "button": (52, 56, 68), "button_on": (80, 110, 170),
}


class TextInput:
    """One line of typed text: letters, Backspace, Enter, Esc."""

    def __init__(self, text: str = "") -> None:
        """Start with ``text``, the cursor at its end."""
        self.text = text

    def handle(self, event: pygame.event.Event) -> str | None:
        """Take a key or text event: ``"commit"`` on Enter, ``"cancel"`` on
        Esc, else None."""
        if event.type == pygame.TEXTINPUT:
            self.text += event.text
        elif event.type == pygame.KEYDOWN:
            if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                return "commit"
            if event.key == pygame.K_ESCAPE:
                return "cancel"
            if event.key == pygame.K_BACKSPACE:
                if event.mod & pygame.KMOD_CTRL:
                    self.text = self.text.rstrip().rsplit(" ", 1)[0] if " " in self.text.strip() else ""
                else:
                    self.text = self.text[:-1]
            elif event.key == pygame.K_v and event.mod & pygame.KMOD_CTRL:
                self.text += _clipboard()
        return None


def _clipboard() -> str:
    """Text on the clipboard, if pygame can read it."""
    try:
        return pygame.scrap.get_text() or ""
    except (pygame.error, AttributeError):
        return ""


@dataclass
class Row:
    """A line of the panel and what clicking it does."""

    rect: pygame.Rect
    field: Field | None = None
    problem: Problem | None = None
    choice: str | None = None


class Panel:
    """Properties of the selection, tool options and problems."""

    def __init__(self, rect: pygame.Rect, font: pygame.font.Font) -> None:
        """Draw into ``rect`` of the window with ``font``."""
        self.rect = rect
        self.font = font
        self.line = font.get_linesize() + 3
        self.rows: list[Row] = []
        self.editing: Field | None = None
        self.input: TextInput | None = None
        self.error = ""
        self.scroll = 0
        self.problem_scroll = 0
        self._cache: dict[tuple[str, Color], pygame.Surface] = {}

    # ------------------------------------------------------------ text
    def text(self, s: str, color: Color) -> pygame.Surface:
        """``s`` rendered (cached)."""
        key = (s, color)
        surf = self._cache.get(key)
        if surf is None:
            if len(self._cache) > 4000:
                self._cache.clear()
            surf = self._cache[key] = self.font.render(s, True, color)
        return surf

    def _fit(self, s: str, width: int) -> str:
        """``s`` cut to fit ``width`` pixels."""
        if self.font.size(s)[0] <= width:
            return s
        while s and self.font.size(s + "...")[0] > width:
            s = s[:-1]
        return s + "..."

    # ------------------------------------------------------------ editing
    def start_edit(self, field: Field, value: Any) -> None:
        """Open ``field`` for typing, starting from its current value."""
        self.editing = field
        self.input = TextInput(format_value(field.type, value))
        self.error = ""
        pygame.key.start_text_input()

    def stop_edit(self) -> None:
        """Close the field being typed in."""
        self.editing = None
        self.input = None
        pygame.key.stop_text_input()

    def handle_key(self, event: pygame.event.Event, doc: MapDocument, ref: Ref | None) -> bool:
        """Feed a key to the field being typed in. True if it was taken."""
        if self.input is None or self.editing is None or ref is None:
            return False
        result = self.input.handle(event)
        if result == "cancel":
            self.stop_edit()
            self.error = ""
        elif result == "commit":
            field = self.editing
            try:
                value = parse_value(field.type, self.input.text)
            except ValueError as e:
                self.error = f"{field.name}: {e}"
                return True
            if value is None and field.required:
                self.error = f"{field.name} is required"
                return True
            ops.set_field(doc, ref, field.name, value)
            self.stop_edit()
            self.error = ""
        return True

    def click(self, pos: tuple[int, int], doc: MapDocument, ref: Ref | None,
              choose: Callable[[str], None]) -> Problem | None:
        """Act on a click at ``pos``. A clicked problem is returned, for the
        window to show where it is; a clicked choice goes to ``choose``."""
        for row in self.rows:
            if not row.rect.collidepoint(pos):
                continue
            if row.problem is not None:
                return row.problem
            if row.choice is not None:
                choose(row.choice)
                return None
            if row.field is not None and ref is not None and doc.get(ref) is not None:
                self._click_field(row.field, doc, ref)
            return None
        if self.input is not None:
            self.stop_edit()
        return None

    def _click_field(self, field: Field, doc: MapDocument, ref: Ref) -> None:
        """Toggle, turn or open a field."""
        rec = doc.get(ref)
        value = rec.get(field.name) if isinstance(rec, dict) else None
        if field.type == "bool":
            ops.set_field(doc, ref, field.name, not bool(value))
        elif field.type == "facing":
            if value is None:
                nxt: str | None = "N"
            else:
                f = Facing.parse(value)
                nxt = None if (f is Facing.WEST and not field.required) else f.rotated(1).letter
            ops.set_field(doc, ref, field.name, nxt)
        else:
            self.start_edit(field, value)

    # ------------------------------------------------------------ drawing
    def draw(self, surf: pygame.Surface, doc: MapDocument, ref: Ref | None,
             problems: list[Problem], header: list[str],
             choices: tuple[list[str], str] | None = None) -> None:
        """Draw the panel: ``header`` lines, the fields of ``ref`` (or the
        tool's ``choices`` and the current one), then ``problems``."""
        r = self.rect
        surf.fill(COLORS["bg"], r)
        pygame.draw.line(surf, COLORS["rule"], r.topleft, r.bottomleft)
        self.rows = []
        x, w = r.x + 10, r.w - 20
        split = r.y + int(r.h * 0.62)
        y = r.y + 8
        for i, h in enumerate(header):
            surf.blit(self.text(self._fit(h, w), COLORS["title" if i == 0 else "dim"]), (x, y))
            y += self.line
        y += 4
        rec = doc.get(ref) if ref is not None else None
        clip = surf.get_clip()
        surf.set_clip(pygame.Rect(r.x, y, r.w, split - y - 4))
        if ref is not None and rec is not None:
            if ref.kind == "paths":
                y = self._draw_road(surf, doc, ref, x, y, w)
            elif ref.kind == "altar":
                surf.blit(self.text(f"at {format_value('vec', rec)}", COLORS["text"]), (x, y))
            else:
                y = self._draw_fields(surf, ref.kind, rec, x, y - self.scroll * self.line, w)
        elif choices:
            options, current = choices
            for opt in options:
                row = pygame.Rect(x, y, w, self.line)
                if opt == current:
                    surf.fill(COLORS["button_on"], row)
                surf.blit(self.text(opt, COLORS["text"]), (x + 4, y + 1))
                self.rows.append(Row(row, choice=opt))
                y += self.line
        surf.set_clip(clip)
        if self.error:
            surf.blit(self.text(self._fit(self.error, w), COLORS["error"]), (x, split - self.line))
        self._draw_problems(surf, problems, x, split, w)

    def _draw_road(self, surf: pygame.Surface, doc: MapDocument, ref: Ref,
                   x: int, y: int, w: int) -> int:
        """A road's corners, one a line."""
        line = doc.get(ref.whole)
        for j, p in enumerate(line):
            mark = ">" if ref.vertex == j or ref.segment in (j, j - 1) else " "
            surf.blit(self.text(f"{mark} {j}: {format_value('vec', p)}", COLORS["text"]), (x, y))
            y += self.line
        tip = "drag a corner or piece; Shift drags the road; X splits; Del removes"
        surf.blit(self.text(self._fit(tip, w), COLORS["dim"]), (x, y + 4))
        return y

    def _draw_fields(self, surf: pygame.Surface, kind: str, rec: dict,
                     x: int, y: int, w: int) -> int:
        """One line per field: the name, then the value (or the text being typed)."""
        name_w = 118
        for field in fields_for(kind, rec):
            row = pygame.Rect(x, y, w, self.line)
            has = field.name in rec
            if self.input is not None and self.editing is not None \
                    and self.editing.name == field.name:
                surf.fill(COLORS["edit"], row)
                value = self.input.text + "|"
                color = COLORS["title"]
            else:
                value = format_value(field.type, rec.get(field.name)) if has else "-"
                color = COLORS["text"] if has else COLORS["dim"]
            label = field.name + ("*" if field.required else "")
            surf.blit(self.text(label, COLORS["key"] if has else COLORS["dim"]), (x, y + 1))
            surf.blit(self.text(self._fit(value, w - name_w), color), (x + name_w, y + 1))
            self.rows.append(Row(row, field=field))
            y += self.line
        return y

    def _draw_problems(self, surf: pygame.Surface, problems: list[Problem],
                       x: int, y: int, w: int) -> None:
        """The problems list, errors in red, warnings in yellow."""
        r = self.rect
        pygame.draw.line(surf, COLORS["rule"], (r.x, y), (r.right, y))
        n_err = sum(p.severity == ERROR for p in problems)
        title = (f"{n_err} errors, {len(problems) - n_err} warnings" if problems
                 else "no problems: the map loads")
        surf.blit(self.text(title, COLORS["error"] if n_err else COLORS["text"]), (x, y + 6))
        y += 6 + self.line
        rows = max(1, (r.bottom - y) // self.line)
        self.problem_scroll = max(0, min(self.problem_scroll, len(problems) - rows))
        for p in problems[self.problem_scroll:self.problem_scroll + rows]:
            row = pygame.Rect(x, y, w, self.line)
            color = COLORS["error"] if p.severity == ERROR else COLORS["warning"]
            surf.blit(self.text(self._fit(p.message, w), color), (x, y + 1))
            self.rows.append(Row(row, problem=p))
            y += self.line

    def wheel(self, pos: tuple[int, int], dy: int) -> None:
        """Scroll the fields or the problems under ``pos``."""
        if pos[1] > self.rect.y + self.rect.h * 0.62:
            self.problem_scroll = max(0, self.problem_scroll - dy * 3)
        else:
            self.scroll = max(0, self.scroll - dy * 2)
