"""Headless ZX Spectrum harness around SkoolKit's C simulator.

Lets a script hold keys for N frames, snapshot memory, record which
addresses were read, and save the screen as PNG. Used only to study how the
original game stores its data; it never redistributes any of it.
"""
from __future__ import annotations

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import pygame
from skoolkit import ROM48, CSimulator, read_bin_file

FRAME = 69888
# key -> (half-row index, bit)
ROWS = ["^zxcv", "asdfg", "qwert", "12345", "09876", "poiuy", "\nlkjh", " $mnb"]
KEYMAP = {ch: (r, b) for r, row in enumerate(ROWS) for b, ch in enumerate(row)}

PALETTE = [(0, 0, 0), (0, 0, 0xD7), (0xD7, 0, 0), (0xD7, 0, 0xD7), (0, 0xD7, 0),
           (0, 0xD7, 0xD7), (0xD7, 0xD7, 0), (0xD7, 0xD7, 0xD7)]


class Tracer:
    """Minimal port tracer: keyboard reads only."""

    def __init__(self) -> None:
        # Attributes the C tracer interface expects (border, paging, AY).
        """Start with no keys held and the state the C tracer expects."""
        self.keyboard = [0] * 8
        self.border = 7
        self.out7ffd = 0
        self.outfffd = 0
        self.ay = [0] * 16
        self.outfe = 0

    def read_port(self, registers, port):
        """Keyboard port read: the held keys of the half-rows the high
        byte selects (bits low when pressed); other ports read 0xFF."""
        if port % 2 == 0:
            h, v, i = (port // 256) ^ 0xFF, 0x40, 0
            while h:
                if h % 2:
                    v |= self.keyboard[i]
                h //= 2
                i += 1
            return v ^ 0xFF
        return 0xFF

    def write_port(self, registers, port, value, *_):
        """Port writes (border, sound) are ignored."""
        pass


class Spectrum:
    """A 48K Spectrum running in SkoolKit's C simulator, with the game's
    RAM loaded and the ROM paged in."""
    def __init__(self, ram: bytes, pc: int, sp: int) -> None:
        """Load ``ram`` (48 KiB from 0x4000) and start at ``pc`` with stack ``sp``."""
        mem = bytearray(65536)
        mem[:16384] = read_bin_file(ROM48)
        mem[16384:] = ram
        self.sim = CSimulator(mem, {"PC": pc, "SP": sp}, {"iff": 1, "im": 1},
                              {"fast_djnz": False, "fast_ldir": False})
        self.tracer = Tracer()
        self.sim.set_tracer(self.tracer)
        self.exec_map = None  # set() to record executed addresses

    @property
    def mem(self):
        """The 64 KiB memory (ROM and RAM)."""
        return self.sim.memory

    def run(self, frames: int, keys: str = "") -> None:
        """Run ``frames`` frames with ``keys`` held (characters of KEYMAP)."""
        kb = [0] * 8
        for k in keys:
            r, b = KEYMAP[k]
            kb[r] |= 1 << b
        self.tracer.keyboard[:] = kb
        regs = self.sim.registers
        end = regs[25] + frames * FRAME
        self.sim.trace(regs[24], -1, 0, end, 1, None, self.exec_map, kb, None, None)

    def screenshot(self, path: str, scale: int = 2) -> None:
        """Save the screen as a PNG, ``scale`` times enlarged."""
        m = self.mem
        surf = pygame.Surface((256, 192))
        for y in range(192):
            row = 0x4000 | ((y & 0xC0) << 5) | ((y & 7) << 8) | ((y & 0x38) << 2)
            for cx in range(32):
                byte = m[row + cx]
                attr = m[0x5800 + (y // 8) * 32 + cx]
                bright = 8 if attr & 64 else 0
                ink = PALETTE[attr & 7]
                paper = PALETTE[(attr >> 3) & 7]
                if bright:
                    ink = tuple(255 if c else 0 for c in ink)
                    paper = tuple(255 if c else 0 for c in paper)
                for bit in range(8):
                    surf.set_at((cx * 8 + bit, y), ink if byte & (0x80 >> bit) else paper)
        pygame.image.save(pygame.transform.scale(surf, (512, 384)) if scale == 2 else surf, path)


def from_z80(path: str) -> Spectrum:
    """Build a harness from a snapshot (keeps all registers and sysvars)."""
    from skoolkit.simutils import from_snapshot
    from skoolkit.snapshot import Snapshot
    snap = Snapshot.get(path)
    spec = Spectrum.__new__(Spectrum)
    spec.sim = from_snapshot(CSimulator, snap, {}, {}, {"fast_djnz": False, "fast_ldir": False})
    spec.tracer = Tracer()
    spec.sim.set_tracer(spec.tracer)
    spec.exec_map = None
    return spec


class LoggingMemory(bytearray):
    """bytearray that records every read address (code fetches included)."""

    def __init__(self, data):
        """Wrap ``data`` with a per-address read counter."""
        super().__init__(data)
        self.reads: dict[int, int] = {}

    def __getitem__(self, i):
        """Read a byte, counting reads per address."""
        if isinstance(i, int):
            self.reads[i] = self.reads.get(i, 0) + 1
        return bytearray.__getitem__(self, i)


def trace_reads(spec: Spectrum, frames: int, keys: str = "") -> tuple[dict, set]:
    """Run ``frames`` frames on the Python core; return (reads, executed PCs).

    Returns read counts per address and the set of executed instruction
    addresses, so data reads can be separated from code fetches.
    """
    from skoolkit.simulator import Simulator
    mem = LoggingMemory(spec.sim.memory)
    py = Simulator(mem, None, {"iff": 1, "im": 1})
    py.registers[:] = list(spec.sim.registers)
    tracer = Tracer()
    for k in keys:
        r, b = KEYMAP[k]
        tracer.keyboard[r] |= 1 << b
    py.set_tracer(tracer)
    regs, opcodes = py.registers, py.opcodes
    executed: set[int] = set()
    end = regs[25] + frames * FRAME
    next_int = ((regs[25] // FRAME) + 1) * FRAME
    while regs[25] < end:
        pc = regs[24]
        executed.add(pc)
        opcodes[bytearray.__getitem__(mem, pc)]()
        if regs[25] >= next_int:
            if regs[26]:
                py.accept_interrupt(regs, mem, pc)
            next_int += FRAME
    spec.sim.memory[:] = bytes(mem)
    for i, v in enumerate(regs):
        spec.sim.registers[i] = v
    return mem.reads, executed
