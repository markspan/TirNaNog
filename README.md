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
ruff check . && mypy               # lint and type checks (settings in pyproject.toml)
```

The hero walks at twice the original's speed (`HeroRules.speed`);
`config.ORIGINAL_TIMING` restores the original's map unit per game loop, and
the tests that measure the original's timing run with it.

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
| M | open / close the live map: only the roads, doors and areas you have seen |
| , (comma) | the map showing everything, hidden doors, objects and creatures too (for testing) |
| Esc | quit |

## Architecture

```
src/tirnanog/
  game.py            Simulation (headless rules) + App (window and loop): start here
  config.py          every tunable number, grouped: Display, Audio, HeroRules, SidheRules, ...
  geometry.py        Vec2, Facing (compass + rotation). Pure, no pygame.
  grouping.py        union-find: which roads or areas hang together
  events.py          EventBus + event dataclasses (systems never call each other)
  audio.py           the original's beeper sounds, played on events
  input.py           Actions, key bindings, pygame events -> InputState
  save.py            JSON snapshot of mutable state (numbered versions)
  world/
    model.py         passive state: Hero, Creature, Item, Door, Scenery, Region, World
    paths.py         PathNetwork: merged axis-aligned intervals, nodes, node graph,
                     straight-way tests and the node-to-node walk all walkers share
    routing.py       RoadRouter: shortest road routes within an area
    loader.py        JSON map -> World, one parser per kind of thing
    validate.py      consistency checks when a map loads
  systems/
    movement.py      walking, camera rotation, doors, locked doors + keys
    inventory.py     4 pockets
    rules.py         data-driven puzzles: drop/pick-up triggers, trades, digs, win
    ai.py            ordinary creatures: wander, chase on sight, flee when daunted
    sidhe.py         the original's Sidhe, rule for rule
    combat.py        fights with ordinary creatures (Elo / classic), banishing, death
    actions.py       the original's actions: weed, faces, wights, Nathair, Altar, ...
    traps.py         a caught hero: pushed back, drops what he holds
    exploration.py   what has been on screen, for the map
  render/
    stage.py         the original's screen, built from:
      bitmaps.py       the extracted bitmaps and a one-bit ink layer
      backdrop.py      sky, horizon and their animation
      stageview.py     where a world point lands on the stage
      road.py          the road's edges, side-road wedges and outline
    perspective.py   perspective view for hand-made maps (with projection.py)
    palette.py       Spectrum colours by name and by attribute byte
    sprites.py       SpriteBank: manifest-driven art (placeholders.py as fallback)
    fonts.py         the original charset or a built-in 5x7 font
    hud.py           status panel: pockets, location, turning compass, messages, shade
    mapview.py       the live map window: the hero's place from above, north up
  original/          decoding the player's own TAP (nothing is committed):
    memory.py        TAP -> 64 KiB memory image
    addresses.py     the game's memory map
    records.py       typed readers: areas, roads, objects, exits, scenery, Sidhe
    actions.py       what the action code needs: kinds, Altar/tablet lists, gifts, texts
    frames.py        each area's local coordinates on one map
    builder.py       records -> world JSON, step by step
    checks.py        self-checks of the decoded map
    graphics.py      bitmaps, font and screen tables -> image files
    catalogue.py     raw dump of locations and object lists
    preview.py       picture of a decoded map (opencv)
  data/world.json    demo map
src/level_editor/    the level editor (python -m level_editor), beside the game:
  document.py        the map being edited (its world JSON), undo and redo
  ops.py             every edit: roads, regions, doors, portals, caves, things
  schema.py          fields of each kind for the property panel
  checks.py          live validation with the game's own loader and validator
  play.py            play from here (the game in its own process)
  view.py, draw.py, panel.py, app.py   the window
tools/               command line front ends (extract_world, extract_gfx,
                     extract_tnn), the printed-map pipeline and the emulator
                     harness (re/)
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
* **Numbers are parameters.** Every tunable value lives in `config.py`, in a
  frozen dataclass per concern, and is passed to the systems:
  `Simulation(world, settings=replace(DEFAULT, hero=replace(DEFAULT.hero, speed=2.0)))`.
  Facts about the original (addresses, its screen layout) are named
  constants next to the code that uses them.

## Original game data

`tools/extract_tnn.py` reads your own copy of the original TAP and writes
locations, objects and texts to `.tnn_cache/original.json` (git-ignored).
Nothing from the original is stored in this repository. Format notes and
open questions are in `docs/reverse-engineering.md`.

```bash
python tools/extract_tnn.py TIRNANOG.TAP
TNN_TAP=TIRNANOG.TAP pytest      # also runs the extractor test
```

## Road network and doors from the game itself

`tools/extract_world.py` decodes the real roads, objects and doors from your
TAP and writes a playable world to `.tnn_cache/original_world.json`:

```bash
python tools/extract_world.py TIRNANOG.TAP --png .tnn_cache/original_world.png
python -m tirnanog --map .tnn_cache/original_world.json
```

The overworld is a 3 x 3 grid of square areas around Central Plain, built
from three road tables reused in four rotations. Areas with no edge exits
(Altar of the Seal, Cnoc Suil, Forest of Cern, Dun Dhomnuil, An Lin and the
rest) are interiors reached through doors, and caves and passages get rooms
of their own. The tool checks itself: every road that reaches an inner area
border must meet a road on the other side (24 of 24 do). See
`docs/reverse-engineering.md` for the formats; the opencv drawing needs
`pip install opencv-python-headless`.

Each area's Sidhe comes from the TAP too and behaves as in the original:
it hunts you along the roads while you are in its area and calls "sidhe!"
with the original's beep when close (`audio.py` plays the ROM beeper's
tones for warnings, picking up and dropping). Its touch kills you. Thrusting at it while carrying weapon power
2 or more (two weapons, or Lugh's Spear and the like) makes it vanish for a
few seconds.

The original's *actions* come from the TAP as well and work as they do
there (`systems/actions.py`, `systems/traps.py`): the Olc weed and the
faces of Tir Clachan catch you (you are pushed back and lose what you
hold, or die with empty hands); cave wights rise from the ashes by the
bones once you pass, and bar the way back unless you carry the cave's gem;
the Nathair kills unless the torc (two half torcs) is selected; a tool
dropped on the right spot digs up a treasure; Cernos and Dhomnuil trade
gifts; the oracle speaks the messages of the stones dropped in Cnoc Suil;
the Crystal shows invisible doors; the Harp makes the Forest Sidhe lead
you; and the Altar takes its five objects, a letter each, to win.

Not yet decoded: Tir Falamh's "return to where you came from" exit.

The older `tools/extract_roads.py` + `tools/map_to_world.py` (road network
traced from a scan of the printed map) are kept for cross-checking.

## Original graphics

`tools/extract_gfx.py` writes the game's own bitmaps from your TAP as sprite
sheets plus a `manifest.json` (hero with masks, Sidhe, every object and
scenery bitmap as `gfx_XX`). Maps name item art as `gfx_7d|sword`, which
falls back to the placeholder when no extracted art is present.

```bash
python tools/extract_gfx.py TIRNANOG.TAP            # -> .tnn_cache/assets/
python -m tirnanog --assets .tnn_cache/assets --map .tnn_cache/original_world.json
```

With both the extracted art and the extracted map, the game switches to
`render/stage.py`, which draws the screen the way the original does: a
one-bit picture with Spectrum colour cells, sky and horizon by compass
point, the road as dotted edges with junction wedges, hedges and rocks with
their doors (and the key letters on them), objects and the masked hero.
It was checked against screenshots of the original running headless in
SkoolKit (`tools/re/specharness.py`), including the backdrop animation
(drifting clouds, flapping birds, volcano smoke, parallax grass edge) and
how doors keep you walking the same way on screen. Other maps keep the perspective
renderer. The status panel uses the game's own font (`charset.png`)
whenever it has been extracted.

## Level editor

```bash
python -m level_editor my_map.json          # opens it, or starts a new map saved there
python -m level_editor .tnn_cache/original_world.json --assets .tnn_cache/assets
python -m tirnanog --map my_map.json           # play it
```

A top-down view of the map (north up) between a tool palette and a property
panel. It edits the world JSON the game loads, so a map opened and saved
again comes out byte for byte the same, keys the editor does not know
included.

| Tool | Key | What a click does |
|---|---|---|
| Select / move | V | select; drag to move (Shift drags a whole road); drag a selected region's corner to resize; Shift-click a door to pair it with the selected one |
| Road | R | add corners, each lined up with the one before (roads are axis-aligned); a corner on another road joins it; Enter, right-click or a second click ends |
| Region | A | drag out an area; the panel sets its name and `style` (`bg` 0 land, 1 interior, 2 cave) |
| Gateway | T | the start (and where a dead hero reforms) |
| Door | D | a door on the nearest road; drag to point it; set `target`, `key`, `locked`, `visible` in the panel |
| Portal | P | two road points: a door at each, leading to the other |
| Cave | C | a door here and a one-room cave behind it, laid out in a row of rooms below the map as the extracted original does |
| Interior | N | an empty area in that row, for roads of its own and a portal to it |
| Sidhe / Creature | H / K | a creature on the road; a Sidhe hunts in the region it stands in (`home`) |
| Item / Prop / Scenery | O / L / Y | an object on the road, a perspective prop, an original-style bitmap |
| Action / Rule / Anchor / Altar | Q / U / M | an action zone (kind chosen in the panel), a drop rule, a place name, the altar |
| Play here | F5 | the game from the road point nearest the cursor (F6: from the gateway) |

Other keys: Del deletes, X splits a road at the cursor, `,` and `.` turn a
door, creature or the gateway, J jumps to where a door leads, Tab to the next
region, G cycles the snapping grid (1, 1/2, 1/8), F shows the whole map,
Ctrl+Z / Ctrl+Y undo and redo, Ctrl+N / O / S new, open, save (Shift: save as).
The wheel zooms and a right or middle drag pans.

Doors work as in the game: the hero arrives at `target` and walks on the same
way on screen. Pairs made by the editor point at each other's doorway, with
`target_facing` or `exit_heading` set so he walks away from the door he came
out of; moving or turning one door keeps its pair working.

Problems show live under the properties, with the game's own validator (a
door off a road, a missing key, an item nobody can reveal) plus hints of the
editor's (a Sidhe outside every region, an arrival that walks the hero
straight on through another door, an action missing data). Click one to go
to it. Play from here runs `python -m tirnanog --map ... --start X,Y` in a
window of its own, so the editor stays open; the game refuses a map with
errors, and so does the button.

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

* The Sidhe follow the original's own rules (`systems/sidhe.py`). The other
  creatures of hand-made maps use `systems/combat.py`, a pluggable
  attack-versus-strength contest that is easy to replace.
* The shade bar is a visible version of an internal state the original kept hidden.
* The bundled demo map, regions and puzzles were invented for this project.
  The original layout is only ever read from your own TAP at runtime.


### Getting the TAP

The original game is not included. Download the ZX Spectrum release from
World of Spectrum: <https://worldofspectrum.net/item/0005292/>. Take the TAP
download, unzip it and put `TIRNANOG.TAP` in the repository root (or in
`.tnn_cache/`; both are git-ignored). Copyright in the original remains with
its rights holders; the tools only read your copy at runtime.

Then extract the world and graphics and play the original map:

```bash
python tools/extract_world.py TIRNANOG.TAP
python tools/extract_gfx.py TIRNANOG.TAP
python -m tirnanog --map .tnn_cache/original_world.json --assets .tnn_cache/assets
```

On Windows `cmd.exe`, don't copy trailing `# ...` comments from the examples
in this README: cmd treats `#` as an argument and `>` as a redirect.
