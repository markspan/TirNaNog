"""Command line: ``python -m tirnanog [--map FILE] [--assets DIR] [--seed N]
[--combat MODEL] [--start X,Y] [--facing N|E|S|W]``."""

from __future__ import annotations

import argparse
from pathlib import Path

from .game import App
from .geometry import Facing, Vec2
from .systems.combat import MODELS


def main() -> None:
    """Parse the command line and run the game."""
    parser = argparse.ArgumentParser(description="Tir Na Nog remake")
    parser.add_argument("--map", type=Path, help="world JSON (default: bundled demo)")
    parser.add_argument("--assets", type=Path, help="directory with manifest.json")
    parser.add_argument("--seed", type=int, help="random seed for reproducible runs")
    parser.add_argument("--combat", choices=sorted(MODELS), default="rpg",
                        help="fights with ordinary creatures: rpg (Elo-rated progression, "
                             "default) or classic (fixed odds)")
    parser.add_argument("--start", type=lambda t: Vec2.from_seq([float(v) for v in t.split(",")]),
                        metavar="X,Y", help="start on the road nearest this point "
                                            "(the level editor's play from here)")
    parser.add_argument("--facing", type=Facing.parse, help="camera at the start")
    args = parser.parse_args()
    App(args.map, args.assets, args.seed, args.combat,
        start=args.start, camera=args.facing).run()


if __name__ == "__main__":
    main()
