"""The map being edited: world JSON with undo, redo and references.

The document *is* the JSON the game loads (see :mod:`tirnanog.world.loader`),
held as plain dicts and lists. Editing works on it directly, so anything
the editor does not understand (comments, texts, the extractor's record
ids) is saved back exactly as it was read. Saving keeps the file's indent,
line endings and trailing newline, so loading and saving an untouched map
gives the same bytes.

Every change goes through :meth:`MapDocument.edit`, which records an undo
step when the data actually changed.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

POINT_KINDS = ("gateway", "altar")
"""Top-level keys holding a single place."""

ID_KINDS = ("doors", "creatures", "items", "actions", "rules")
"""Kinds whose records carry an ``id`` that other records refer to."""


@dataclass(frozen=True)
class Ref:
    """Points at one thing in a document.

    ``kind`` is a top-level key and ``index`` the record's place in its
    list (0 for the gateway and the altar). For roads ``vertex`` picks a
    corner of the polyline and ``segment`` one of its pieces (the piece
    from vertex ``segment`` to ``segment + 1``).
    """

    kind: str
    index: int = 0
    vertex: int | None = None
    segment: int | None = None

    @property
    def whole(self) -> Ref:
        """The whole record (a road rather than one of its corners)."""
        return Ref(self.kind, self.index)

    @property
    def corner(self) -> int:
        """``vertex``, for operations on a road corner."""
        if self.vertex is None:
            raise ValueError(f"{self} is not a road corner")
        return self.vertex

    @property
    def piece(self) -> int:
        """``segment``, for operations on a road piece."""
        if self.segment is None:
            raise ValueError(f"{self} is not a road piece")
        return self.segment


def num(v: float) -> int | float:
    """``v`` as JSON likes it: an int when whole, else a float rounded to
    6 places (enough for eighths, free of float noise)."""
    r = round(float(v), 6)
    return int(r) if r.is_integer() else r


def point(x: float, y: float) -> list[int | float]:
    """``[x, y]`` for JSON."""
    return [num(x), num(y)]


def blank_map() -> dict[str, Any]:
    """A new map: the gateway on a short road inside one area."""
    return {
        "gateway": {"pos": [0, 0], "facing": "N"},
        "altar": [0, 0],
        "paths": [[[-8, 0], [8, 0]]],
        "regions": [{"name": "THE GATEWAY", "rect": [-10, -3, 10, 3],
                     "style": {"bg": 0, "sky": 13, "ground": 32}}],
        "props": [], "items": [], "creatures": [], "doors": [], "rules": [],
    }


class MapDocument:
    """A map being edited, with its file and its undo history."""

    def __init__(self, data: dict[str, Any] | None = None, path: Path | None = None,
                 undo_depth: int = 200) -> None:
        """Edit ``data`` (default: :func:`blank_map`), read from ``path``."""
        self.data: dict[str, Any] = data if data is not None else blank_map()
        self.path = path
        self.undo_depth = undo_depth
        self.revision = 0           # bumped on every change: views redraw, checks rerun
        self.dirty = False          # changed since loading or saving
        self._undo: list[str] = []
        self._redo: list[str] = []
        self._indent: int | None = 1
        self._newline = "\n"
        self._final_newline = False
        self._ascii = True
        self._open = 0              # unfinished changes (see begin)

    # ------------------------------------------------------------ files
    @classmethod
    def load(cls, path: str | Path, undo_depth: int = 200) -> MapDocument:
        """Open a map file, remembering how it is formatted."""
        path = Path(path)
        raw = path.read_bytes().decode("utf-8")
        doc = cls(json.loads(raw), path, undo_depth)
        doc._newline = "\r\n" if "\r\n" in raw else "\n"
        doc._final_newline = raw.endswith(("\n", "\r\n"))
        doc._ascii = raw.isascii()
        lines = raw.splitlines()
        if len(lines) > 1:
            second = lines[1]
            doc._indent = len(second) - len(second.lstrip(" "))
        else:
            doc._indent = None
        return doc

    def to_json(self) -> str:
        """The map as text, formatted like the file it came from."""
        text = json.dumps(self.data, indent=self._indent, ensure_ascii=self._ascii)
        if self._final_newline:
            text += "\n"
        return text.replace("\n", self._newline)

    def save(self, path: str | Path | None = None) -> Path:
        """Write the map to ``path`` (default: where it came from)."""
        target = Path(path) if path is not None else self.path
        if target is None:
            raise ValueError("no file name to save to")
        with open(target, "w", encoding="utf-8", newline="") as f:
            f.write(self.to_json())
        self.path = target
        self.dirty = False
        return target

    # ------------------------------------------------------------ records
    def records(self, kind: str) -> list:
        """The list of records of ``kind`` (created empty if missing)."""
        return self.data.setdefault(kind, [])

    def get(self, ref: Ref) -> Any:
        """The record ``ref`` points at, or None if it is gone."""
        if ref.kind in POINT_KINDS:
            return self.data.get(ref.kind)
        items = self.data.get(ref.kind, [])
        return items[ref.index] if 0 <= ref.index < len(items) else None

    def exists(self, ref: Ref) -> bool:
        """True if ``ref`` still points at something."""
        rec = self.get(ref)
        if rec is None:
            return False
        if ref.kind == "paths" and ref.vertex is not None:
            return 0 <= ref.vertex < len(rec)
        if ref.kind == "paths" and ref.segment is not None:
            return 0 <= ref.segment < len(rec) - 1
        return True

    def ids(self, kind: str) -> set[str]:
        """Every id used by records of ``kind``."""
        return {r["id"] for r in self.data.get(kind, []) if isinstance(r, dict) and "id" in r}

    def find(self, kind: str, ident: str) -> Ref | None:
        """The record of ``kind`` with id (or, for regions, name) ``ident``."""
        key = "name" if kind == "regions" else "id"
        for i, r in enumerate(self.data.get(kind, [])):
            if isinstance(r, dict) and r.get(key) == ident:
                return Ref(kind, i)
        return None

    def unique_id(self, kind: str, base: str) -> str:
        """``base`` with the smallest number that makes it a new id."""
        used = self.ids(kind)
        n = 1
        while f"{base}_{n}" in used:
            n += 1
        return f"{base}_{n}"

    # ------------------------------------------------------------ history
    @contextmanager
    def edit(self) -> Iterator[dict[str, Any]]:
        """Change the data inside a ``with`` block; one undo step if it changed.

        If the block raises, the data is put back as it was.
        """
        if self._open:                  # inside a drag: it makes the undo step
            yield self.data
            return
        before = self.begin()
        try:
            yield self.data
        except BaseException:
            self.cancel(before)
            raise
        self.commit(before)

    def begin(self) -> str:
        """Start a change made in several moves (a drag): the state to
        hand to :meth:`restore`, :meth:`commit` or :meth:`cancel`. Edits
        until then make no undo steps of their own."""
        self._open += 1
        return json.dumps(self.data)

    def restore(self, before: str) -> None:
        """Go back to ``before`` within an unfinished change (a drag
        reapplies its whole move from the start each time)."""
        self.data = json.loads(before)
        self.touch()

    def cancel(self, before: str) -> None:
        """Abandon a change begun at ``before``."""
        self._open = max(0, self._open - 1)
        self.restore(before)

    def touch(self) -> None:
        """Note a move of an unfinished change, so views redraw."""
        self.revision += 1

    def commit(self, before: str) -> bool:
        """Finish a change begun at ``before``: one undo step if the data
        differs. True if it did."""
        self._open = max(0, self._open - 1)
        if json.dumps(self.data) == before:
            return False
        self._undo.append(before)
        del self._undo[:-self.undo_depth]
        self._redo.clear()
        self._changed()
        return True

    def _changed(self) -> None:
        """Note a change for the views and the save prompt."""
        self.revision += 1
        self.dirty = True

    @property
    def can_undo(self) -> bool:
        """True if there is a change to undo."""
        return bool(self._undo)

    @property
    def can_redo(self) -> bool:
        """True if there is an undone change to redo."""
        return bool(self._redo)

    def undo(self) -> bool:
        """Go back one change. False if there was none."""
        if not self._undo:
            return False
        self._redo.append(json.dumps(self.data))
        self.data = json.loads(self._undo.pop())
        self._changed()
        return True

    def redo(self) -> bool:
        """Redo the last undone change. False if there was none."""
        if not self._redo:
            return False
        self._undo.append(json.dumps(self.data))
        self.data = json.loads(self._redo.pop())
        self._changed()
        return True
