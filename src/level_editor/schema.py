"""What each kind of thing has: fields for the property panel and the
data a new action of each kind starts with.

The field lists follow the loader's schema (:mod:`tirnanog.world.loader`).
Each field has a type that says how the panel shows it and how typed
text becomes JSON again (:func:`parse_value`, :func:`format_value`).
Keys a record has but the list does not name are shown too, as raw JSON,
so nothing is hidden or lost.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from tirnanog.geometry import Facing

from .document import num


@dataclass(frozen=True)
class Field:
    """One key of a record.

    ``type`` is one of ``str``, ``int``, ``float``, ``bool``, ``facing``,
    ``vec`` (``[x, y]``), ``rect`` (``[x0, y0, x1, y1]``), ``tags`` (a
    list of words), ``ref:<kind>`` (the id of an item, creature or region)
    or ``json`` (anything). ``required`` fields cannot be removed.
    """

    name: str
    type: str = "json"
    required: bool = False
    help: str = ""


def _f(name: str, type_: str = "json", required: bool = False, help_: str = "") -> Field:
    """Shorthand for :class:`Field`."""
    return Field(name, type_, required, help_)


FIELDS: dict[str, tuple[Field, ...]] = {
    "gateway": (_f("pos", "vec", True, "where the hero starts and reforms"),
                _f("facing", "facing", True, "the camera at the start")),
    "altar": (),
    "paths": (),
    "regions": (_f("name", "str", True, "shown in the status panel"),
                _f("rect", "rect", True, "x0 y0 x1 y1; listed earlier wins"),
                _f("style", "json", help_='{"bg": 0 land, 1 interior, 2 cave, "sky", "ground"}')),
    "doors": (_f("id", "str", True),
              _f("pos", "vec", True, "the doorway, on a road"),
              _f("direction", "facing", True, "the way the stub road leads"),
              _f("target", "vec", True, "where the hero arrives, on a road"),
              _f("target_facing", "facing", help_="camera on arrival (walking right)"),
              _f("exit_heading", "facing", help_="else: walk on this way on arrival"),
              _f("key", "ref:items", help_="item that unlocks it"),
              _f("locked", "bool"), _f("visible", "bool", help_="false: an invisible door"),
              _f("symbol", "str", help_="glyph painted on the door")),
    "creatures": (_f("id", "str", True), _f("name", "str", True),
                  _f("pos", "vec", True), _f("heading", "facing"),
                  _f("hunts", "bool", help_="a Sidhe: hunts the hero in its home area"),
                  _f("home", "ref:regions", help_="Sidhe area (default: where it stands)"),
                  _f("leads", "json", help_='{"charm": tag, "to": [x, y], "restart": [x, y]}'),
                  _f("hostile", "bool"), _f("rating", "float"), _f("sight", "float"),
                  _f("speed", "float"), _f("wants", "ref:items"), _f("gives", "ref:items"),
                  _f("says", "str"), _f("sprite", "str"), _f("tags", "tags"),
                  _f("guard", "bool", help_="bars the road")),
    "items": (_f("id", "str", True), _f("name", "str", True),
              _f("pos", "vec", help_="on the ground (else held or hidden)"),
              _f("holder", "ref:creatures", help_='a creature id, or "hero"'),
              _f("attack", "int"), _f("defence", "int"),
              _f("power", "int", help_="weapon power; 2 in all makes a Sidhe vanish"),
              _f("tags", "tags"), _f("sprite", "str"), _f("gfx", "int"),
              _f("protects", "json", help_='[{"tag": t, "region": name?}]'),
              _f("banishes", "tags"), _f("invisible", "bool"), _f("description", "str")),
    "props": (_f("kind", "str", True, "tree, stone, hut, altar, reeds, cave_mouth, ..."),
              _f("pos", "vec", True), _f("scale", "float")),
    "scenery": (_f("area", "str", True), _f("pos", "vec", True), _f("bitmap", "int"),
                _f("flip", "bool"), _f("action", "bool"), _f("half", "float"),
                _f("items", "json"), _f("doors", "json")),
    "actions": (_f("id", "str", True), _f("kind", "str", True),
                _f("pos", "vec", True), _f("zone", "rect", True, "live while the hero is inside"),
                _f("compass", "json", True, "true direction of local N, E, S, W")),
    "anchors": (_f("name", "str", True), _f("pos", "vec", True), _f("radius", "float")),
    "rules": (_f("id", "str", True), _f("on", "str", help_="drop or pickup"),
              _f("item", "ref:items", True), _f("at", "vec"), _f("near", "ref:creatures"),
              _f("radius", "float"), _f("requires_items", "json"), _f("requires_flags", "json"),
              _f("consume", "bool"), _f("reveal", "json"), _f("set_flags", "json"),
              _f("pacify", "bool"), _f("message", "str"), _f("win", "bool"), _f("once", "bool")),
    "scatter": (_f("kind", "str", True), _f("rect", "rect", True), _f("count", "int", True),
                _f("seed", "int"), _f("min_offset", "float")),
}

ACTION_TEMPLATES: dict[str, dict[str, Any]] = {
    "weed": {"bitmap": 95, "flip": False},
    "face": {"bitmap": 178, "flip": False},
    "waterfall": {"bitmap": 84, "flip": False},
    "treasure": {"bitmap": 111, "flip": False, "gives": ""},
    "nathair": {"bitmap": 25, "flip": False},
    "oracle": {"bitmap": 197, "flip": False},
    "seal": {"bitmap": 196, "flip": False, "stamps": []},
    "tablet": {"bitmap": 87, "flip": False, "stamps": []},
    "wight": {"wakes": None, "bars": None, "ward_gfx": 0},
    "cave_face": {"wants_gfx": 0, "gives": "", "colour": 8,
                  "say": {"name": "", "ask": "", "greet": "", "wrong": "", "thanks": ""}},
}
"""The kinds of :mod:`tirnanog.systems.actions` and the data each needs
(``None``: a point the editor fills in, the action's own position).
The bitmap numbers are the original's, for maps drawn with its art."""

ACTION_KINDS = tuple(ACTION_TEMPLATES)


def fields_for(kind: str, record: Any) -> list[Field]:
    """The fields to show for ``record``: the known ones, then any other
    keys it has (as raw JSON)."""
    known = list(FIELDS.get(kind, ()))
    names = {f.name for f in known}
    if kind == "actions" and isinstance(record, dict):
        for k in ACTION_TEMPLATES.get(record.get("kind", ""), {}):
            if k not in names:
                known.append(Field(k, "json"))
                names.add(k)
    if isinstance(record, dict):
        known += [Field(k, "json") for k in record if k not in names]
    return known


def format_value(type_: str, value: Any) -> str:
    """``value`` as the panel shows it (and as it is edited)."""
    if value is None:
        return ""
    if type_ in ("str", "facing") or type_.startswith("ref:"):
        return str(value)
    if type_ == "bool":
        return "yes" if value else "no"
    if type_ in ("vec", "rect"):
        return " ".join(str(num(v)) for v in value)
    if type_ == "tags":
        return " ".join(value)
    if type_ in ("int", "float"):
        return str(num(value))
    return json.dumps(value)


def parse_value(type_: str, text: str) -> Any:
    """Typed text as the JSON value for a field of ``type_``.

    Empty text means "remove the key" (returned as None). Raises
    ``ValueError`` for text that does not fit.
    """
    text = text.strip()
    if text == "":
        return None
    if type_ == "str" or type_.startswith("ref:"):
        return text
    if type_ == "facing":
        return Facing.parse(text).letter
    if type_ == "bool":
        low = text.lower()
        if low in ("yes", "y", "true", "t", "1", "on"):
            return True
        if low in ("no", "n", "false", "f", "0", "off"):
            return False
        raise ValueError(f"not yes or no: {text!r}")
    if type_ == "int":
        return int(float(text))
    if type_ == "float":
        return num(float(text))
    if type_ in ("vec", "rect"):
        parts = [p for p in text.replace(",", " ").replace("[", " ").replace("]", " ").split()]
        want = 2 if type_ == "vec" else 4
        if len(parts) != want:
            raise ValueError(f"need {want} numbers")
        vals = [num(float(p)) for p in parts]
        if type_ == "rect":
            x0, y0, x1, y1 = vals
            vals = [min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)]
        return vals
    if type_ == "tags":
        return text.replace(",", " ").split()
    return json.loads(text)
