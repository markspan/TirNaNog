"""Live validation: what is wrong with the map being edited, and where.

The map is built with the game's own loader (:func:`~tirnanog.world.loader.build_world`)
and checked with the game's own :func:`~tirnanog.world.validate.problems`,
so the editor and the game agree on what is broken. Hints only the editor
gives come on top: things the game accepts but that will not play well,
such as a door whose arrival walks the hero straight back through
another door, or a Sidhe outside every region.

Each :class:`Problem` carries a :class:`~.document.Ref`, so the window can
show where it is.
"""

from __future__ import annotations

import itertools
import re
from collections import Counter
from dataclasses import dataclass

from tirnanog.config import DEFAULT, Settings
from tirnanog.geometry import Facing, Vec2
from tirnanog.systems.actions import ActionSystem
from tirnanog.world.loader import build_world
from tirnanog.world.model import World
from tirnanog.world.validate import problems

from .document import MapDocument, Ref
from .schema import ACTION_TEMPLATES

ERROR, WARNING = "error", "warning"


@dataclass(frozen=True)
class Problem:
    """One thing wrong: what, how bad (``error`` stops the game loading,
    ``warning`` does not) and where."""

    message: str
    severity: str = ERROR
    ref: Ref | None = None


_KIND_WORDS = {"creature": "creatures", "door": "doors", "item": "items",
               "rule": "rules", "action": "actions"}
_SUBJECT = re.compile(r"^(gateway|creature|door|item|rule|action)\b ?(\S*)")


def _locate(doc: MapDocument, message: str) -> Ref | None:
    """The thing a validator sentence is about ("door d1 is not on a path")."""
    m = _SUBJECT.match(message)
    if not m:
        return None
    if m.group(1) == "gateway":
        return Ref("gateway")
    return doc.find(_KIND_WORDS[m.group(1)], m.group(2))


def check(doc: MapDocument, settings: Settings = DEFAULT) -> list[Problem]:
    """Every problem of the map, errors first."""
    try:
        world = build_world(doc.data)
    except (KeyError, ValueError, TypeError, IndexError, AttributeError) as e:
        return [Problem(f"the map cannot be built: {type(e).__name__}: {e}", ERROR,
                        _broken_ref(doc))]
    found = [Problem(msg, ERROR, _locate(doc, msg)) for msg in problems(world)]
    found += _duplicates(doc)
    found += _hints(doc, world, settings)
    return sorted(found, key=lambda p: p.severity != ERROR)


def _broken_ref(doc: MapDocument) -> Ref | None:
    """The first record the loader cannot build on its own, if one can be found."""
    from tirnanog.world import loader

    parsers = {"items": loader.parse_item, "creatures": loader.parse_creature,
               "doors": loader.parse_door, "rules": loader.parse_rule,
               "regions": loader.parse_region, "actions": loader.parse_action,
               "scenery": loader.parse_scenery, "anchors": loader.parse_anchor}
    for kind, parse in parsers.items():
        for i, rec in enumerate(doc.data.get(kind, [])):
            try:
                parse(rec)
            except (KeyError, ValueError, TypeError, IndexError, AttributeError):
                return Ref(kind, i)
    for i, line in enumerate(doc.data.get("paths", [])):
        for a, b in itertools.pairwise(line):
            if a[0] != b[0] and a[1] != b[1]:
                return Ref("paths", i)
    return None


def _duplicates(doc: MapDocument) -> list[Problem]:
    """Ids used twice: the later record silently replaces the earlier."""
    out = []
    for kind in ("doors", "creatures", "items", "actions", "rules"):
        counts = Counter(r.get("id") for r in doc.data.get(kind, []))
        for ident, n in counts.items():
            if n > 1:
                out.append(Problem(f"{kind[:-1]} id {ident!r} is used {n} times", ERROR,
                                   doc.find(kind, ident)))
    return out


def _arrival_heading(world: World, door_id: str, walking_right: bool) -> tuple[Facing, Facing]:
    """(camera, heading) of a hero who comes out of ``door_id``, as
    :meth:`~tirnanog.systems.movement.MovementSystem._arrive` sets them."""
    door = world.doors[door_id]
    if door.target_facing is not None:
        cam = door.target_facing if walking_right else door.target_facing.opposite
        return cam, (cam.right if walking_right else cam.left)
    heading = door.exit_heading or door.direction
    return (heading.left if walking_right else heading.right), heading


def _door_ahead(world: World, at: Vec2, heading: Facing, exclude: str) -> str | None:
    """An open door the hero would find at once, setting off from ``at``
    along ``heading`` (the game looks up to ``DOOR_REACH`` ahead)."""
    from tirnanog.systems.movement import DOOR_REACH

    v = heading.vector
    for o in world.doors.values():
        if o.id == exclude or o.locked or o.direction != heading:
            continue
        rel = o.pos - at
        ahead = rel.dot(v)
        if (rel - v * ahead).length() < 1e-6 and -1e-6 <= ahead < DOOR_REACH:
            return o.id
    return None


def _hints(doc: MapDocument, world: World, settings: Settings) -> list[Problem]:
    """Things the game loads but that will not play as meant."""
    out: list[Problem] = []
    net = world.paths
    names = {r.name for r in world.regions}
    for c in world.creatures.values():
        ref = doc.find("creatures", c.id)
        if c.hunts and c.home not in names:
            out.append(Problem(f"Sidhe {c.id} has no home region (it stands outside every "
                               f"region and never hunts)", WARNING, ref))
        if c.leads:
            for key in ("to", "restart"):
                at = c.leads.get(key)
                if at is None:
                    out.append(Problem(f"creature {c.id} leads without {key!r}", ERROR, ref))
                elif not net.contains(Vec2.from_seq(at)):
                    out.append(Problem(f"creature {c.id} leads {key} a point off the roads",
                                       WARNING, ref))
    for d in world.doors.values():
        ref = doc.find("doors", d.id)
        if d.locked and not d.key:
            out.append(Problem(f"door {d.id} is locked and has no key: it never opens",
                               WARNING, ref))
        headings = {_arrival_heading(world, d.id, right)[1] for right in (True, False)}
        if all(net.travel_limit(d.target, h) <= 1e-6 for h in headings | {h.opposite for h in headings}):
            out.append(Problem(f"door {d.id}: the hero arrives where no road runs his way; "
                               f"check target_facing / exit_heading", WARNING, ref))
        for heading in sorted(headings):
            back = _door_ahead(world, d.target, heading, exclude=d.id)
            if back:
                out.append(Problem(f"door {d.id}: on arrival the hero walks straight on "
                                   f"through door {back}", WARNING, ref))
                break
    reach = settings.hero.reach
    for i in world.items.values():
        if i.pos is not None and net.nearest_point(i.pos) is not None and \
                net.nearest_point(i.pos).distance(i.pos) > reach:
            out.append(Problem(f"item {i.id} lies off the roads, out of reach", WARNING,
                               doc.find("items", i.id)))
    known = set(ActionSystem(world, _NullBus(), settings).handlers)
    for a in world.actions:
        ref = doc.find("actions", a.id)
        if a.kind not in known:
            out.append(Problem(f"action {a.id} has unknown kind {a.kind!r}", ERROR, ref))
            continue
        for key in ACTION_TEMPLATES.get(a.kind, {}):
            if key not in a.data:
                out.append(Problem(f"action {a.id} ({a.kind}) needs {key!r}", ERROR, ref))
        if a.data.get("gives") == "":
            out.append(Problem(f"action {a.id} gives nothing yet", WARNING, ref))
    for rule in world.rules:
        if rule.at is None and rule.near is None:
            out.append(Problem(f"rule {rule.id} has neither 'at' nor 'near'", WARNING,
                               doc.find("rules", rule.id)))
    for i, r in enumerate(world.regions):
        if r.x0 >= r.x1 or r.y0 >= r.y1:
            out.append(Problem(f"region {r.name!r} has an empty rectangle", ERROR,
                               Ref("regions", i)))
    return out


class _NullBus:
    """Stands in for the event bus where nothing is published."""

    def publish(self, event: object) -> None:
        """Ignore ``event``."""

    def subscribe(self, kind: type, handler: object) -> None:
        """Ignore the subscription."""
