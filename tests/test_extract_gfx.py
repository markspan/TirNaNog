"""Tests for the bitmap extractor and sprite-name fallbacks."""

from __future__ import annotations

import os
import struct
import sys
from pathlib import Path

import pytest

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).parents[1] / "tools"))

import pygame  # noqa: E402
from extract_gfx import BITMAP_DATA, BITMAP_TABLE, bitmap  # noqa: E402

from tirnanog.render.sprites import PAINTERS, SpriteBank  # noqa: E402

TAP = os.environ.get("TNN_TAP")


def test_bitmap_reads_rows_of_width_bytes_msb_first():
    mem = bytearray(65536)
    struct.pack_into("<HBB", mem, BITMAP_TABLE + 4 * 3, 0x10, 0x81, 2)  # 8x16, flagged
    mem[BITMAP_DATA + 0x10:BITMAP_DATA + 0x12] = bytes([0b10000001, 0b01000000])
    rows = bitmap(bytes(mem), 3)
    assert len(rows) == 8 and len(rows[0]) == 16
    assert [x for x, p in enumerate(rows[0]) if p] == [0, 7, 9]
    assert bitmap(bytes(mem), 4) is None          # empty entry


def test_sprite_name_alternatives_fall_back_in_order(tmp_path):
    pygame.init()
    bank = SpriteBank(None)
    # No manifest: the first painter wins, else the generic item icon.
    assert bank.get("gfx_7d|sword").get_size() == PAINTERS["sword"](0).get_size()
    assert bank.get("gfx_ff|nonexistent") is not None
    # With a manifest entry the original art wins.
    img = pygame.Surface((16, 8), pygame.SRCALPHA)
    pygame.image.save(img, str(tmp_path / "gfx_7d.png"))
    (tmp_path / "manifest.json").write_text('{"gfx_7d": {"image": "gfx_7d.png"}}', "utf-8")
    assert SpriteBank(tmp_path).get("gfx_7d|sword").get_size() == (16, 8)


@pytest.mark.skipif(not TAP, reason="set TNN_TAP to your TIRNANOG.TAP to run")
def test_extracted_sheets_load_in_the_sprite_bank(tmp_path):
    from extract_gfx import extract
    from extract_tnn import load_memory
    stats = extract(bytes(load_memory(Path(TAP))), tmp_path)
    assert stats == {"bitmaps": 201, "hero_frames": 20, "sidhe_frames": 7}
    pygame.init()
    bank = SpriteBank(tmp_path)
    # Cells are as wide as the widest frame (the 48 px thrust).
    assert bank.get("hero", bank.anim_frame("hero", "walk", 0.5)).get_size() == (48, 56)
    assert bank.get("sidhe").get_height() > 0
    assert bank.get("gfx_95|item").get_size() != PAINTERS["item"](0).get_size()  # daisy


def test_attribute_colours_follow_the_spectrum_layout():
    from tirnanog.render.stage import _gfx_index, attr_colours
    assert attr_colours(0x28) == ((0, 0, 0), (0, 0xD7, 0xD7))        # black on cyan
    assert attr_colours(0x70)[1] == (0xFF, 0xFF, 0)                    # bright yellow paper
    assert _gfx_index("gfx_7d|sword") == 0x7D and _gfx_index("sword") is None


@pytest.mark.skipif(not TAP, reason="set TNN_TAP to your TIRNANOG.TAP to run")
def test_stage_renderer_draws_the_original_backdrop(tmp_path):
    from extract_gfx import extract
    from extract_tnn import load_memory
    from extract_world import Memory, build

    from tirnanog.geometry import Facing
    from tirnanog.render.sprites import SpriteBank
    from tirnanog.render.stage import StageRenderer
    from tirnanog.world.loader import world_from_dict

    mem = load_memory(Path(TAP))
    extract(bytes(mem), tmp_path)
    world_data, _ = build(Memory(mem))
    world = world_from_dict(world_data)
    pygame.init()
    r = StageRenderer(SpriteBank(tmp_path), tmp_path)
    canvas = pygame.Surface((256, 192))
    central = next(x for x in world.regions if x.name == "CENTRAL PLAIN")
    world.hero.pos = next(n for n in world.paths.nodes if central.contains(n))
    world.hero.camera = Facing.NORTH
    r.draw(canvas, world)
    assert canvas.get_at((2, 2))[:3] == (0, 0xD7, 0xD7)        # cyan sky facing north
    assert canvas.get_at((250, 100))[:3] in ((0xD7, 0xD7, 0), (0, 0, 0))  # yellow ground
