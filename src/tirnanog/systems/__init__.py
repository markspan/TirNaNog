"""The game rules, one system per concern, each driven by the simulation.

* :mod:`.movement`: walking, turning and doors.
* :mod:`.inventory`: picking up, dropping and selecting.
* :mod:`.rules`: data-driven puzzles and trades.
* :mod:`.ai`: ordinary creatures (wander, chase, flee).
* :mod:`.sidhe`: the original's Sidhe, rule for rule.
* :mod:`.combat`: fights with ordinary creatures, banishing, death.

Systems never call each other; they talk through the event bus.
"""
