"""Sprite bank: user-supplied artwork with procedural placeholders.

Lookup order for a sprite name:

1. ``assets/manifest.json`` entry (your own sheets or images), then
2. a procedural placeholder from :mod:`~tirnanog.render.placeholders`.

A name may list alternatives, ``"gfx_7d|sword"``: the first one found in
the manifest wins, else the first painter, else the generic item icon.

Manifest format::

    {
      "hero":  {"sheet": "hero.png", "frame_w": 32, "frame_h": 56,
                "colorkey": [0, 0, 0],
                "anims": {"stand": [0], "walk": [1,2,3,4,5,6,7,8],
                          "thrust": [9, 10]}},
      "tree":  {"image": "tree.png", "colorkey": [0, 0, 0]}
    }

Frames are bottom-centre anchored; a sheet is a single row of frames.
Sprites are authored facing right and mirrored for left.
Scaled copies are cached with the scale quantised to 1/32 so perspective
scaling stays cheap.
"""

from __future__ import annotations

import json
from pathlib import Path

import pygame

from ..config import DEFAULT
from ..world.model import World
from .placeholders import ANIMS, PAINTERS

SCALE_STEPS = 32        # scaled copies are cached at multiples of 1/32
ANIM_FPS = 10           # frames per second of animations that run on time

# ------------------------------------------------------------ the bank
class SpriteBank:
    """Resolves sprite frames and caches mirrored, scaled copies."""

    def __init__(self, asset_dir: Path | None = None) -> None:
        """Load the manifest from ``asset_dir``, if there is one."""
        self._frames: dict[str, list[pygame.Surface]] = {}
        self._anims: dict[str, dict[str, list[int]]] = {}
        self._scaled: dict[tuple, pygame.Surface] = {}
        if asset_dir is not None:
            self._load_manifest(asset_dir)

    def _load_manifest(self, asset_dir: Path) -> None:
        """Read every sprite listed in ``asset_dir/manifest.json``."""
        manifest = asset_dir / "manifest.json"
        if not manifest.exists():
            return
        for name, spec in json.loads(manifest.read_text("utf-8")).items():
            frames = self._load_frames(asset_dir, spec)
            self._frames[name] = frames
            self._anims[name] = spec.get("anims", {"stand": [0]})

    @staticmethod
    def _load_frames(asset_dir: Path, spec: dict) -> list[pygame.Surface]:
        """The frames of one manifest entry: a single image or a sheet."""
        path = asset_dir / (spec.get("sheet") or spec["image"])
        img = pygame.image.load(str(path))
        img = img.convert_alpha() if pygame.display.get_surface() else img
        if "colorkey" in spec:
            img.set_colorkey(tuple(spec["colorkey"]))
        if "sheet" not in spec:
            return [img]
        fw, fh = spec["frame_w"], spec["frame_h"]
        return [img.subsurface((x, 0, fw, fh)).copy()
                for x in range(0, img.get_width() - fw + 1, fw)]

    def _frame(self, name: str, index: int) -> pygame.Surface:
        """Frame ``index`` of sprite ``name``, resolving alternatives.

        For ``"gfx_7d|sword"`` the first alternative the manifest has wins,
        else the first one a placeholder painter provides, else the
        generic item icon; so maps can name original art and still look
        sensible without it.
        """
        if name not in self._frames:
            options = name.split("|")
            found = next((o for o in options if o in self._frames), None)
            if found is not None:
                self._frames[name], self._anims[name] = self._frames[found], self._anims[found]
            else:
                key = next((o for o in options if o in PAINTERS), "item")
                count = 1 + max(i for seq in ANIMS.get(key, {"s": [0]}).values() for i in seq)
                self._frames[name] = [PAINTERS[key](i) for i in range(count)]
                self._anims[name] = ANIMS.get(key, {"stand": [0]})
        frames = self._frames[name]
        return frames[index % len(frames)]

    def anim_frame(self, name: str, anim: str, clock: float) -> int:
        """Frame index of ``anim`` once ``clock`` frames have passed (falls
        back to 'stand'). Walking animations count map units walked, one
        frame a step as in the original; others count time in frames of
        :data:`ANIM_FPS`."""
        self._frame(name, 0)  # ensure loaded
        anims = self._anims[name]
        seq = anims.get(anim) or anims.get("stand") or [0]
        return seq[int(clock) % len(seq)]

    def get(self, name: str, frame: int = 0, scale: float = 1.0,
            flip: bool = False) -> pygame.Surface:
        """Frame ``frame`` of ``name``, scaled (nearest neighbour) and
        optionally mirrored; copies are cached."""
        q = max(1, round(scale * SCALE_STEPS))
        key = (name, frame, q, flip)
        surf = self._scaled.get(key)
        if surf is None:
            base = self._frame(name, frame)
            w = max(1, round(base.get_width() * q / SCALE_STEPS))
            h = max(1, round(base.get_height() * q / SCALE_STEPS))
            surf = pygame.transform.scale(base, (w, h))  # nearest neighbour
            if flip:
                surf = pygame.transform.flip(surf, True, False)
            self._scaled[key] = surf
        return surf


def hero_animation(world: World, thrust_time: float = DEFAULT.hero.thrust_time) -> tuple[str, float]:
    """The hero's animation and its clock in frames (see
    :meth:`SpriteBank.anim_frame`): thrusting, walking or standing."""
    hero = world.hero
    if hero.thrust_t > 0:
        return "thrust", (thrust_time - hero.thrust_t) * ANIM_FPS
    return ("walk", hero.stride) if hero.walking else ("stand", 0.0)
