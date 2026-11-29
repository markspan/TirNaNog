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
  quarter turns lets one road table serve several areas. The turn flips a
  coordinate as 254 - u (half values), not 255 - u: walking north out of
  Central Plain (rot 0) at u = 154 full units arrives in Lon Liath (rot 1)
  at v = 354, the line of its road. The flip keeps the parity of the
  coordinates, so the road edge tiles (0x715D) start on an even half
  value when screen-right points the way the local coordinate grows.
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
on inner area borders meet a road in the neighbouring area exactly; the
other seven axis/rotation conventions get at most 12 of 24, and flipping
with 255 - u leaves the roads of areas turned once or twice half a value
off their neighbours'.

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
* Going through (checked under emulation): the step test (0x669A) looks
  8 map units ahead; when that is off the hero's path, 0x89E0 looks for a
  registered exit from his position to 12 half units ahead (0x8A1F) and
  sets $E004 = 1. He then walks on by himself until his walk frame is 1
  or 8 (0x681E, at most 7 steps), is not drawn for one loop ($E004 = 2)
  and goes through (0x6837 -> 0x8A93). At the Altar's east door he finds
  it 7 units before the road's end and vanishes 2 units before it.
  A walk starts or turns round at frame 6 or 13 (0x6783: the frame 4 or
  11 last passed, saved by 0x678D, plus 2), so setting off from a doorway
  the hero is through after 3 steps (the Central Plain cave: v 34 to 37).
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
* Road (0x7001..0x7227, per 8 px column): far edge CD at stage rows
  40-47, near edge CE at 56-63, 16 px tiles; the far edge stops 2 units
  short of the ends. The tile half comes from the area-local map
  coordinate (0x715D); in engine coordinates a tile starts every half
  unit when screen-right points east or north, a quarter unit later when
  it points west or south. A side road that runs past the line 4 units
  beyond our road gets wedge CA in the far edge (bottom at row 48), one
  that runs past the line 4 units in front of it CC in the near edge
  (bottom at 64); that column's edge is left out. Within 4 units of each
  end of our road the outline CB (`/    \`, bottom at row 56) is drawn
  4 units in from the end, clipped to those columns, so one slanted side
  closes the road. Beyond our road a side road gets CB within its wedge's
  columns (0x71C5). Checked pixel for pixel at 200 Central Plain spots.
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
* Speed (measured): the game loop runs every 4 TV frames (12.5 a second).
  The hero walks one map unit a loop with one animation frame a step
  (frames 1-14); the Sidhe one unit every other loop with frames B4-BA.
* Panel compass: a fixed rose with an arrow pointing up; the letters turn
  so the camera's direction is at the top.
* Sound: every beep is the ROM BEEPER (0x03B5, HL pitch, DE cycles).
  DisplayWarning (0x89AF, e.g. "sidhe!") beeps HL 0x2BC, DE 5 (about
  600 Hz, 8 ms); pick-up HL 0x320, drop HL 0x190, both DE 5.
* Animation (0x7BDF, called once per game loop from the main loop at
  0xF50D, so every 4 TV frames; open land only): facing east/west the
  cloud strip at y=8 rotates 1 px a loop (left facing east); facing
  north the birds alternate DE/DF at (96, 16) every other loop (a flag
  at 0x7BDC flips each call); facing south the volcano smoke cycles
  D7-DA at (128, 0), one a loop. Walking (0x5ECF)
  rotates the stage 4 px per map unit, the grass edge at y=48 by 1 px
  (parallax), indoors the ragged edge by 4 px. A full redraw (turning,
  new area) resets every layer.

## Actions (read from the code, checked in the emulator)

Scenery items with flag 0x40 are not drawn as pictures. When the column
holding one is drawn, 0x768A puts an *action* on the action list ($DFC1)
with the handler from the table at 0x7663; every game loop 0x69F1 calls
each handler, and drops an action whose bitmap byte (+0B) it set to 0.
Changing area clears the list (0xDF8B), so an action starts afresh when it
comes back into view. Handlers measure distance along one local axis only
and most check the local camera. Unless said otherwise, an action works
within 0x22 map units and is removed beyond that.

* Oracle C5 (0x8D50): eyes C6, closing to C7 for 2 loops every 48; drawn
  at stage row 0x23 looking N/S; kept 5 units beyond range.
* Olc weed 5F (0x7A64), looking N/S: frames 5F (shut) to 64 (open), one
  step a loop towards open while (FRAMES & 0x3FFF) < 0x2004, else shut;
  shut and within 8 it stays shut. Open, it catches a hero at distance 5
  ($E003 = 0x14). Rows 0x10/0x18/0x20 by frame.
* Faces B2 in Tir Clachan (0x88C7), looking N/S: shown (row 0) only while
  FRAMES bit 8 is clear and FRAMES & 0xFF < 0x33 (about a second in ten);
  shown and within 5 it catches a hero who carries nothing with attribute
  bit 2 (the Book).
* Waterfall 54-56 (0x6C83), looking E/W: bitmap 54 at row 8, mirrored
  every other loop.
* Treasure 6F/7F/7E/92 (0xDF88 -> 0xF395), looking E/W, nothing drawn:
  within 5, if the object picked up last has attribute bit 4 (a tool) its
  bitmap becomes the wanted drop ($E007) and the treasure record from
  0xF34B the gift ($E009). Dropping the tool there drops the treasure
  instead (the tool is used up) and prints a message (0xF40E); the entry is
  zeroed, so each treasure is dug once. The four: half torc, Calum's
  Hammer, Stone of Fal, oak leaf.
* Altar C4 (0x8DB6), looking N; tablet 57 (0x8DFC), looking W. Within 7
  any drop is noted ($E007 = 1, $E008 bit 7). A dropped object on the
  list (Altar 0x8DA7: 68 'o', 67 'g', 92 'a', 65 'm', 7F; tablet 0x8DED:
  80 'n', 6A 'e', 71 'n', 76 'e') is marked off and its letter written
  into the bitmap itself (0x7A35: 8 x 8, half a character right of the
  given byte), so every picture using that bitmap shows it. The Altar
  with its list complete runs ActionWin (0x6CCC): the stage flashes and
  the closing words (0x6CEB) are printed: the game is won. The objects
  stay where dropped.
* Nathair 19 (0x7834), no camera test: within 0x21, unless the selected
  object is the torc (6E) and nothing carried has attribute bit 3 (the
  Cauldron, the Crystal), it prints a warning and adds a head (frames
  1C 1B 1A ...) and two coils 3 units either side (BF..C3). Within 3 of a
  coil the hero dies ($E003 = 1). Beyond 0x27 it all goes. The body is
  drawn looking S at row 8.

Caves can carry an action too: exit byte 10 (0x8B24) picks a handler
from 0x8A8D, placed at (0x64, 0xA7) of the cave room:

* 1, the cave wight (0x87BF): not drawn while asleep; when the hero
  stands at E/W 0xB7 (16 units past the ashes, where the BONES lie) it
  rises (BF..C3, rows 0x20..0x10), then watches (BC, blinking BD for a
  loop every 18). Looking N/S, a hero at 0xB6 is caught ($E003 = 0x14),
  or only held ($E003 = 0x0A) if he carries the cave's ward, the object
  with bitmap 0x28 + paper colour of the cave's ground (sapphire 29, ruby
  2A, amethyst 2B, emerald 2C, diamond 2F). Held or dead, it sinks back
  and is gone. A spark (bitmap 30) flies from 0xA9 to 0xB3 (0x8D11).
* 2 and 3, Cernos and Dhomnuil (0x6A61, 0x6A67): its name as a warning
  on entering; at E/W 0x84 a beep, and the face fills the sky (E0 at
  x 0x68, eyes E4/E1 at y 0x10, mouth frames E2..E6 at (0x70, 0x28) while
  it talks). It asks for an object (Cernos wants 79, the antlers, and
  gives the harp, record 0x6A42; Dhomnuil wants 7E, the oak leaf, and
  gives Nuada's sword, 0x6A4E), answers a wrong drop and the right one
  with a line each, and once the gift is given only greets. The lines
  are at 0x6B65..0x6C2D, each after a call to 0x6C2F.

The hero's state $E003 (0x690A): 1 dies (drop everything, beep, lie 60
loops, then HeroInit at the Altar); 0x0A..0x11 held (no turning, 8
loops); 0x14.. caught: 3 loops he may only walk on, at 0x18 he drops the
selected object, or dies if he carries nothing, then he is pushed back
a step a loop until at least 0x1D and his stride is at frame 6 or 13.
The Sidhe neither warns nor kills while $E003 is set.

Objects (0x7DC5, 0x7E90): picking up the second half torc makes the torc
(record 0x7DBA, bitmap 6E, power 2); an object's message (after '+') is
shown when carried, except an oracle object's (attribute bit 6), which
speaks when dropped in Cnoc Suil (area 13) and is gone. Attribute bit 7
(the Crystal) shows invisible doors; bit 5 (the Harp) charms the Forest
of Cern's Sidhe.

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
* Moves one unit every other game loop (the hero one a loop; measured:
  a Sidhe step every 8 TV frames, a hero step every 4). With no steps
  left it picks a road (0x8456): if it is on the hero's road it walks
  straight at him; otherwise it walks to the nearest crossing road
  (at least 5 units away) on the side of the hero, else on the other
  side, and goes on from there. The remake turns onto the shortest road
  route instead, which gets there the same way without dead ends. Where
  no road leads to the hero (the cut-off road pieces of some areas, or
  the hero on an area border) it falls back to the original's choice, so
  it never stands still.
* Within 20 units on both axes it prints "sidhe!" once per approach
  (0x8399). Within 6 units on both axes the hero dies (0x8400: death
  mode $E003 = 1, drop everything, back to the Altar), unless he is
  walking through a door. In the Forest of Cern carrying an object with
  attribute bit 5 the Sidhe instead beeps and walks off to (0xB4, 0x180)
  and restarts at (0xB6, 0xB8) (+0E, 0x8414). That object is the Harp,
  Cernos's gift (record 0x6A42, attribute 0x20); following the Sidhe
  shows the way to the hidden door. The remake does the same.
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
