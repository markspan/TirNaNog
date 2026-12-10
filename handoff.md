# Tir Na Nog remake: context for Claude Code

Modular Python/pygame-ce remake of Gargoyle Games' *Tir Na Nog* (ZX Spectrum,
1984, Greg Follis and Roy Carter). Owner: Mark (GitHub `markspan`). Code
licence GPL-3.0-or-later.

## Goals (from Mark)

* Look and behave like the original: 256x192 canvas, Spectrum palette, side
  view with 90 degree camera rotation, path-confined movement.
* Use the original map, riddles, puzzles, objects in the same places with the
  same powers.
* Combat is RPG-like: winning a fight raises the odds of winning the next.
  (The original has no XP; this is a deliberate design change. `--combat
  classic` keeps fixed odds.)

## Ground rules

* Copyright on the original belongs to Carter Follis Software Associates; it
  is not public domain. Never commit original data, text, graphics or the
  TAP. Tools read the user's own copy at runtime into `.tnn_cache/`
  (git-ignored), ScummVM-style.
* No em-dashes in prose or messages (Mark's preference).
* Run `pytest` (headless, `SDL_VIDEODRIVER=dummy`) before committing.
  `TNN_TAP=path/to/TIRNANOG.TAP pytest` also runs the extractor test.

## Layout

```
src/tirnanog/     engine (geometry, world model, systems, render, save)
src/tirnanog/original/  TAP decoders (memory map, typed records, world
                  builder, graphics); tools/ holds thin CLI front ends
tools/            extract_tnn.py (TAP -> objects/locations/texts)
                  extract_world.py (TAP -> roads, objects, doors: the real map)
                  extract_roads.py + roadfilter.py (printed map -> roads)
                  map_to_world.py (roads -> playable world JSON)
                  re/specharness.py (headless Spectrum on SkoolKit)
docs/             reverse-engineering.md: formats, addresses, open questions
tests/            unit tests incl. a scripted full-quest playthrough
```

## State (2026-11-28, later)

Done:
* Refactor (later 2026-11-28): settings are frozen dataclasses in config.py
  passed to every system; Sidhe in systems/sidhe.py (HeroCaught event ->
  combat.dissipate); stage renderer split (bitmaps, backdrop, stageview,
  road); TAP decoding moved to src/tirnanog/original/ with typed records
  and a step-wise WorldBuilder; every module/class/function documented.
  Verified: extracted world JSON, report, graphics and catalogue are
  byte-identical to before.
* Engine, rules engine (drop/pickup triggers, trades, digs, win), Elo-based
  RPG combat, item powers (regional protection, invisibility, banishing),
  path guards, saves, original-style palette and panel.
* Real map decoded from the TAP (`tools/extract_world.py`, formats in
  docs/reverse-engineering.md, guided by the mrcook/luny SkoolKit
  disassembly): 23 areas, the 3x3 overworld, road tables with rotation,
  57 objects on their roads, 127 doors (area doors, caves, passages, keys
  by gfx id, invisible doors). Self-checks: 24/24 border roads meet, all
  doors within 5 half-units of a road, all 106 unlocked doors walkable in
  the engine. Play: `python tools/extract_world.py .tnn_cache/TIRNANOG.TAP`
  then `python -m tirnanog --map .tnn_cache/original_world.json`.
* Printed-map tools (extract_roads/map_to_world) are now only a cross-check.
* Stage renderer (`render/stage.py`) reproduces the original screen:
  backdrop, road edges/wedges, scenery strings with doors and key letters,
  objects, masked hero; verified against emulator screenshots (tap2sna ->
  `.tnn_cache/tnn.z80`, `tools/re/specharness.py`, scripts in the session).
* Action-scenery objects (Stone of Fal etc.) placed as plain objects for now.
* HUD uses the original 8x8 charset when extracted (CharsetFont).
* Backdrop animation and parallax as in the game; doors keep the on-screen
  walking direction; caves/passages built per entrance, oriented along the
  way in (passage objects from the entry record's list).
* Road wedges/edges compared with the emulator at four Central Plain spots:
  they match within a few pixels.
* Original art extracted from the TAP (`tools/extract_gfx.py` ->
  `.tnn_cache/assets/`): hero (20 frames with masks), Sidhe (7), all 201
  bitmaps as `gfx_XX`; items use `gfx_XX|placeholder` sprite names.
* Dev env: `.venv` (Python 3.12) with pygame-ce, opencv-python-headless,
  scikit-image. The TAP is in `.tnn_cache/TirNaNog.tap.zip`; the
  disassembly in `.tnn_cache/disasm/` (not committed).

* Sidhe decoded (docs: "Sidhe"): one per area from area +11, hunts the
  hero over the roads while he is in its area, "SIDHE!" warning, drawn
  only walking across the view. Original rules, no odds: its touch kills
  (drop all, back to the start); a thrust with carried weapon power >= 2
  (attr & 3 summed, exported as item "power") landing 1 unit ahead makes
  it vanish for ~4.7 s. Action objects now read from 0xF34B (the "thing"
  is Calum's Hammer, the "scroll" the oak leaf).
  Positions now snap to eighths (road grid), which fixed walkers sliding
  past junctions.

* Feedback round (2026-11-28, evening): hero speed 12.5/8 world units/s
  and walk animations one frame per map unit (measured in the emulator:
  a game loop every 4 TV frames); vanish time 4.8 s. Road painter
  rewritten from 0x7001..0x7227: outline CB at road ends and beyond the
  road, edge tile phase fixed (was half a tile off for two cameras);
  checked pixel for pixel at 200 Central Plain spots
  (scratchpad roaddiff.py: Probe per spot, compare stage rows 40-63).
  Compass letters turn with the view (camera at the top), as in the
  original. audio.py: ROM BEEPER tones for "sidhe!" (SidheWarning event),
  pick-up and drop.
  Open: scenery in some spots sits ~12 px off or is missing compared with
  the emulator (e.g. Central Plain v=438 u=94 cam W); not looked at yet.

* Actions (2026-11-29): every handler of the action table and the cave
  actions ported (systems/actions.py), the hero's $E003 state
  (systems/traps.py: caught, held, dead with a 4.8 s pause), drop/pickup
  side effects (torc combine, oracle drops, wanted-drop exchange),
  invisible doors shown with the Crystal, torc cloak, Forest Sidhe lead
  with the Harp, Altar letters stamped into bitmap C4, win via the seal.
  Extractor exports "actions", hidden gifts, "texts", "combine",
  "oracle_area" (original/actions.py). Checked in the emulator: Olc weed
  sprite pixel-identical; wight caught at E/W 182 / dies at $E003 0x18,
  its sprite where the original draws it. Save format 3.
  Not verified in the emulator: faces, Nathair, Cernos/Dhomnuil face
  layout, tablet; the original stage flash on winning is a banner here.

Next:
1. Cut-off road pieces in Forest/Dun Dhomnuil/An Lin/Tir Clachan were
   checked in the emulator (tools/re/exits.py): no exits, unreachable in
   the original too (docs/reverse-engineering.md).
3b. Backdrop animation (Mark): birds fly, distant layers scroll in
   parallax when walking (RotateScreenBlockLeft/Right 0x5F46/0x600E,
   BackgroundAnimate).
3. Tir Falamh's return-to-entry exit; arrival camera for type-0 doors is
   approximated as (byte 10 - 1).
4. Creatures on the stage, the original status panel.
5. Item powers from attr bits (0x02 spear, 0x04 book, 0x0A cauldron, ...).

## Inputs Mark has (not in repo)

* `TIRNANOG.TAP` (from luny.co.uk), map scans in `.tnn_cache/`: painted
  Crash/Zzap! map (TirNaNog.jpg), Crash #27 line map (_3), box art (_2),
  fan per-region schematic with objects/keys (_4.gif), Micromania
  Especial region maps (_Part1-3).
* Walkthroughs: worldofspectrum.org/pub/sinclair/games-info/t/TirNaNog.txt,
  luny.co.uk/sinclair/gargoyle/tirs.htm. They disagree in places; the TAP
  settles it (e.g. the Daisy is in Glasmarsh).
