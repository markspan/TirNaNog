"""Extract game data from the user's own copy of the original Tir Na Nog TAP.

Nothing extracted here is committed to the repository: the output goes to a
local cache (``.tnn_cache/`` by default, git-ignored) and the remake reads
it from there, the same way ScummVM uses original game files.

Usage::

    python tools/extract_tnn.py path/to/TIRNANOG.TAP [--out .tnn_cache/original.json]

Findings so far (ZX Spectrum 48K release, CODE block 38674 bytes @ 0x5E24):

* Text is plain lowercase ASCII; ``+`` is a line break, ``^`` terminates.
* Location records: 22 named entries of 26 bytes from 0xE018, laid out as
  ``[obj-list slot ptr][10 param bytes][name ptr][2 ptrs][4 scenery ptrs]``.
  The scenery pointers appear to be one per camera direction.
* Object-list heads: 66 little-endian words at 0xEF0D. Each points to a
  linked list of 6-byte object records ``[b0][b1][gfx][attr][next ptr]``
  followed by the object's name text. ``b0, b1`` look like coordinates,
  ``gfx`` is a graphic id (all bones share 0xA4), ``attr`` holds flags.
  Slots not referenced by a location probably belong to creatures or
  containers (e.g. Dhomnuil's sword, the antlers behind the ring door).
* Hero state block around 0xDFB0; 0xDFC5 changes as he walks.

The location records are the area records at 0xE010 seen from +8; road
geometry, doors and the full record layout are decoded by extract_world.py.
"""

from __future__ import annotations

import argparse
import json
import struct
from pathlib import Path

CODE_START = 0x5E24
LOC_TABLE = 0xE018          # first full 26-byte location record
LOC_COUNT = 22              # named records; the 23rd slot has no name
LOC_SIZE = 26
OBJ_HEADS = 0xEF0D
OBJ_HEAD_COUNT = 66


def load_memory(tap_path: Path) -> bytearray:
    """Lay every CODE block of a .TAP into a 64 KiB memory image."""
    data = tap_path.read_bytes()
    mem = bytearray(65536)
    i, header = 0, None
    while i < len(data):
        length = struct.unpack_from("<H", data, i)[0]
        block = data[i + 2:i + 2 + length]
        if block[0] == 0 and length == 19:
            header = block if block[1] == 3 else None   # type 3 = CODE
        elif header is not None:
            size, start = struct.unpack_from("<HH", header, 12)
            mem[start:start + size] = block[1:1 + size]
            header = None
        i += 2 + length
    if mem[CODE_START] == 0 and mem[CODE_START + 1] == 0:
        raise ValueError("TAP does not look like the 48K Tir Na Nog release")
    return mem


def word(mem: bytes, addr: int) -> int:
    return struct.unpack_from("<H", mem, addr)[0]


def text(mem: bytes, addr: int) -> str:
    """Read a ``^``-terminated string; ``+`` becomes a newline."""
    end = mem.index(b"^", addr)
    return mem[addr:end].decode("latin1").replace("+", "\n")


def read_object_list(mem: bytes, head: int) -> list[dict]:
    """Follow the linked list of 6-byte object records starting at ``head``."""
    out, seen = [], set()
    while head and head not in seen:
        seen.add(head)
        b0, b1, gfx, attr, nxt = struct.unpack_from("<BBBBH", mem, head)
        out.append({"addr": f"0x{head:04X}", "name": text(mem, head + 6),
                    "b0": b0, "b1": b1, "gfx": gfx, "attr": attr})
        head = nxt
    return out


def extract(mem: bytes) -> dict:
    heads = [word(mem, OBJ_HEADS + 2 * k) for k in range(OBJ_HEAD_COUNT)]
    slot_owner: dict[int, str] = {}
    locations = []
    for i in range(LOC_COUNT):
        rec = LOC_TABLE + i * LOC_SIZE
        slot = word(mem, rec)                       # object-list slot pointer
        params = list(mem[rec + 2:rec + 12])
        name_ptr = word(mem, rec + 12)
        extra = [word(mem, rec + 14), word(mem, rec + 16)]
        scenery = [word(mem, rec + 18 + 2 * k) for k in range(4)]
        index = (slot - OBJ_HEADS) // 2
        name = text(mem, name_ptr) if name_ptr else ""
        slot_owner[index] = name
        locations.append({
            "index": i, "name": name, "params": params,
            "extra_ptrs": [f"0x{p:04X}" for p in extra],
            "scenery_ptrs": [f"0x{p:04X}" for p in scenery],
            "object_slot": index,
            "objects": read_object_list(mem, heads[index]),
        })
    other_lists = [{"slot": k, "objects": read_object_list(mem, h)}
                   for k, h in enumerate(heads) if h and k not in slot_owner]
    return {"source": "Tir Na Nog 48K TAP", "locations": locations,
            "unassigned_object_lists": other_lists}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("tap", type=Path)
    ap.add_argument("--out", type=Path, default=Path(".tnn_cache/original.json"))
    args = ap.parse_args()
    data = extract(load_memory(args.tap))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(data, indent=1), "utf-8")
    n_obj = sum(len(l["objects"]) for l in data["locations"]) + sum(
        len(l["objects"]) for l in data["unassigned_object_lists"])
    print(f"wrote {args.out}: {len(data['locations'])} locations, {n_obj} objects")


if __name__ == "__main__":
    main()
