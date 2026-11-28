"""The ZX Spectrum's colours, by name and by attribute byte.

The Spectrum has eight colours, each in a normal and a BRIGHT shade. The
screen gives every 8 x 8 cell one *attribute* byte: bits 0-2 the ink
colour, bits 3-5 the paper colour, bit 6 BRIGHT (bit 7, FLASH, is not
used here). The RGB values are the usual emulator approximations: 0xD7
for a normal channel, 0xFF for a bright one.
"""

from __future__ import annotations

RGB = tuple[int, int, int]

NAMES = ("black", "blue", "red", "magenta", "green", "cyan", "yellow", "white")
NORMAL: tuple[RGB, ...] = tuple(
    (0xD7 * bool(i & 2), 0xD7 * bool(i & 4), 0xD7 * bool(i & 1)) for i in range(8))
BRIGHT: tuple[RGB, ...] = tuple(
    tuple(0xFF if c else 0 for c in rgb) for rgb in NORMAL)  # type: ignore[misc]

#: Colours by name: ``"cyan"``, ``"bright_cyan"`` and so on.
SPECTRUM: dict[str, RGB] = {
    **{name: NORMAL[i] for i, name in enumerate(NAMES)},
    **{f"bright_{name}": BRIGHT[i] for i, name in enumerate(NAMES) if i},
}

ATTR_INK = 0x07
ATTR_PAPER = 0x38
ATTR_BRIGHT = 0x40


def attr_colours(attr: int) -> tuple[RGB, RGB]:
    """The (ink, paper) colours of a Spectrum attribute byte."""
    shades = BRIGHT if attr & ATTR_BRIGHT else NORMAL
    return shades[attr & ATTR_INK], shades[(attr & ATTR_PAPER) >> 3]
