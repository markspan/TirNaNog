"""A raw dump of the game's locations and object lists, for study.

This is the first, partial reading of the data: the area records seen
from 8 bytes in (:data:`~.addresses.LOCATION_TABLE`), so each starts with
its object-list slot. The full decoding is in :mod:`.records` and
:mod:`.builder`; the dump stays useful to see every object list,
including the ones no location names (creatures' and containers').
"""

from __future__ import annotations

import struct

from . import addresses as A

LOCATION_SIZE = 26


def word(mem: bytes, addr: int) -> int:
    """The little-endian word at ``addr``."""
    return struct.unpack_from("<H", mem, addr)[0]


def text(mem: bytes, addr: int) -> str:
    """The ``^``-terminated string at ``addr``; ``+`` becomes a newline."""
    end = mem.index(b"^", addr)
    return mem[addr:end].decode("latin1").replace("+", "\n")


def read_object_list(mem: bytes, head: int) -> list[dict]:
    """The linked list of object records starting at ``head``."""
    out, seen = [], set()
    while head and head not in seen:
        seen.add(head)
        b0, b1, gfx, attr, nxt = struct.unpack_from("<BBBBH", mem, head)
        out.append({"addr": f"0x{head:04X}", "name": text(mem, head + 6),
                    "b0": b0, "b1": b1, "gfx": gfx, "attr": attr})
        head = nxt
    return out


def extract(mem: bytes) -> dict:
    """Every named location with its objects, plus the object lists no
    location uses."""
    heads = [word(mem, A.OBJECT_HEADS + 2 * k) for k in range(A.OBJECT_HEAD_COUNT)]
    owner: dict[int, str] = {}
    locations = []
    for i in range(A.LOCATION_COUNT):
        rec = A.LOCATION_TABLE + i * LOCATION_SIZE
        slot = word(mem, rec)
        name_ptr = word(mem, rec + 12)
        index = (slot - A.OBJECT_HEADS) // 2
        name = text(mem, name_ptr) if name_ptr else ""
        owner[index] = name
        locations.append({
            "index": i, "name": name, "params": list(mem[rec + 2:rec + 12]),
            "extra_ptrs": [f"0x{word(mem, rec + 14 + 2 * k):04X}" for k in range(2)],
            "scenery_ptrs": [f"0x{word(mem, rec + 18 + 2 * k):04X}" for k in range(4)],
            "object_slot": index,
            "objects": read_object_list(mem, heads[index]),
        })
    others = [{"slot": k, "objects": read_object_list(mem, h)}
              for k, h in enumerate(heads) if h and k not in owner]
    return {"source": "Tir Na Nog 48K TAP", "locations": locations,
            "unassigned_object_lists": others}
