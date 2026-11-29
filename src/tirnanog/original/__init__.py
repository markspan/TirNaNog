"""Decoding the player's own copy of the original game.

Copyright in the original belongs to Carter Follis Software Associates.
Nothing decoded here is part of this project: these modules read the
player's TAP at runtime and write into a local, git-ignored cache
(``.tnn_cache/``), the way ScummVM uses original game files.

* :mod:`.memory`: the TAP laid out as the Spectrum's 64 KiB memory.
* :mod:`.addresses`: where the game keeps what (its memory map).
* :mod:`.records`: typed readers for the game's data records.
* :mod:`.actions`: the data the action code uses (kinds, lists, gifts, texts).
* :mod:`.frames`: placing each area's local coordinates on one map.
* :mod:`.builder`: turning the records into a world JSON for the engine.
* :mod:`.checks`: self-checks of the decoded map.
* :mod:`.graphics`: the bitmaps, font and screen tables as image files.
* :mod:`.catalogue`: a raw dump of locations and objects, for study.
* :mod:`.preview`: a picture of the decoded map (needs opencv).

The formats are documented in docs/reverse-engineering.md. Command line
front ends are in ``tools/``.
"""
