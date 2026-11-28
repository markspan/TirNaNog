"""Extract the original bitmaps from the user's TAP as engine sprite sheets.

Like the map, the art is read from the player's own copy at runtime and
written to a git-ignored folder; nothing is committed. What is written is
described in :mod:`tirnanog.original.graphics`. Use it with::

    python tools/extract_gfx.py .tnn_cache/TIRNANOG.TAP     # -> .tnn_cache/assets/
    python -m tirnanog --assets .tnn_cache/assets --map .tnn_cache/original_world.json
"""
from __future__ import annotations

import argparse
from pathlib import Path

from tirnanog.original.graphics import extract
from tirnanog.original.memory import load_tap


def main() -> None:
    """Extract the art from the TAP named on the command line."""
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("tap", type=Path)
    ap.add_argument("--out", type=Path, default=Path(".tnn_cache/assets"))
    args = ap.parse_args()
    stats = extract(bytes(load_tap(args.tap)), args.out)
    print(f"{stats['bitmaps']} bitmaps, hero {stats['hero_frames']} frames, "
          f"sidhe {stats['sidhe_frames']} frames -> {args.out}/manifest.json")


if __name__ == "__main__":
    main()
