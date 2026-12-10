"""Build the Fionn episode's sprite sheets from Mark's own source drawings.

    python episodes/fionn/art/tools/build_sprites.py

Reads ``art/source/`` and writes ``art/sprites/``:

* ``fionn_walk.png``     14 frames, 192 x 224 each (figure 208 px tall)
* ``bran_walk.png``      8 frames, 176 x 124 (dark hound: ink coat)
* ``sceolang_walk.png``  8 frames, 176 x 124 (light hound: paper coat)
* ``manifest.json``      frame sizes and animation lists, in the format of
                         the remake's sprite manifest
* ``contact_sheet.png``  every frame by day and by night, for review

Sheet pixels: black = ink, white = opaque paper (replaced by the area's
paper colour at load time), transparent = background. All sprites face
right; the engine mirrors them for left.
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
ART = HERE.parent
sys.path.insert(0, str(HERE))

import fionn_tones  # noqa: E402
import wolf_convert  # noqa: E402

FIONN_FRAMES = 14
INK, PAPER = (0, 0, 0, 255), (255, 255, 255, 255)
DAY_PAPER, DAY_INK = (0, 215, 215), (0, 0, 0)
NIGHT_PAPER, NIGHT_INK = (0, 0, 0), (0, 0, 215)


def fionn_frames() -> list[np.ndarray]:
    """Mark's 23-frame walk, converted, then 14 frames evenly over the cycle."""
    gif = Image.open(ART / "source" / "fionn_walk.gif")
    with tempfile.TemporaryDirectory() as tmp:
        paths = []
        for i in range(gif.n_frames):
            gif.seek(i)
            path = Path(tmp) / f"f{i:02d}.png"
            gif.convert("RGB").save(path)
            paths.append(str(path))
        cycle = fionn_tones.convert_cycle(paths)
    return [cycle[round(i * len(cycle) / FIONN_FRAMES)] for i in range(FIONN_FRAMES)]


Colour = tuple[int, ...]


def tinted(frames: list[np.ndarray], paper: Colour, ink: Colour, bg: Colour) -> np.ndarray:
    """The frames side by side (0 background, 1 paper, 2 ink), coloured;
    the colours' length (3 or 4) sets the channels."""
    h, w = frames[0].shape
    img = np.zeros((h, w * len(frames), len(bg)), np.uint8)
    img[:] = bg
    for k, f in enumerate(frames):
        tile = img[:, k * w:(k + 1) * w]
        tile[f == 1] = paper
        tile[f == 2] = ink
    return img


def sheet(frames: list[np.ndarray]) -> Image.Image:
    """The game's sprite sheet: black ink, white paper, transparent around."""
    return Image.fromarray(tinted(frames, PAPER, INK, (0, 0, 0, 0)), "RGBA")


def main() -> None:
    """Write the sprite sheets, their manifest and a contact sheet to ``art/sprites``."""
    out = ART / "sprites"
    out.mkdir(exist_ok=True)
    panels = [wolf_convert.analyse(p) for p in wolf_convert.panels()]
    sets = {
        "fionn": (fionn_frames(), "walk"),
        "sceolang": (wolf_convert.convert(False, panels), "walk"),
        "bran": (wolf_convert.convert(True, panels), "walk"),
    }
    manifest = {}
    rows = []
    for name, (frames, anim) in sets.items():
        sheet(frames).save(out / f"{name}_{anim}.png")
        h, w = frames[0].shape
        manifest[name] = {"sheet": f"{name}_{anim}.png", "frame_w": w, "frame_h": h,
                          "anims": {anim: list(range(len(frames))), "stand": [0]}}
        for paper, ink in ((DAY_PAPER, DAY_INK), (NIGHT_PAPER, NIGHT_INK)):
            row = tinted(frames, paper, ink, paper)
            rows.append(row)
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1), "utf-8")
    W = max(r.shape[1] for r in rows)
    contact = np.vstack([np.pad(r, ((0, 0), (0, W - r.shape[1]), (0, 0))) for r in rows])
    Image.fromarray(contact).save(out / "contact_sheet.png")
    for name, (frames, _) in sets.items():
        print(f"{name}: {len(frames)} frames of {frames[0].shape[1]} x {frames[0].shape[0]}")


if __name__ == "__main__":
    main()
