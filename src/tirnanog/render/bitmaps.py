"""The original game's bitmaps, and the one-bit layer they are drawn on.

The stage renderer works like the Spectrum: it first draws a one-bit
picture (:class:`InkLayer`, white = ink) and colours it afterwards, one
attribute per character row. The bitmaps come from the player's TAP via
``tools/extract_gfx.py``, which writes ``gfx_XX.png`` for every bitmap and
``stage.json`` with the tables the renderer needs.
"""

from __future__ import annotations

import json
from pathlib import Path

import pygame

STAGE_TABLES = "stage.json"
"""Written by the graphics extractor: sky colours, hero masks, charset."""

INK = (255, 255, 255)
PAPER = (0, 0, 0)


def available(asset_dir: Path | None) -> bool:
    """True if ``asset_dir`` holds the extracted original art."""
    return asset_dir is not None and (asset_dir / STAGE_TABLES).exists()


def gfx_index(sprite: str) -> int | None:
    """The original bitmap number in a sprite name such as ``"gfx_7d|sword"``."""
    for name in sprite.split("|"):
        if name.startswith("gfx_"):
            try:
                return int(name[4:], 16)
            except ValueError:
                return None
    return None


def _one_bit(img: pygame.Surface) -> pygame.Surface:
    """Any opaque pixel of ``img`` as ink, the rest as paper."""
    return pygame.mask.from_surface(img).to_surface(setcolor=INK, unsetcolor=PAPER)


class Bitmaps:
    """The original bitmaps as one-bit surfaces, plus the extracted tables.

    * :attr:`sky`: 32 attribute bytes, 8 rows per camera direction (0x6352);
    * :attr:`hero_masks`: the mask bitmap for each hero frame (0x7F87);
    * :attr:`glyphs`: the game's font, characters 0x20 upwards.
    """

    def __init__(self, asset_dir: Path) -> None:
        """Load the tables and font from ``asset_dir``; bitmaps load on first use."""
        self.dir = asset_dir
        self._cache: dict[tuple[int, bool], pygame.Surface | None] = {}
        self._stamps: dict[int, tuple[tuple[str, int], ...]] = {}
        tables = json.loads((asset_dir / STAGE_TABLES).read_text("utf-8"))
        self.sky: list[int] = tables["sky"]
        self.hero_masks: list[int] = tables["hero_masks"]
        sheet = pygame.image.load(str(asset_dir / tables["charset"]))
        self.glyphs = [_one_bit(sheet.subsurface((8 * i, 0, 8, 8)))
                       for i in range(sheet.get_width() // 8)]

    def get(self, index: int, flip: bool = False) -> pygame.Surface | None:
        """Bitmap ``index`` (0-255), mirrored if ``flip``; None if missing."""
        key = (index & 0xFF, flip)
        if key not in self._cache:
            path = self.dir / f"gfx_{index & 0xFF:02x}.png"
            surf = _one_bit(pygame.image.load(str(path))) if path.exists() else None
            if surf is not None:
                surf = self._stamped(index & 0xFF, surf)
                if flip:
                    surf = pygame.transform.flip(surf, True, False)
            self._cache[key] = surf
        return self._cache[key]

    def set_stamps(self, stamps: dict[int, list[tuple[str, int]]]) -> None:
        """Letters stamped into bitmaps (the Altar's and the tablet's), as
        (letter, byte offset) per bitmap. The original writes them into
        the bitmap itself (0x7A35), so every picture using it shows them."""
        new = {k: tuple(v) for k, v in stamps.items()}
        if new == self._stamps:
            return
        for index in set(new) | set(self._stamps):
            self._cache.pop((index, False), None)
            self._cache.pop((index, True), None)
        self._stamps = new

    def _stamped(self, index: int, surf: pygame.Surface) -> pygame.Surface:
        """``surf`` with bitmap ``index``'s letters: each 8 by 8, half a
        character right of the byte it is given at (row * width + column)."""
        letters = self._stamps.get(index)
        if not letters:
            return surf
        surf, width = surf.copy(), max(1, surf.get_width() // 8)
        for letter, offset in letters:
            row, col = divmod(offset, width)
            code = ord(letter) - 0x20
            surf.fill(PAPER, (col * 8 + 4, row, 8, 8))
            if 0 <= code < len(self.glyphs):
                surf.blit(self.glyphs[code], (col * 8 + 4, row))
        return surf

    def width_chars(self, index: int) -> int:
        """Width of bitmap ``index`` in 8-pixel characters (0 if missing)."""
        surf = self.get(index)
        return surf.get_width() // 8 if surf else 0


class InkLayer:
    """A one-bit picture being drawn: bitmaps are OR-ed onto it."""

    def __init__(self, bitmaps: Bitmaps, size: tuple[int, int]) -> None:
        """A blank layer of ``size`` pixels drawing with ``bitmaps``."""
        self.bmp = bitmaps
        self.surface = pygame.Surface(size)

    @property
    def width(self) -> int:
        """Width in pixels."""
        return self.surface.get_width()

    def clear(self) -> None:
        """Back to all paper."""
        self.surface.fill(PAPER)

    def blit(self, surf: pygame.Surface | None, x: float, y: float) -> None:
        """OR ``surf`` onto the layer with its top-left at (x, y)."""
        if surf is not None:
            self.surface.blit(surf, (round(x), round(y)), special_flags=pygame.BLEND_RGB_MAX)

    def bitmap(self, index: int, x: float, y: float, flip: bool = False) -> None:
        """OR bitmap ``index`` onto the layer with its top-left at (x, y)."""
        self.blit(self.bmp.get(index, flip), x, y)

    def standing(self, index: int, cx: float, bottom: float, flip: bool = False) -> None:
        """Bitmap ``index`` centred on ``cx`` with its last row at ``bottom``."""
        surf = self.bmp.get(index, flip)
        if surf is not None:
            self.blit(surf, cx - surf.get_width() / 2, bottom - surf.get_height())

    def strip(self, index: int, offset: float, y: int) -> None:
        """Bitmap ``index`` as a full-width strip at row ``y``, scrolled
        ``offset`` pixels to the right and wrapping round."""
        surf = self.bmp.get(index)
        if surf is None:
            return
        x = round(offset) % surf.get_width()
        self.blit(surf, x, y)
        self.blit(surf, x - surf.get_width(), y)

    def erase(self, rect: tuple[int, int, int, int]) -> None:
        """Clear a rectangle back to paper."""
        self.surface.fill(PAPER, rect)

    def cut_out(self, mask: pygame.Surface, x: float, y: float) -> None:
        """Clear the pixels set in ``mask`` (a figure that hides the scenery)."""
        self.surface.blit(mask, (round(x), round(y)), special_flags=pygame.BLEND_RGB_SUB)
