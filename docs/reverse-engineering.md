# Reverse-engineering notes: original Tir Na Nog (ZX Spectrum 48K)

These notes describe *formats*, not content. Game data is read at runtime
from the player's own TAP by `tools/extract_tnn.py` into a git-ignored cache.

## Tape layout (TIRNANOG.TAP, 46 509 bytes)

| Block | Type | Load | Length | Notes |
|---|---|---|---|---|
| TirNaNog1 | BASIC | - | 55 | `CLEAR 24099: LOAD ""SCREEN$ ...: RANDOMIZE USR 24100` |
| TirNaNog2 | CODE | 0x4000 | 6912 | loading screen |
| TirNaNog3 | CODE | 0xFD00 | 768 | 96-glyph character set |
| TirNaNog4 | CODE | 0x5E24 | 38674 | engine + data, entry 0x5E24 |

No protection; `tap2sna.py TIRNANOG.TAP tnn.z80` (SkoolKit) gives a snapshot
at the entry point with valid system variables. Starting the code cold
without them drops into the ROM editor.

## Text

Lowercase ASCII, `+` = line break, `^` = terminator. No compression.

## Location records (confirmed)

22 named records, 26 bytes each, from 0xE018:

```
+0  word  pointer to object-list head slot (into table at 0xEF0D)
+2  10 B  parameters (meaning unknown; byte 0 looks like a 0-3 rotation)
+12 word  pointer to name text
+14 word  ?
+16 word  ?
+18 4xword scenery descriptor pointers (probably one per view direction)
```

Confirmed against published walkthroughs: the object list of Glasmarsh holds
the Daisy, Lava Flats the Ring, Ice Cave the Ice and a Half Torc, Dun
Dhomnuil the Honeycomb, An Lin the Halberd and the "finger" Scroll.

## Object records (confirmed structure, field meaning partly inferred)

66 list heads at 0xEF0D. Each record: `b0 b1 gfx attr next(word) name^`.

* `b0, b1`: position; many container items share (50, 96).
* `gfx`: graphic id (all Bones are 0xA4, all Scrolls 0x78).
* `attr` bits seen: 0x01 on every weapon; 0x40 on the four Oracle ores;
  0x10 on Spade, Feather, Halberd; 0x02 Lugh's Spear; 0x04 Book; 0x0A Cauldron.

## Runtime state (observed under emulation)

* 0xDFB0..0xDFEF hero block. 0xDFC5 changes as the hero walks;
  0xDFBB/0xDFC2 hold two pointers that swap on camera rotation.
* 0x93D0.. pool of 20-byte actor slots, chained as a free list.

## Still unknown

* Road geometry: segment table, junctions, lengths, door positions.
  Next step: trace reads while rotating at a junction and when crossing a
  location boundary (static reads on a straight road are only 0xECAF-0xECC7
  and 0xCF67-0xCF85).
* Creature table and behaviour (POKEs hint at 0x85BA and 0x83BF for Sidhe).
* Meaning of the location parameters and of `attr` bits beyond the above.

## Tools

* `tools/extract_tnn.py`: TAP -> JSON (locations, objects, texts).
* `tools/re/specharness.py`: headless Spectrum on SkoolKit's C simulator:
  hold keys for N frames, screenshot, and trace memory reads on the Python
  core. Requires `pip install skoolkit`.

## Printed map (Crash/Zzap! "The Map")

* Perspective: north-south roads meet at a vanishing point about 575 px above
  the scan's top edge; east-west roads are parallel within 1 degree.
* Road paint: core about RGB(245,205,110), 6-8 px, with 1-2 px dark outlines;
  in the pale south the core is 4 px and bluer (B about 136 vs 100).
* Door dots are muted ellipses (~10x8 px): salmon red = cave door, sage
  green = tunnel/transport, blue = invisible door, always on light paper
  beside a road. The legend numbers portals 1-20 (e.g. 4,5 long tunnel
  Stormbase-Lava Flats; 16-19 cyclic transport; 20 one way to Stormbase).
* Calibration against game coordinates (object b0/b1) is still to do; the
  map is a hand drawing, so lengths are approximate, topology is the goal.
