"""Ask the original game which exits it offers along a road.

Places the hero in an area at a position and camera direction, runs the
game's own screen update (0x638A: path test, stage draw, exit
registration) and reads the exits it registered at 0xDFF9. Sweeping a road
this way finds every door the game would let you use there, hidden ones
included, which is how the extractor's door list was checked.

Usage (snapshot from ``tap2sna.py TIRNANOG.TAP tnn.z80``)::

    python tools/re/exits.py .tnn_cache/tnn.z80 AREA "h:AXIS:START:END" ["v:..." ...]

Positions are the half values of the road tables (see extract_world.py).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from specharness import Spectrum, from_z80  # noqa: E402

FRAME = 69888
NO_PATH = 0x5E5A


class Probe:
    """A booted game to run the original's own screen update in."""
    def __init__(self, z80: str) -> None:
        """Boot the snapshot and start a game."""
        self.s: Spectrum = from_z80(z80)
        for frames, keys in ((150, ""), (20, "1"), (100, "")):   # boot, start a game
            self.s.run(frames, keys)
        self.m = self.s.mem
        self.regs = self.s.sim.registers

    def _w16(self, a: int, v: int) -> None:
        """Write the word ``v`` at ``a``."""
        self.m[a], self.m[a + 1] = v & 0xFF, v >> 8

    def _r16(self, a: int) -> int:
        """The word at ``a``."""
        return self.m[a] | self.m[a + 1] << 8

    def _call(self, addr: int) -> None:
        """Call the game's routine at ``addr`` and run until it returns."""
        regs, m = self.regs, self.m
        ret, sp = regs[24], (regs[12] - 2) & 0xFFFF
        m[sp], m[sp + 1] = ret & 0xFF, ret >> 8
        regs[12], regs[24] = sp, addr
        self.s.sim.trace(addr, ret, 0, regs[25] + 20 * FRAME, 0, None, None, [0] * 8, None, None)

    def look(self, area: int, v: int, u: int, cam: int) -> dict:
        """Hero at full-unit (v, u) in ``area`` facing local ``cam``."""
        base = 0xE010 + 26 * (area - 1)
        self.m[0xDFDF:0xDFDF + 26] = self.m[base:base + 26]
        self.m[0xDFDD] = area
        self._w16(0xDFC3, v)
        self._w16(0xDFC5, u)
        self.m[0xDFD2] = cam
        self._call(0x638A)
        path = self._r16(0xDFD7)
        return {"path": None if path == NO_PATH else path,
                "exits": [e for e in (self._r16(0xDFF9 + 2 * i) for i in range(3)) if e]}

    def sweep(self, area: int, roads: list[tuple[str, int, int, int]]) -> dict[int, list]:
        """Exit record address -> where along the roads it was offered."""
        found: dict[int, list] = {}
        for kind, axis, lo, hi in roads:
            for p in range(lo, hi + 1, 2):
                v, u = (2 * axis, 2 * p) if kind == "h" else (2 * p, 2 * axis)
                for cam in range(4):
                    for e in self.look(area, v, u, cam)["exits"]:
                        found.setdefault(e, []).append((kind, axis, p, cam))
        return found


def main() -> None:
    """Sweep the roads named on the command line and print the exits."""
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("z80")
    ap.add_argument("area", type=int)
    ap.add_argument("roads", nargs="+", help="h|v:axis:start:end in half units")
    args = ap.parse_args()
    roads = [(k, int(a), int(s), int(e)) for k, a, s, e in (r.split(":") for r in args.roads)]
    found = Probe(args.z80).sweep(args.area, roads)
    if not found:
        print("no exits offered along these roads")
    for addr, where in sorted(found.items()):
        print(f"exit record {addr:04X}: offered at {len(where)} spots, e.g. {where[0]}")


if __name__ == "__main__":
    main()
