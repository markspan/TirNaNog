"""The original bitmaps, font and screen tables as files for the engine.

Bitmap table (:data:`~.addresses.BITMAP_TABLE`): 256 entries of 4 bytes,
``[offset word][height in chars | 0x80][width in chars]``; the pixels are
at :data:`~.addresses.BITMAP_DATA` + offset, one bit per pixel, ``width``
bytes per scan line, top to bottom. Bit 7 of the height is a run-time
"already mirrored" flag.

What :func:`extract` writes:

* ``hero.png``: frames 0x01..0x14 (0x01-0x0E walk, 0x10 at rest, 0x14
  thrust), each with its mask (table 0x7F87) painted as solid paper so the
  figure hides the scenery behind it;
* ``sidhe.png``: frames 0xB4..0xBA, drawn without a mask;
* ``gfx_XX.png`` for every bitmap: an object's gfx byte is its bitmap,
  so maps name object sprites ``gfx_XX``;
* ``manifest.json`` for the sprite bank, ``charset.png`` (the font) and
  ``stage.json`` (sky colours, hero masks) for the stage renderer.
"""

from __future__ import annotations

import json
import os
import struct
from pathlib import Path

from . import addresses as A

HERO_FRAMES = range(0x01, 0x15)
HERO_WALK = range(0x01, 0x0F)
HERO_STAND, HERO_THRUST = 0x10, 0x14
SIDHE_FRAMES = range(0xB4, 0xBB)
MAX_HEIGHT, MAX_WIDTH = 24, 32      # characters; anything larger is not a bitmap
GLYPHS = 96

INK = (0, 0, 0, 255)
PAPER = (0, 0xD7, 0xD7, 255)        # the perspective renderer's cyan ground
CLEAR = (0, 0, 0, 0)

# Placeholder prop kinds of hand-made maps, mapped to the closest original
# scenery bitmap (by eye).
PROP_BITMAPS = {"tree": 0x4D, "stone": 0x3D, "standing_stone": 0x3C, "reeds": 0x42,
                "rock_wall": 0x43, "cave_mouth": 0x4A, "altar": 0xC4}

Pixels = list[list[int]]


def bitmap(mem: bytes, index: int) -> Pixels | None:
    """Bitmap ``index`` as rows of 0/1 pixels, or None for an empty or
    implausible entry."""
    a = A.BITMAP_TABLE + 4 * index
    offset = struct.unpack_from("<H", mem, a)[0]
    h, w = mem[a + 2] & 0x7F, mem[a + 3] & 0x7F
    if not (0 < h <= MAX_HEIGHT and 0 < w <= MAX_WIDTH):
        return None
    base = A.BITMAP_DATA + offset
    return [[(mem[base + y * w + x // 8] >> (7 - x % 8)) & 1 for x in range(w * 8)]
            for y in range(h * 8)]


def glyph(mem: bytes, code: int) -> Pixels:
    """Character ``code`` - 0x20 of the game's font as 8 x 8 pixels."""
    return [[(mem[A.CHARSET + 8 * code + y] >> (7 - x)) & 1 for x in range(8)]
            for y in range(8)]


def known_bitmap(mem: bytes, index: int) -> Pixels:
    """Bitmap ``index``, which the game is known to hold (hero, Sidhe)."""
    rows = bitmap(mem, index)
    if rows is None:
        raise ValueError(f"bitmap {index:#x} is empty: is this the right TAP?")
    return rows


def surface(rows: Pixels, mask: Pixels | None = None):
    """Pixels as a pygame surface: ink where set, paper where only the
    mask is set, transparent elsewhere."""
    import pygame
    h, w = len(rows), len(rows[0])
    s = pygame.Surface((w, h), pygame.SRCALPHA)
    s.fill(CLEAR)
    for y in range(h):
        for x in range(w):
            if rows[y][x]:
                s.set_at((x, y), INK)
            elif mask and y < len(mask) and x < len(mask[y]) and mask[y][x]:
                s.set_at((x, y), PAPER)
    return s


def sheet(frames: list):
    """Frames side by side in equal cells, each bottom-centred. Returns
    (sheet, cell width, cell height)."""
    import pygame
    fw = max(f.get_width() for f in frames)
    fh = max(f.get_height() for f in frames)
    s = pygame.Surface((fw * len(frames), fh), pygame.SRCALPHA)
    s.fill(CLEAR)
    for i, f in enumerate(frames):
        s.blit(f, (i * fw + (fw - f.get_width()) // 2, fh - f.get_height()))
    return s, fw, fh


def extract(mem: bytes, out: Path) -> dict:
    """Write every file listed in the module doc to ``out``; returns counts."""
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    import pygame
    out.mkdir(parents=True, exist_ok=True)
    manifest: dict[str, dict] = {}

    hero = [surface(known_bitmap(mem, f), bitmap(mem, mem[A.HERO_MASKS + f])) for f in HERO_FRAMES]
    s, fw, fh = sheet(hero)
    pygame.image.save(s, str(out / "hero.png"))
    idx = {f: i for i, f in enumerate(HERO_FRAMES)}
    manifest["hero"] = {"sheet": "hero.png", "frame_w": fw, "frame_h": fh,
                        "anims": {"stand": [idx[HERO_STAND]],
                                  "walk": [idx[f] for f in HERO_WALK],
                                  "thrust": [idx[HERO_THRUST]]}}

    sidhe = [surface(known_bitmap(mem, f)) for f in SIDHE_FRAMES]
    s, fw, fh = sheet(sidhe)
    pygame.image.save(s, str(out / "sidhe.png"))
    manifest["sidhe"] = {"sheet": "sidhe.png", "frame_w": fw, "frame_h": fh,
                         "anims": {"stand": [0], "walk": list(range(len(sidhe)))}}

    written = 0
    for i in range(A.BITMAP_COUNT):
        rows = bitmap(mem, i)
        if rows is None:
            continue
        name = f"gfx_{i:02x}"
        pygame.image.save(surface(rows), str(out / f"{name}.png"))
        manifest[name] = {"image": f"{name}.png"}
        written += 1
    for kind, i in PROP_BITMAPS.items():
        manifest[kind] = {"image": f"gfx_{i:02x}.png"}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1), "utf-8")

    s, _, _ = sheet([surface(glyph(mem, g)) for g in range(GLYPHS)])
    pygame.image.save(s, str(out / "charset.png"))
    (out / "stage.json").write_text(json.dumps({
        "sky": list(mem[A.SKY_COLOURS:A.SKY_COLOURS + 32]),
        "hero_masks": list(mem[A.HERO_MASKS:A.HERO_MASKS + 0x15]),
        "charset": "charset.png"}, indent=1), "utf-8")
    return {"bitmaps": written, "hero_frames": len(hero), "sidhe_frames": len(sidhe)}
