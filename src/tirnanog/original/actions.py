"""The original's action objects and the data their code uses.

A scenery item flagged as an action (flags bit 6) is not drawn by the
stage code. It registers a handler (0x768A, table 0x7663) that runs every
game loop while the item is in view: the oracle's eyes, the Olc weed, the
Nathair, the faces of Tir Clachan, the waterfall, the Altar of the Seal,
the tablet and the places where a tool digs up treasure. Caves can carry
an action too (exit byte 10): a cave wight sleeping in ashes, or the
faces of Cernos and Dhomnuil who trade a gift for an object.

This module reads what those handlers need from the player's TAP; the
behaviour itself is engine code (``tirnanog.systems.actions``) and is
documented there and in docs/reverse-engineering.md.
"""

from __future__ import annotations

from dataclasses import dataclass

from . import addresses as A
from .memory import Memory
from .records import ObjectRecord

#: Handler address -> the engine's action kind.
KINDS = {
    0x892B: "oracle", 0x7A64: "weed", 0x7834: "nathair", 0x893A: "tablet",
    0xDF88: "treasure", 0x5E4B: "waterfall", 0x8934: "seal", 0x7B3F: "face",
}
CAVE_KINDS = {A.CAVE_WIGHT: "wight", 2: "cave_face", 3: "cave_face"}


@dataclass(frozen=True)
class Stamp:
    """One entry of the Altar's or the tablet's list: dropping the object
    with bitmap ``gfx`` stamps ``letter`` into the scenery bitmap at byte
    ``offset`` (row * width + column) and marks it off."""

    gfx: int
    letter: str
    offset: int


@dataclass(frozen=True)
class CaveQuest:
    """A cave face's trade: drop ``wants`` (a bitmap) for ``gift``."""

    wants: int
    gift: ObjectRecord


def action_kinds(mem: Memory) -> dict[int, str]:
    """Scenery bitmap -> action kind, from the action table."""
    out = {}
    for k in range(A.ACTION_COUNT):
        a = A.ACTION_TABLE + 3 * k
        kind = KINDS.get(mem.w(a + 1))
        if kind:
            out[mem.b(a)] = kind
    return out


def read_stamps(mem: Memory, addr: int) -> list[Stamp]:
    """A stamp list (the Altar's or the tablet's), empty entries left out."""
    out = []
    for k in range(A.STAMP_SLOTS):
        gfx, letter, offset = mem.bytes(addr + 3 * k, 3)
        if gfx:
            out.append(Stamp(gfx, chr(letter) if letter else "", offset))
    return out


def read_object_at(mem: Memory, addr: int) -> ObjectRecord:
    """The object record at ``addr`` (one not on any list)."""
    v, u, gfx, attr = mem.bytes(addr, 4)
    name, _, message = mem.text(addr + 6).partition("+")
    return ObjectRecord(addr=addr, v=v, u=u, gfx=gfx, attr=attr, name=name, message=message)


def read_cave_quests(mem: Memory) -> dict[int, CaveQuest]:
    """The two cave faces' trades, by cave action number."""
    return {n: CaveQuest(mem.w(operand), read_object_at(mem, flag + 1))
            for n, (flag, operand) in A.CAVE_QUESTS.items()}


def read_texts(mem: Memory) -> dict[str, str]:
    """The action code's messages, upper case, '+' turned into a space."""
    return {k: " ".join(mem.text(a).split("+")).upper() for k, a in A.TEXTS.items()}


def wight_ward(ground_attr: int) -> int:
    """The bitmap of the object that wards off a cave's wight: 0x28 plus
    the paper colour of the cave's ground (0x8876)."""
    return A.WIGHT_WARD_BASE + ((ground_attr >> 3) & 7)
