# Tir Na Nog remake (Python / pygame-ce)

A modular engine for a remake of Gargoyle Games' *Tir Na Nog* (Greg Follis and
Roy Carter, 1984). It follows the rules in the original manual: path-confined
side view, 90° camera rotation, four pockets, doors, creatures that cannot be
killed, and a shade that reforms at the Gateway. It comes with a small demo
map of its own and placeholder art.

```bash
pip install -e .[dev]
python -m tirnanog                 # or: tirnanog --seed 1 --assets ./assets
pytest                             # headless; includes a scripted full playthrough
```

## Controls (rebind in `config.KeyBindings`)

| Key | Action |
|---|---|
| Z / X, arrow keys | walk left / right |
| A / S | rotate camera 90° left / right (snaps onto a nearby junction) |
| Q / W | pick up / drop the selected object |
| 1 to 4 | select pocket (marked `*`) |
| Space | thrust with the selected object |
| R / P | auto-run / freeze |
| F5 / F9 | save / restore |
| Esc | quit |

## Architecture

```
src/tirnanog/
  geometry.py        Vec2, Facing (compass + rotation). Pure, no pygame.
  events.py          EventBus + event dataclasses (systems never call each other)
  config.py          display (256x192, Spectrum palette), tuning, key bindings
  input.py           pygame events -> abstract Actions
  world/
    paths.py         PathNetwork: merged axis-aligned intervals, nodes, crossings
    model.py         passive state: Hero, Creature, Item, Door, Prop, Region, World
    loader.py        JSON map -> World, with validation
  systems/
    movement.py      walking, camera rotation, doors, locked doors + keys
    inventory.py     4 pockets
    combat.py        pluggable odds (RPG Elo / classic), protections, banishing
    ai.py            wander node-to-node, chase on line of sight, flee when daunted
    rules.py         data-driven puzzles: drop/pick-up triggers, trades, digs, win
  render/
    projection.py    world -> screen for the rotating side view (+ depth clipping)
    sprites.py       SpriteBank: manifest-driven art, procedural fallbacks
    renderer.py      sky/ground, receding roads, painter's-algorithm actors
    hud.py           status panel: pockets, location, compass, messages, shade
    bitmapfont.py    original 5x7 font
  save.py            JSON snapshot of mutable state (numbered versions)
  game.py            Simulation (headless rules) + App (window and loop)
  data/world.json    demo map
```

The design rules:

* **State and behaviour are separate.** The `world` package is plain data and
  the `systems` act on it. That makes saving trivial, and `Simulation` runs
  without a window, which is how the tests play the whole quest.
* **Maps are data.** Paths are polylines and props can be scattered with a seed.
  The loader rejects broken references (a door off-path, a missing key) up front.
* **Events decouple systems.** For example, quests subscribe to `ItemDropped`.
  New secondary quests, sound or scripting can be added the same way without
  editing existing code.
* **Randomness is a seeded `random.Random`** (Mersenne Twister) owned by the
  simulation, so runs are reproducible.

## Original game data

`tools/extract_tnn.py` reads your own copy of the original TAP and writes
locations, objects and texts to `.tnn_cache/original.json` (git-ignored).
Nothing from the original is stored in this repository. Format notes and
open questions are in `docs/reverse-engineering.md`.

```bash
python tools/extract_tnn.py TIRNANOG.TAP
TNN_TAP=TIRNANOG.TAP pytest      # also runs the extractor test
```

## Road network from the printed map

The printed map is a perspective view of a square grid. `tools/extract_roads.py`
rectifies it (vanishing points of the two road families sent to infinity),
detects roads with a matched filter for "bright core between two pen
outlines", removes label scrolls, snaps junctions and finds the coloured
door dots. `tools/map_to_world.py` turns that into a playable world file.

```bash
python tools/extract_roads.py tirmap.jpg            # -> .tnn_cache/roads_from_map.json + overlay
python tools/map_to_world.py .tnn_cache/roads_from_map.json
python -m tirnanog --map .tnn_cache/original_map_world.json
```

Current quality on the Crash map scan: 237 segments, 174 in the main
connected network; 21 of roughly 60 door dots found. Known gaps: some short
roads in the pale south, spurious bits on label scrolls, numbered portals
not yet linked to their destinations. Check `.tnn_cache/roads_overlay.jpg`.

## Combat models

`--combat rpg` (default): an Elo-style rating that every victory raises,
so each win improves the odds of the next one (upsets count most).
`--combat classic`: fixed odds from equipment only, the closest reading of
the original manual, which has no experience system.

## Using your own art

Put your files in `assets/` together with a `manifest.json`. Each sheet is
one row of frames, anchored bottom-centre and facing right:

```json
{
  "hero":  {"sheet": "hero.png", "frame_w": 32, "frame_h": 56, "colorkey": [0,0,0],
            "anims": {"stand": [0], "walk": [1,2,3,4,5,6,7,8], "thrust": [9,10]}},
  "sidhe": {"sheet": "sidhe.png", "frame_w": 24, "frame_h": 32,
            "anims": {"walk": [0,1,2,3]}},
  "tree":  {"image": "tree.png", "colorkey": [0,0,0]}
}
```

Any name not in the manifest uses the procedural placeholder. The bundled
placeholders and font are original. The Gargoyle artwork, map and text are
copyrighted, so do not commit or distribute them in this repo.

## Assumptions to check

* The original combat formula is not documented; `combat.py` uses a simple
  attack-versus-strength contest that is easy to replace.
* The shade bar is a visible version of an internal state the original kept hidden.
* The demo map, regions and puzzles were invented for this project; they are
  not a transcription of the original map.
