"""The level editor: build and edit world JSON maps visually.

A package of its own beside the game (``tirnanog``), which it imports:
the editor uses the game's loader, validator and Simulation, and the game
knows nothing of the editor.

Run it with ``python -m level_editor [MAP]``. The pieces keep the
game's split between state and behaviour:

* :mod:`.document` holds the map being edited: the world JSON itself, as
  plain dicts and lists, with undo and redo. Keys the editor does not know
  survive a load and save untouched.
* :mod:`.ops` changes it: one function per edit (draw a road, split it,
  add a door pair, lay out a cave, ...). Pygame-free, so it is tested
  headless.
* :mod:`.schema` describes the fields of each kind of thing for the
  property panel, and the templates new things start from.
* :mod:`.checks` validates live with the game's own loader and
  :func:`~tirnanog.world.validate.problems`, plus editor-only hints.
* :mod:`.play` starts the game from a point of the map.
* :mod:`.view` maps world units to window pixels.
* :mod:`.app` is the window: tool palette, map view, property panel.
"""
