"""Fonts for the status panel and banners.

Two interchangeable fonts share the :class:`Font` interface:

* :class:`BitmapFont`, a small 5x7 font on a 6x8 cell (42 columns on 256
  pixels), hand-drawn for this project so no ROM font is needed.
  Upper case only; unknown characters render as blanks.
* :class:`CharsetFont`, the original game's 8x8 font, extracted from the
  player's TAP.
"""

from __future__ import annotations

from typing import Protocol

import pygame

RGB = tuple[int, int, int]


class Font(Protocol):
    """Renders a line of text in one colour."""

    cell_w: int
    """Width of one character cell in pixels."""

    def render(self, text: str, colour: RGB) -> pygame.Surface:
        """``text`` as a transparent surface, one cell per character."""
        ...


CELL_W, CELL_H = 6, 8

GLYPHS: dict[str, tuple[str, ...]] = {
    "A": (".###.", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"),
    "B": ("####.", "#...#", "#...#", "####.", "#...#", "#...#", "####."),
    "C": (".###.", "#...#", "#....", "#....", "#....", "#...#", ".###."),
    "D": ("####.", "#...#", "#...#", "#...#", "#...#", "#...#", "####."),
    "E": ("#####", "#....", "#....", "####.", "#....", "#....", "#####"),
    "F": ("#####", "#....", "#....", "####.", "#....", "#....", "#...."),
    "G": (".###.", "#...#", "#....", "#.###", "#...#", "#...#", ".####"),
    "H": ("#...#", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"),
    "I": (".###.", "..#..", "..#..", "..#..", "..#..", "..#..", ".###."),
    "J": ("..###", "...#.", "...#.", "...#.", "...#.", "#..#.", ".##.."),
    "K": ("#...#", "#..#.", "#.#..", "##...", "#.#..", "#..#.", "#...#"),
    "L": ("#....", "#....", "#....", "#....", "#....", "#....", "#####"),
    "M": ("#...#", "##.##", "#.#.#", "#.#.#", "#...#", "#...#", "#...#"),
    "N": ("#...#", "##..#", "#.#.#", "#..##", "#...#", "#...#", "#...#"),
    "O": (".###.", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."),
    "P": ("####.", "#...#", "#...#", "####.", "#....", "#....", "#...."),
    "Q": (".###.", "#...#", "#...#", "#...#", "#.#.#", "#..#.", ".##.#"),
    "R": ("####.", "#...#", "#...#", "####.", "#.#..", "#..#.", "#...#"),
    "S": (".####", "#....", "#....", ".###.", "....#", "....#", "####."),
    "T": ("#####", "..#..", "..#..", "..#..", "..#..", "..#..", "..#.."),
    "U": ("#...#", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."),
    "V": ("#...#", "#...#", "#...#", "#...#", "#...#", ".#.#.", "..#.."),
    "W": ("#...#", "#...#", "#...#", "#.#.#", "#.#.#", "##.##", "#...#"),
    "X": ("#...#", "#...#", ".#.#.", "..#..", ".#.#.", "#...#", "#...#"),
    "Y": ("#...#", "#...#", ".#.#.", "..#..", "..#..", "..#..", "..#.."),
    "Z": ("#####", "....#", "...#.", "..#..", ".#...", "#....", "#####"),
    "0": (".###.", "#...#", "#..##", "#.#.#", "##..#", "#...#", ".###."),
    "1": ("..#..", ".##..", "..#..", "..#..", "..#..", "..#..", ".###."),
    "2": (".###.", "#...#", "....#", "...#.", "..#..", ".#...", "#####"),
    "3": ("####.", "....#", "....#", ".###.", "....#", "....#", "####."),
    "4": ("...#.", "..##.", ".#.#.", "#..#.", "#####", "...#.", "...#."),
    "5": ("#####", "#....", "####.", "....#", "....#", "#...#", ".###."),
    "6": (".###.", "#....", "#....", "####.", "#...#", "#...#", ".###."),
    "7": ("#####", "....#", "...#.", "..#..", ".#...", ".#...", ".#..."),
    "8": (".###.", "#...#", "#...#", ".###.", "#...#", "#...#", ".###."),
    "9": (".###.", "#...#", "#...#", ".####", "....#", "....#", ".###."),
    ".": (".....", ".....", ".....", ".....", ".....", ".##..", ".##.."),
    ",": (".....", ".....", ".....", ".....", ".##..", "..#..", ".#..."),
    ":": (".....", ".##..", ".##..", ".....", ".##..", ".##..", "....."),
    "-": (".....", ".....", ".....", "#####", ".....", ".....", "....."),
    "*": (".....", "#.#.#", ".###.", "#####", ".###.", "#.#.#", "....."),
    "!": ("..#..", "..#..", "..#..", "..#..", "..#..", ".....", "..#.."),
    "?": (".###.", "#...#", "....#", "...#.", "..#..", ".....", "..#.."),
    "'": ("..#..", "..#..", ".#...", ".....", ".....", ".....", "....."),
}


class BitmapFont:
    """Renders text with :data:`GLYPHS`, caching one surface per glyph+colour."""

    cell_w = CELL_W

    def __init__(self) -> None:
        """Start with an empty glyph cache."""
        self._cache: dict[tuple[str, RGB], pygame.Surface] = {}

    def _glyph(self, ch: str, colour: RGB) -> pygame.Surface:
        """One character in ``colour``, cached."""
        key = (ch, colour)
        surf = self._cache.get(key)
        if surf is None:
            surf = pygame.Surface((CELL_W, CELL_H), pygame.SRCALPHA)
            for y, row in enumerate(GLYPHS.get(ch, ())):
                for x, px in enumerate(row):
                    if px == "#":
                        surf.set_at((x, y), colour)
            self._cache[key] = surf
        return surf

    def render(self, text: str, colour: RGB) -> pygame.Surface:
        """``text`` in upper case."""
        text = text.upper()
        out = pygame.Surface((max(1, len(text)) * CELL_W, CELL_H), pygame.SRCALPHA)
        for i, ch in enumerate(text):
            out.blit(self._glyph(ch, colour), (i * CELL_W, 0))
        return out


class CharsetFont:
    """The original game's 8x8 font, extracted from the player's TAP.

    ``sheet`` is one row of 96 glyphs for characters 0x20-0x7F (black ink
    on transparent, as written by tools/extract_gfx.py). The game prints
    its text in lower case, which this font draws in its own lettering, so
    text is lower-cased by default.
    """

    cell_w = 8

    def __init__(self, sheet_path, lower: bool = True) -> None:
        """Load the glyph sheet; ``lower`` prints text in lower case."""
        sheet = pygame.image.load(str(sheet_path))
        self._masks = [pygame.mask.from_surface(sheet.subsurface((8 * i, 0, 8, 8)))
                       for i in range(sheet.get_width() // 8)]
        self.lower = lower
        self._cache: dict[tuple[str, RGB], pygame.Surface] = {}

    def _glyph(self, ch: str, colour: RGB) -> pygame.Surface | None:
        """One character in ``colour``, cached; None outside the charset."""
        code = ord(ch) - 0x20
        if not 0 <= code < len(self._masks):
            return None
        key = (ch, colour)
        if key not in self._cache:
            self._cache[key] = self._masks[code].to_surface(
                setcolor=(*colour, 255), unsetcolor=(0, 0, 0, 0))
        return self._cache[key]

    def render(self, text: str, colour: RGB) -> pygame.Surface:
        """``text``, lower-cased unless the font was made with ``lower=False``."""
        if self.lower:
            text = text.lower()
        out = pygame.Surface((max(1, len(text)) * 8, 8), pygame.SRCALPHA)
        for i, ch in enumerate(text):
            glyph = self._glyph(ch, colour)
            if glyph is not None:
                out.blit(glyph, (i * 8, 0))
        return out
