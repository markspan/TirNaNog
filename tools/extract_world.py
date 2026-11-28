"""Decode the original road network, objects, doors and Sidhe from the user's TAP.

Reads the player's own copy of the game at runtime (nothing extracted here
is committed) and writes a world JSON for ``python -m tirnanog --map``,
plus a report of what was decoded and how the self-checks came out. The
decoding lives in :mod:`tirnanog.original` (see its builder module and
docs/reverse-engineering.md).

Usage::

    python tools/extract_world.py .tnn_cache/TIRNANOG.TAP [--out FILE] [--report FILE] [--png FILE]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from tirnanog.original.builder import build
from tirnanog.original.memory import Memory


def main() -> None:
    """Decode the TAP named on the command line and write the files."""
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("tap", type=Path)
    ap.add_argument("--out", type=Path, default=Path(".tnn_cache/original_world.json"))
    ap.add_argument("--report", type=Path, default=Path(".tnn_cache/original_world_report.json"))
    ap.add_argument("--png", type=Path, help="also draw the decoded map (needs opencv)")
    args = ap.parse_args()
    world, report = build(Memory.from_tap(args.tap))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(world, indent=1), "utf-8")
    args.report.write_text(json.dumps(report, indent=1), "utf-8")
    if args.png:
        from tirnanog.original.preview import render_png
        render_png(world, args.png)
    c = report["check"]
    print(f"{len(world['paths'])} roads, {len(world['items'])} objects, {len(world['doors'])} doors; "
          f"border check {c['border_road_ends_matched']} matched / {c['unmatched']} unmatched "
          f"-> {args.out}")
    for note in report["notes"] + [f"unresolved lock {u}" for u in report["unresolved_locks"]]:
        print(" ", note)


if __name__ == "__main__":
    main()
