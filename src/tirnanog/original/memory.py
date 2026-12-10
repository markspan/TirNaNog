"""The player's TAP file, laid out as the Spectrum's memory.

A ``.TAP`` is a sequence of tape blocks, each a little-endian length
followed by that many bytes. A 19-byte header block of type 3 (CODE)
gives the length and load address of the data block after it. Loading
every CODE block where it belongs gives the game's memory as it is after
loading, which is what all the decoders read.
"""

from __future__ import annotations

import struct
from pathlib import Path

from .addresses import CODE_START

TEXT_END = ord("^")
"""The game ends its strings with ``^``; ``+`` inside one is a line break."""


def load_tap(tap_path: Path) -> bytearray:
    """Lay every CODE block of a .TAP into a 64 KiB memory image."""
    data = Path(tap_path).read_bytes()
    mem = bytearray(65536)
    i, header = 0, None
    while i < len(data):
        length = struct.unpack_from("<H", data, i)[0]
        block = data[i + 2:i + 2 + length]
        if block[0] == 0 and length == 19:
            header = block if block[1] == 3 else None       # type 3 = CODE
        elif header is not None:
            size, start = struct.unpack_from("<HH", header, 12)
            mem[start:start + size] = block[1:1 + size]
            header = None
        i += 2 + length
    if mem[CODE_START] == 0 and mem[CODE_START + 1] == 0:
        raise ValueError("TAP does not look like the 48K Tir Na Nog release")
    return mem


class Memory:
    """Read-only access to a memory image: bytes, words and strings."""

    def __init__(self, image: bytes | bytearray) -> None:
        """Wrap a 64 KiB memory ``image``."""
        self.m = image

    @staticmethod
    def from_tap(tap_path: Path) -> Memory:
        """Load the player's TAP."""
        return Memory(load_tap(tap_path))

    def b(self, a: int) -> int:
        """The byte at ``a``."""
        return self.m[a]

    def w(self, a: int) -> int:
        """The little-endian word at ``a``."""
        return struct.unpack_from("<H", self.m, a)[0]

    def bytes(self, a: int, n: int) -> list[int]:
        """``n`` bytes from ``a``."""
        return list(self.m[a:a + n])

    def text(self, a: int, limit: int = 200) -> str:
        """The ``^``-terminated string at ``a`` (at most ``limit`` characters)."""
        out = bytearray()
        while self.m[a] != TEXT_END and len(out) < limit:
            out.append(self.m[a])
            a += 1
        return out.decode("latin-1")
