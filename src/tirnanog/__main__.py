"""Entry point: ``python -m tirnanog [--map FILE] [--assets DIR] [--seed N]``."""

from __future__ import annotations

import argparse
from pathlib import Path

from .game import App


def main() -> None:
    parser = argparse.ArgumentParser(description="Tir Na Nog remake")
    parser.add_argument("--map", type=Path, help="world JSON (default: bundled demo)")
    parser.add_argument("--assets", type=Path, help="directory with manifest.json")
    parser.add_argument("--seed", type=int, help="random seed for reproducible runs")
    parser.add_argument("--combat", choices=("rpg", "classic"), default="rpg",
                        help="rpg: Elo-rated progression (default); classic: fixed odds")
    args = parser.parse_args()
    App(args.map, args.assets, args.seed, args.combat).run()


if __name__ == "__main__":
    main()
