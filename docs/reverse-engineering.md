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

## Sources

Besides our own tracing, the community SkoolKit disassembly by Michael Cook
(github.com/mrcook/zx-spectrum-games, `tir-na-nog/`; HTML at
luny.co.uk/sinclair/gargoyle/tirdis) labels most routines and data. It is
read for reference only; nothing from it is copied into this repository.
Every format below was checked against the data by `tools/extract_world.py`.

## Area records (confirmed)

23 records of 26 bytes at 0xE010; area index n (1-based) is at
0xE010 + 26*(n-1). On entry the record is copied to 0xDFDF.

```
+0  word  scenery item list          +11 word  creature (Sidhe) list
+2  word  scenery string list        +13 byte  background type
+4  word  east-west road table       +14 byte  background colour
+6  word  north-south road table     +15 byte  ?
+8  word  object-list slot           +16 4xb   neighbour on local side 0..3
+10 byte  compass offset (rot)       +20 word  name text, +22/+24 ?
```

* Each area is a 512 x 512 square in its own frame: `u` east, `v` south,
  positions stored as half values (0..255; one step is 8 units). The hero
  is at ($DFC5, $DFC3) = (u, v) in full units.
* True compass = local + rot. Rotating the local frame clockwise by `rot`
  quarter turns lets one road table serve several areas.
* Neighbour on local side k lies in true direction (k + rot) & 3; 0 = none.
  The overworld is a 3 x 3 grid around Central Plain (index 1, rot 0):
  Badhelm, Lon Liath, Stormbase / Plain of Lies, Central Plain, Tir Clachan /
  Lava Flats, Slige Warrens, Glasmarsh. The four edge areas share one road
  table (rot 0..3), the four corners another, and the interiors Ceardach
  Calum, Forest of Cern, Dun Dhomnuil and An Lin reuse the corner table,
  Tir Falamh the Central Plain table.
* The hero starts in area 5 (Altar of the Seal) at (u, v) = (140, 100).

## Road tables (confirmed)

4-byte records `[area filter][axis][start][end]`, sorted by axis; an axis of
0xFF ends the table. Filter 0 = every area using the table, otherwise only
that area index. Values are half units. In the table at +4 the axis is `v`
(east-west roads), in the one at +6 it is `u`. Self-check: all 24 road ends
on inner area borders meet a road in the neighbouring area; the other seven
axis/rotation conventions get at most 12 of 24.

## Doors and caves (confirmed)

Scenery strings: `[v][u][cols][area filter][n][n item bitmaps][exit count]`
then 12-byte exit records; a 0 first byte ends the list.

```
+0 v, +1 u   door position (scenery beside the road; snap to the road)
+2           bitmap of the door
+3           high nibble: side of the road (camera direction it is drawn in)
+4           0x80 = invisible door (drawn only while $DFCE bit 7 is set);
             low nibble type: 0 area, 1 one-room cave, 2..4 passage
+5           lock: gfx id of the object that opens it (0 = open)
+6           only in this area (0 = all); also selects the cave object lists
+7           type 0: target area index
+8 v', +9 u' type 0: arrival position; type 1: cave object-list index
+10          type 0: arrival camera (+/-1 by walking direction)
+10/+11      types 2..4: pointer to the exit record at the other end
```

* Exit check (0x89E0) compares only the along-road coordinate (+/-12).
* Cave objects: slot = (+6 ? 0xEF55 : area slot) + 2 * byte 9.
* Passages are a single road of 196, 140 or 222 units (types 2, 3, 4).
* Tir Falamh (index 17) is special-cased on entry (0x8AC2): its exit is
  rewritten to return you where you came from.
* The Glasmarsh/An Lin doors take gfx 0x92, the Stone of Fal, which is
  in no object list, so an action must create it (probably the trade
  with Sgorr Brag for the halberd).

## Bitmaps (confirmed)

256 entries of 4 bytes at 0x9034: `[offset word][height in chars][width in
chars]`; bit 7 of the height is a runtime "mirrored" flag. Pixels start at
0x9436 + offset (the blitter at 0x7B47 adds 0x9436), one bit per pixel,
`width` bytes per scan line, top to bottom. 201 entries are in use.

* Hero frames 0x01-0x14: 0x01-0x0E walk, 0x0F-0x11 side standing
  (0x10 = at rest, see $DFBF), 0x12/0x13 front and back, 0x14 thrust.
  All face right. The mask for each frame is in the table at 0x7F87
  (0x1F-0x28); masked pixels are cleared to paper before the ink is drawn.
* Sidhe walk 0xB4-0xBA, cycled by 0x831A; drawn with OR or XOR, no mask.
* An object's gfx byte is its bitmap index (daisy 0x95, key 0x8C, ...).
* Scenery: doors 0x40/0x41, trees, stones and rocks around 0x3C-0x53,
  horizon strips 0xD1-0xD5, compass 0xC9.

## Object records (confirmed structure, field meaning partly inferred)

66 list heads at 0xEF0D. Each record: `b0 b1 gfx attr next(word) name^`.

* `b0, b1`: position (v, u) in half units in the owning area or cave;
  cave contents sit on the cave road at v = 50.
* `gfx`: graphic id (all Bones are 0xA4, all Scrolls 0x78).
* `attr` bits seen: 0x01 on every weapon; 0x40 on the four Oracle ores;
  0x10 on Spade, Feather, Halberd; 0x02 Lugh's Spear; 0x04 Book; 0x0A Cauldron.

## Runtime state (observed under emulation)

* 0xDFB0..0xDFEF hero block. 0xDFC5 changes as the hero walks;
  0xDFBB/0xDFC2 hold two pointers that swap on camera rotation.
* 0x93D0.. pool of 20-byte actor slots, chained as a free list.

## Still unknown

* Creature table and behaviour (per-area list at area +11; POKEs hint at
  0x85BA and 0x83BF for Sidhe).
* The action table (drops, trades, digs, the seal) and scenery art.
* Meaning of area bytes +15, +22, +24 and of `attr` bits beyond the above.

## Tools

* `tools/extract_tnn.py`: TAP -> JSON (locations, objects, texts).
* `tools/extract_world.py`: TAP -> playable world (roads, objects, doors,
  cave and passage rooms) plus a report and an optional map drawing.
* `tools/extract_gfx.py`: TAP -> sprite sheets and `manifest.json`.
* `tools/re/specharness.py`: headless Spectrum on SkoolKit's C simulator:
  hold keys for N frames, screenshot, and trace memory reads on the Python
  core. Requires `pip install skoolkit`.

## Printed maps

Superseded for geometry by the decoded road tables, but still useful for
names and cross-checking. Besides the painted Crash/Zzap! map there are
the Crash #27 line map, the Micromania region maps and a fan-made
per-region schematic with objects and keys (all in the local cache).

### Crash/Zzap! "The Map"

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
