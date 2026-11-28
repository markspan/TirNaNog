"""Dump the original's locations and object lists from the user's TAP, for study.

Nothing extracted is committed: the output goes to the git-ignored
``.tnn_cache/``. The dump is described in :mod:`tirnanog.original.catalogue`;
the playable map comes from ``tools/extract_world.py``.

Usage::

    python tools/extract_tnn.py path/to/TIRNANOG.TAP [--out .tnn_cache/original.json]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from tirnanog.original.catalogue import extract
from tirnanog.original.memory import load_tap


def main() -> None:
    """Dump the TAP named on the command line."""
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("tap", type=Path)
    ap.add_argument("--out", type=Path, default=Path(".tnn_cache/original.json"))
    args = ap.parse_args()
    data = extract(load_tap(args.tap))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(data, indent=1), "utf-8")
    n_obj = sum(len(loc["objects"]) for loc in data["locations"]) + sum(
        len(lst["objects"]) for lst in data["unassigned_object_lists"])
    print(f"wrote {args.out}: {len(data['locations'])} locations, {n_obj} objects")


if __name__ == "__main__":
    main()
