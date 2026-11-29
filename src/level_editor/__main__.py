"""Command line: ``python -m level_editor [MAP] [--assets DIR]``.

Opens ``MAP`` (a world JSON file), or a new map that Ctrl+S saves to
``MAP`` when the file does not exist yet.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from .app import EditorApp


def main() -> None:
    """Parse the command line and run the editor."""
    parser = argparse.ArgumentParser(description="Tir Na Nog map editor")
    parser.add_argument("map", nargs="?", type=Path, help="world JSON to edit (created on save)")
    parser.add_argument("--assets", type=Path,
                        help="art for play from here (passed on to the game)")
    args = parser.parse_args()
    EditorApp(args.map, args.assets).run()


if __name__ == "__main__":
    main()
