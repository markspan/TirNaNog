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
  You turn so the doorway is on your left or right and walk into it.
* Orientation (0x8B02, checked in the emulator): you keep walking the same
  way on screen. Area doors: camera = byte 10 - 1 if you walked in going
  right, + 1 if going left, so you head along byte 10 either way. Caves and
  passages keep the true camera: the room's compass offset is set so the
  corridor continues in the direction you walked in (0x8BDA).
* A passage is built from the end you enter (template rows 0x8976/0x898B):
  a rock with a door back where you came from, the corridor, a rock with
  the door out. Its objects come from the entry record, list index & 0x7F
  (0x8C50 doubles it and drops the high byte); both ends of the Altar's
  passage name list 1 (the Axe).
* Arriving through a door you stand off the road in front of it (the game
  has no path there) and walk out onto the road.
* Cave objects: slot = (+6 ? 0xEF55 : area slot) + 2 * byte 9.
* Passages are a single road of 196, 140 or 222 units (types 2, 3, 4).
* Tir Falamh (index 17) is special-cased on entry (0x8AC2): its exit is
  rewritten to return you where you came from.
* The Glasmarsh/An Lin doors take gfx 0x92, the Stone of Fal, an action
  scenery item in An Lin (see "Action scenery").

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

## The screen (confirmed against the emulator)

Rows 0-63 backdrop, rows 64-127 the stage (a 34 x 64 byte offscreen buffer
at 0xF608 built column by column by 0x6F22), panel below. One map unit
along the road is 4 pixels; there is no perspective.

* Open land (area +13 = 0): attribute rows 0-7 from the sky table at
  0x6352 (8 bytes per true compass point), then 0x30. Bitmaps: D1 grass
  edge at y=48, horizon D2+compass at y=24 (north D2 adds the birds D6 at
  x=64, y=16; south draws AD at x=128 and D4 at y=32), clouds CF at y=8
  when facing east or west. Interiors fill rows with the area's +14
  (sky) and +15 (ground) attributes and put D1 at y=40 (+13 = 1) or 56.
* Road (0x7107): far edge CD at stage rows 40-47, near edge CE at 56-63,
  16 px tiles phase-locked to the map; the far edge stops 2 units short of
  the ends. Side roads crossing ours (tolerance 4 units, so the 4-unit
  overshoot at every corner is not a road) get wedge CA on the far edge
  (bottom at row 48) or CC on the near edge (bottom at 64). Ends: CB.
* Scenery strings and single scenery items (area +0, `[v][u][bitmap]
  [flags]`, flags 0x1F area, 0x20 mirrored, 0x40 action) are visible from
  2 units behind to 9 ahead of the hero's road. With d = distance beyond
  the block's edge in map units, d >= 8 is not drawn, otherwise the bottom
  row is 59 (d < 6) or 64 - 4(d - 2). A string's items run left to right
  across 2 x `cols` units; in strings bit 7 of an item byte = mirrored.
* Doors in strings (0x7339): exit byte 3 = side << 4 | item slot. Seen from
  that side the slot shows door 0x40 (or slim 0x38) with the key's letter
  (char lock - 0x8C + 0x60 from the game font) stamped at x=12 (4), y=16.
  The first/last slot shows the side-on door (bitmap + 1) when the camera
  looks along the block and the door is within 4 units of the road.
* Objects on the road are drawn within 4 units; the hero is masked.
* Animation (0x7BDF, every frame, open land only): facing east/west the
  cloud strip at y=8 rotates 1 px per frame (left facing east); facing
  north the birds alternate DE/DF at (96, 16) every other frame; facing
  south the volcano smoke cycles D7-DA at (128, 0). Walking (0x5ECF)
  rotates the stage 4 px per map unit, the grass edge at y=48 by 1 px
  (parallax), indoors the ragged edge by 4 px. A full redraw (turning,
  new area) resets every layer.

## Action scenery

Scenery items with flag 0x40 are not drawn as pictures; they register an
action from the table at 0x7663 (Oracle's rock C5, Olc weed 5F, Nathair 19,
tablet 57, waterfall 54-56, Altar C4, faces B2, and 6F/7F/92/7E which hand
over an object through the "treasure" routine 0xDF88 -> 0xF395). The four
objects sit at 0xF34B, each a bitmap byte followed by an object record:
half torc (attr 0), Calum's Hammer (attr 2), Stone of Fal (attr 2), oak
leaf (attr 0). The Stone of Fal (gfx 0x92) opens the Glasmarsh/An Lin
doors. Until 0xF395 is decoded the extractor places those four as
ordinary objects tagged `from_action`.

## Sidhe (read from the code, 0x82F6..0x85E0)

Area +11 points at a 20-byte record; 0 means the area has no Sidhe. Only
the record of the hero's current area ($DFEA) runs, so a Sidhe waits
wherever it was while the hero is elsewhere, and never leaves its area
(targets are clamped to 0x17..0xE9). Ceardach, Forest of Cern and Dun
Dhomnuil share one record (0xE88A), Glasmarsh and Lava Flats another
(0xE89E); the remake gives each area its own Sidhe. Areas without one:
Altar, Tir Clachan, Badhelm, Stormbase, Cnoc Suil, An Lin, the Ice Cave,
Tir Falamh, Ruad's Retreat, the Library, Badrig's Shrine.

* Record: +2 direction (N E S W = 0..3, local), +5 N/S and +7 E/W
  position in map units (twice the half values), +0A steps left, +0B
  frame (0xB4..0xBA, one per step), +0D "sidhe!" shown, +0E carry mode,
  +0F count-down (it does nothing and is not drawn until zero),
  +12 the road it is on.
* Moves one unit every other frame (the hero one a frame). With no steps
  left it picks a road (0x8456): if it is on the hero's road it walks
  straight at him; otherwise it walks to the nearest crossing road
  (at least 5 units away) on the side of the hero, else on the other
  side, and goes on from there. The remake turns onto the shortest road
  route instead, which gets there the same way without dead ends.
* Within 20 units on both axes it prints "sidhe!" once per approach
  (0x8399). Within 6 units on both axes the hero dies (0x8400: death
  mode $E003 = 1, drop everything, back to the Altar), unless he is
  walking through a door. In the Forest of Cern carrying an object with
  attribute bit 5 the Sidhe instead walks off to (0xB4, 0x180) and
  restarts at (0xB6, 0xB8) (+0E). No object record has bit 5 set, so
  this seems never to happen; the remake leaves it out.
* The Sidhe code checks no other carried powers: invisibility and the
  like do not stop it.
* A thrust (hero frame 0x14) with carried weapon power ($DFCF, the sum of
  attr & 3 over carried objects: 1 per weapon, 2 for Lugh's Spear, the
  Cauldron, the Crystal, Calum's Hammer and the Stone of Fal) of 2 or more, on the same road and
  within 3 units of the point 8 units ahead of the hero, sets the
  count-down to 30 (0x826E): the Sidhe vanishes on the spot for 60
  frames and then carries on from there. It cannot be killed.
* It is drawn only when walking across the view on the hero's own road
  line and within 36 units of him (0x859A).

The remake follows these rules exactly (`systems/sidhe.py`): no
odds and no shade for the Sidhe. The Elo model still applies to the
creatures of the hand-made test map.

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

* The action routines (0xDF82.. jump table, 0x7663 list).

## Roads nobody can reach (checked in the original)

Areas that share a road table keep the table's roads even where they lead
nowhere. In Forest of Cern, Dun Dhomnuil and An Lin (corner table) a
lower-left piece (the long road at v=210 with u=57/87) and a small piece at
the right edge (v=173/207, u=197) are not joined to the rest; in the
overworld corners they are joined by area-only roads that run off the area
edge. Tir Clachan has the edge table's road v=75 (u 145-230), which in
Plain of Lies is The Row with its hidden door. Running the original
(`tools/re/exits.py`, which calls the game's screen update at every 2 half
units and camera direction) shows no exit offered anywhere on these
pieces, and every door into these areas arrives beside piece A: the hero
lands off-road in front of the door (no path, exit registered) and walks
8 units out onto the nearest road. So they are unreachable in the original
too; the stage renderer never draws them (only the hero's road and the
wedges where roads cross it). Ceardach Calum's lower-left piece does have
two tunnel doors and is reachable.
* The action table (drops, trades, digs, the seal) and scenery art.
* Meaning of area bytes +15, +22, +24 and of `attr` bits beyond the above.

## Tools

* `tools/extract_tnn.py`: TAP -> JSON (locations, objects, texts).
  The decoders behind these tools are in `src/tirnanog/original/`
  (memory map in `addresses.py`, record readers in `records.py`).
* `tools/extract_world.py`: TAP -> playable world (roads, objects, doors,
  cave and passage rooms) plus a report and an optional map drawing.
* `tools/extract_gfx.py`: TAP -> sprite sheets and `manifest.json`.
* `tools/re/exits.py`: which exits the original offers along given roads.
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
