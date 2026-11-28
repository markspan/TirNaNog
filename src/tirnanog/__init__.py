"""Tir Na Nog remake: a modular pygame engine for the 1984 Gargoyle Games adventure.

* :mod:`.game`: the simulation and the window (start here).
* :mod:`.config`: every tunable number, grouped by concern.
* :mod:`.world`: the world as data; :mod:`.systems`: the rules;
  :mod:`.render`: drawing; :mod:`.original`: decoding the player's own
  copy of the original game.
* :mod:`.geometry`, :mod:`.events`, :mod:`.input`, :mod:`.save`: shared basics.
"""
__version__ = "0.1.0"
