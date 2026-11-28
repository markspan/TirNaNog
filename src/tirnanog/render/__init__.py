"""Drawing the game.

Two interchangeable renderers draw the play area:

* :mod:`.stage`: the original's flat, layered screen, for maps and art
  decoded from the player's TAP. Built from :mod:`.bitmaps`,
  :mod:`.backdrop`, :mod:`.stageview` and :mod:`.road`.
* :mod:`.perspective`: a simple perspective view for hand-made maps,
  using :mod:`.projection`.

Shared: :mod:`.palette` (Spectrum colours), :mod:`.sprites` and
:mod:`.placeholders` (sprite lookup with fallbacks), :mod:`.fonts` and
:mod:`.hud` (the status panel).
"""
