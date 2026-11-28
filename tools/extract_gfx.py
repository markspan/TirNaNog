"""Extract the original bitmaps from the user's TAP as engine sprite sheets.

Like the map, the art is read from the player's own copy at runtime and
written to a git-ignored folder; nothing is committed. Use it with::

    python tools/extract_gfx.py .tnn_cache/TIRNANOG.TAP     # -> .tnn_cache/assets/
    python -m tirnanog --assets .tnn_cache/assets --map .tnn_cache/original_world.json

Format (see docs/reverse-engineering.md): 256 entries of 4 bytes at 0x9034,
``[offset word][height in chars | 0x80][width in chars]``; pixel data at
0x9436 + offset, one bit per pixel, ``width`` bytes per scan line, top to
bottom. Bit 7 of the height is a runtime "already mirrored" flag.

* Hero: frames 0x01..0x14 (0x01-0x0E walk, 0x10 at rest, 0x14 thrust),
  each with a mask from the table at 0x7F87 (0x1F..0x28). The mask makes
  the figure solid (paper colour) so it hides the scenery behind it.
* Sidhe: frames 0xB4..0xBA, drawn without a mask (OR/XOR).
* Objects: an object's gfx byte is its bitmap index, so every bitmap is
  also written as ``gfx_XX`` for the items extract_world.py names that way.
* ``stage.json`` + ``charset.png``: sky colours per compass point (0x6352),
  the hero mask table and the game font, for the stage renderer.
"""
from __future__ import annotations

import argparse
import json
import os
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from extract_tnn import load_memory  # noqa: E402

BITMAP_TABLE = 0x9034
BITMAP_DATA = 0x9436
BITMAP_COUNT = 256
HERO_MASKS = 0x7F87           # mask bitmap index per hero frame
SKY_COLOURS = 0x6352          # 4 compass points x 8 attribute rows
CHARSET = 0xFD00              # 96 glyphs, chars 0x20..0x7F (door icons use 0x60+)
HERO_FRAMES = range(0x01, 0x15)
SIDHE_FRAMES = range(0xB4, 0xBB)
INK = (0, 0, 0, 255)
PAPER = (0, 0xD7, 0xD7, 255)  # the renderer's cyan ground
CLEAR = (0, 0, 0, 0)

# Placeholder prop kinds used by the engine's maps, mapped to the closest
# original scenery bitmap (by eye). Doors are drawn by the renderer.
PROP_BITMAPS = {"tree": 0x4D, "stone": 0x3D, "standing_stone": 0x3C, "reeds": 0x42,
                "rock_wall": 0x43, "cave_mouth": 0x4A, "altar": 0xC4}


def bitmap(mem: bytes, index: int) -> list[list[int]] | None:
    """Rows of 0/1 pixels, or None for an empty or implausible entry."""
    a = BITMAP_TABLE + 4 * index
    offset = struct.unpack_from("<H", mem, a)[0]
    h, w = mem[a + 2] & 0x7F, mem[a + 3] & 0x7F
    if not (0 < h <= 24 and 0 < w <= 32):
        return None
    base = BITMAP_DATA + offset
    return [[(mem[base + y * w + x // 8] >> (7 - x % 8)) & 1 for x in range(w * 8)]
            for y in range(h * 8)]


def surface(rows: list[list[int]], mask: list[list[int]] | None = None):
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
    import pygame
    fw = max(f.get_width() for f in frames)
    fh = max(f.get_height() for f in frames)
    s = pygame.Surface((fw * len(frames), fh), pygame.SRCALPHA)
    s.fill(CLEAR)
    for i, f in enumerate(frames):    # bottom-centre each frame in its cell
        s.blit(f, (i * fw + (fw - f.get_width()) // 2, fh - f.get_height()))
    return s, fw, fh


def extract(mem: bytes, out: Path) -> dict:
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    import pygame
    out.mkdir(parents=True, exist_ok=True)
    manifest: dict[str, dict] = {}

    hero = [surface(bitmap(mem, f), bitmap(mem, mem[HERO_MASKS + f])) for f in HERO_FRAMES]
    s, fw, fh = sheet(hero)
    pygame.image.save(s, str(out / "hero.png"))
    idx = {f: i for i, f in enumerate(HERO_FRAMES)}
    manifest["hero"] = {"sheet": "hero.png", "frame_w": fw, "frame_h": fh,
                        "anims": {"stand": [idx[0x10]],
                                  "walk": [idx[f] for f in range(0x01, 0x0F)],
                                  "thrust": [idx[0x14]]}}

    sidhe = [surface(bitmap(mem, f)) for f in SIDHE_FRAMES]
    s, fw, fh = sheet(sidhe)
    pygame.image.save(s, str(out / "sidhe.png"))
    manifest["sidhe"] = {"sheet": "sidhe.png", "frame_w": fw, "frame_h": fh,
                         "anims": {"stand": [0], "walk": list(range(len(sidhe)))}}

    written = 0
    for i in range(BITMAP_COUNT):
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

    # Font glyphs (one 8x8 sheet row) and the stage tables for the
    # Spectrum-style renderer (render/stage.py).
    glyphs = [[[(mem[CHARSET + 8 * g + y] >> (7 - x)) & 1 for x in range(8)] for y in range(8)]
              for g in range(96)]
    s, _, _ = sheet([surface(g) for g in glyphs])
    pygame.image.save(s, str(out / "charset.png"))
    (out / "stage.json").write_text(json.dumps({
        "sky": list(mem[SKY_COLOURS:SKY_COLOURS + 32]),
        "hero_masks": list(mem[HERO_MASKS:HERO_MASKS + 0x15]),
        "charset": "charset.png"}, indent=1), "utf-8")
    return {"bitmaps": written, "hero_frames": len(hero), "sidhe_frames": len(sidhe)}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("tap", type=Path)
    ap.add_argument("--out", type=Path, default=Path(".tnn_cache/assets"))
    args = ap.parse_args()
    stats = extract(bytes(load_memory(args.tap)), args.out)
    print(f"{stats['bitmaps']} bitmaps, hero {stats['hero_frames']} frames, "
          f"sidhe {stats['sidhe_frames']} frames -> {args.out}/manifest.json")


if __name__ == "__main__":
    main()
